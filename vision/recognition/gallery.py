"""In-memory embedding gallery with on-disk storage (Phase 5 moves storage into PostgreSQL)."""
from __future__ import annotations

import json
import logging
import re
import shutil
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from . import crypto
from .crypto import FaceKeyError

logger = logging.getLogger(__name__)

_SAFE_CODE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
_USE_ENV = object()  # "read the key from the environment"; pass key=None to force plaintext


@dataclass(frozen=True, slots=True)
class EmployeeRecord:
    code: str
    name: str
    department: str = ""


@dataclass(frozen=True, slots=True)
class MatchResult:
    employee_code: str | None   # best candidate (even if rejected), None if gallery is empty
    score: float                # cosine similarity to the best employee
    second_score: float         # best score among OTHER employees (-1 if none)
    margin: float               # score - second_score
    accepted: bool              # passed threshold AND margin


EMPTY_MATCH = MatchResult(None, -1.0, -1.0, 0.0, False)


class Gallery:
    def __init__(self, model_name: str, dim: int) -> None:
        self.model_name = model_name
        self.dim = dim
        self._records: dict[str, EmployeeRecord] = {}
        self._samples: dict[str, np.ndarray] = {}
        self._codes: list[str] = []
        self._matrix = np.zeros((0, dim), np.float32)
        self._offsets = np.zeros(0, np.int64)

    # --- membership -----------------------------------------------------
    def __len__(self) -> int:
        return len(self._records)

    def codes(self) -> list[str]:
        return sorted(self._records)

    def record(self, code: str) -> EmployeeRecord | None:
        return self._records.get(code)

    def name_of(self, code: str | None) -> str:
        rec = self._records.get(code) if code else None
        return rec.name if rec else (code or "")

    def samples(self, code: str) -> np.ndarray:
        return self._samples[code]

    def add_employee(self, record: EmployeeRecord, embeddings: np.ndarray) -> None:
        """Add or REPLACE an employee's samples."""
        if not _SAFE_CODE.match(record.code):
            raise ValueError("employee code may only contain letters, digits, _ . - (max 64)")
        emb = np.asarray(embeddings, dtype=np.float32)
        if emb.ndim != 2 or emb.shape[1] != self.dim or emb.shape[0] == 0:
            raise ValueError(f"embeddings must be (N>0, {self.dim}), got {emb.shape}")
        norms = np.linalg.norm(emb, axis=1, keepdims=True)
        self._records[record.code] = record
        self._samples[record.code] = emb / np.maximum(norms, 1e-12)
        self._rebuild()

    def remove(self, code: str) -> bool:
        if code not in self._records:
            return False
        del self._records[code], self._samples[code]
        self._rebuild()
        return True

    def _rebuild(self) -> None:
        self._codes = sorted(self._records)
        if not self._codes:
            self._matrix = np.zeros((0, self.dim), np.float32)
            self._offsets = np.zeros(0, np.int64)
            return
        blocks = [self._samples[c] for c in self._codes]
        self._matrix = np.vstack(blocks)
        self._offsets = np.cumsum([0] + [len(b) for b in blocks[:-1]]).astype(np.int64)

    # --- matching -------------------------------------------------------
    def scores(self, embedding: np.ndarray) -> dict[str, float]:
        """Best cosine similarity per employee."""
        if not self._codes:
            return {}
        q = np.asarray(embedding, dtype=np.float32).reshape(-1)
        n = float(np.linalg.norm(q))
        q = q / n if n > 0 else q
        per_employee = np.maximum.reduceat(self._matrix @ q, self._offsets)
        return dict(zip(self._codes, (float(v) for v in per_employee), strict=True))

    def match(self, embedding: np.ndarray, threshold: float, min_margin: float) -> MatchResult:
        sc = self.scores(embedding)
        if not sc:
            return EMPTY_MATCH
        ranked = sorted(sc.items(), key=lambda kv: kv[1], reverse=True)
        best_code, best = ranked[0]
        second = ranked[1][1] if len(ranked) > 1 else -1.0
        margin = best - second
        return MatchResult(best_code, best, second, margin, best >= threshold and margin >= min_margin)

    # --- persistence ----------------------------------------------------
    def save_employee(self, root: str | Path, code: str, key=_USE_ENV) -> Path:
        """Write the employee's templates. With FACE_DATA_KEY set they are encrypted (embeddings.enc), else plain (.npy)."""
        key = crypto.key_from_env() if key is _USE_ENV else key
        d = Path(root) / code
        d.mkdir(parents=True, exist_ok=True)
        rec = self._records[code]
        enc_p, npy_p = d / "embeddings.enc", d / "embeddings.npy"
        if key is not None:
            tmp = d / "embeddings.enc.tmp"
            tmp.write_bytes(crypto.encrypt_array(self._samples[code], key, code))
            tmp.replace(enc_p)
            npy_p.unlink(missing_ok=True)  # never leave a plaintext copy next to the encrypted one
        else:
            if enc_p.exists():
                raise FaceKeyError(f"{code} is stored encrypted but {crypto.ENV_NAME} is not set: refusing to downgrade to plain files")
            np.save(npy_p, self._samples[code])
        meta = {**asdict(rec), "model_name": self.model_name, "dim": self.dim,
                "count": int(len(self._samples[code])),
                "encrypted": key is not None,
                "updated_at": datetime.now(timezone.utc).isoformat()}
        (d / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        return d

    @staticmethod
    def delete_employee_files(root: str | Path, code: str) -> bool:
        if not _SAFE_CODE.match(code):
            return False
        d = Path(root) / code
        if d.is_dir():
            shutil.rmtree(d)
            return True
        return False

    @classmethod
    def load(cls, root: str | Path, model_name: str, dim: int, key=_USE_ENV) -> "Gallery":
        key = crypto.key_from_env() if key is _USE_ENV else key
        gal = cls(model_name, dim)
        root = Path(root)
        if not root.is_dir():
            return gal
        plain_codes = []
        for d in sorted(p for p in root.iterdir() if p.is_dir()):
            meta_p, enc_p, npy_p = d / "meta.json", d / "embeddings.enc", d / "embeddings.npy"
            if not (meta_p.is_file() and (enc_p.is_file() or npy_p.is_file())):
                continue
            try:
                meta = json.loads(meta_p.read_text(encoding="utf-8"))
                if meta.get("model_name") != model_name or int(meta.get("dim", -1)) != dim:
                    logger.warning("GALLERY_SKIP code=%s reason=enrolled with model %s (current %s): re-enroll",
                                   d.name, meta.get("model_name"), model_name)
                    continue
                if enc_p.is_file():
                    if key is None:
                        raise FaceKeyError(f"{d.name} is stored encrypted but {crypto.ENV_NAME} is not set (check .env)")
                    emb = crypto.decrypt_array(enc_p.read_bytes(), key, meta["code"])
                else:
                    emb = np.load(npy_p, allow_pickle=False)
                    plain_codes.append(d.name)
                gal.add_employee(
                    EmployeeRecord(meta["code"], meta.get("name", meta["code"]), meta.get("department", "")), emb)
            except FaceKeyError:
                raise  # a wrong or missing key must stop the program, not silently produce an empty gallery
            except Exception:
                logger.exception("GALLERY_LOAD_ERROR code=%s", d.name)
        if plain_codes and key is not None:
            logger.warning("GALLERY_PLAINTEXT %d employee(s) still stored unencrypted: run scripts/encrypt_enrollment.py", len(plain_codes))
        return gal
