"""Genuine-vs-impostor score statistics used to pick the match threshold."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .gallery import Gallery


@dataclass(frozen=True, slots=True)
class ScoreStats:
    genuine: np.ndarray
    impostor: np.ndarray

    def summary(self) -> dict[str, float]:
        out: dict[str, float] = {}
        if len(self.genuine):
            g = self.genuine
            out.update(genuine_n=len(g), genuine_min=float(g.min()), genuine_p5=float(np.percentile(g, 5)),
                       genuine_median=float(np.median(g)))
        if len(self.impostor):
            i = self.impostor
            out.update(impostor_n=len(i), impostor_max=float(i.max()),
                       impostor_p99=float(np.percentile(i, 99)), impostor_median=float(np.median(i)))
        return out

    def suggest_threshold(self, safety: float = 0.03) -> float | None:
        """Just above the highest impostor score. None if there is nothing to compare against."""
        if not len(self.impostor):
            return None
        return float(self.impostor.max() + safety)

    def genuine_pass_rate(self, threshold: float) -> float:
        return float((self.genuine >= threshold).mean()) if len(self.genuine) else float("nan")

    def impostor_false_accept_rate(self, threshold: float) -> float:
        return float((self.impostor >= threshold).mean()) if len(self.impostor) else float("nan")


def _pairwise(a: np.ndarray, b: np.ndarray | None = None) -> np.ndarray:
    if b is None:
        sims = a @ a.T
        return sims[np.triu_indices(len(a), k=1)]
    return (a @ b.T).reshape(-1)


def compute_score_stats(gallery: Gallery, extra_impostors: np.ndarray | None = None) -> ScoreStats:
    codes = gallery.codes()
    genuine = [_pairwise(gallery.samples(c)) for c in codes if len(gallery.samples(c)) >= 2]
    impostor = [_pairwise(gallery.samples(a), gallery.samples(b))
                for i, a in enumerate(codes) for b in codes[i + 1:]]
    if extra_impostors is not None and len(extra_impostors):
        e = np.asarray(extra_impostors, dtype=np.float32)
        e = e / np.maximum(np.linalg.norm(e, axis=1, keepdims=True), 1e-12)
        impostor += [_pairwise(gallery.samples(c), e) for c in codes]
    cat = lambda parts: np.concatenate(parts) if parts else np.zeros(0, np.float32)  # noqa: E731
    return ScoreStats(cat(genuine), cat(impostor))
