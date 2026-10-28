"""AES-GCM encryption of face templates (biometric data) stored on disk.

The key lives in the environment (.env), NEVER next to the data:  FACE_DATA_KEY=<44 characters>.
Create it with  python scripts/make_secrets.py . Without the key the templates cannot be read: keep a copy of the
key somewhere safe (password manager). If the key is lost, employees must be enrolled again.

File format: b"NDE1" + 12-byte random nonce + ciphertext+tag. The employee code is bound to the file as
"associated data", so an encrypted file copied into another employee's folder fails to decrypt.
"""
from __future__ import annotations

import base64
import binascii
import io
import os

import numpy as np

ENV_NAME = "FACE_DATA_KEY"
MAGIC = b"NDE1"
NONCE_LEN = 12
KEY_LEN = 32


class FaceKeyError(RuntimeError):
    """The key is missing, malformed or wrong. Raised loudly: a silent empty gallery would mark everybody unknown."""


def _aesgcm():
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError as e:  # pragma: no cover - depends on the machine
        raise FaceKeyError("The 'cryptography' package is missing. Run: python -m pip install cryptography") from e
    return AESGCM


def generate_key() -> str:
    return base64.urlsafe_b64encode(os.urandom(KEY_LEN)).decode("ascii")


def parse_key(text: str) -> bytes:
    try:
        raw = base64.urlsafe_b64decode(text.strip().encode("ascii"))
    except (binascii.Error, UnicodeEncodeError, ValueError) as e:
        raise FaceKeyError(f"{ENV_NAME} is not valid. Run: python scripts/make_secrets.py") from e
    if len(raw) != KEY_LEN:
        raise FaceKeyError(f"{ENV_NAME} must decode to {KEY_LEN} bytes (44 characters). Run: python scripts/make_secrets.py")
    return raw


def key_from_env() -> bytes | None:
    """The key from the environment, or None if encryption is not set up. A set-but-broken key is an error."""
    value = os.environ.get(ENV_NAME, "").strip()
    return parse_key(value) if value else None


def _aad(code: str) -> bytes:
    return b"novadoor-embeddings:" + code.encode("utf-8")


def encrypt_array(arr: np.ndarray, key: bytes, code: str) -> bytes:
    buf = io.BytesIO()
    np.save(buf, np.asarray(arr, dtype=np.float32), allow_pickle=False)
    nonce = os.urandom(NONCE_LEN)
    return MAGIC + nonce + _aesgcm()(key).encrypt(nonce, buf.getvalue(), _aad(code))


def decrypt_array(blob: bytes, key: bytes, code: str) -> np.ndarray:
    if len(blob) < len(MAGIC) + NONCE_LEN + 16 or not blob.startswith(MAGIC):
        raise FaceKeyError(f"Encrypted file for {code} is damaged or not a NovaDoor file")
    nonce = blob[len(MAGIC):len(MAGIC) + NONCE_LEN]
    try:
        plain = _aesgcm()(key).decrypt(nonce, blob[len(MAGIC) + NONCE_LEN:], _aad(code))
    except Exception as e:  # InvalidTag: wrong key, tampered file, or file moved to another employee
        raise FaceKeyError(f"Cannot decrypt the face data of {code}: wrong {ENV_NAME}, or the file was changed") from e
    return np.load(io.BytesIO(plain), allow_pickle=False)
