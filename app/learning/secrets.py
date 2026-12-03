"""Cross-platform API key encryption with legacy Windows DPAPI compatibility."""

from __future__ import annotations

import base64
import ctypes
import json
import os
import threading
from ctypes import wintypes
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.auth.windows_security import restrict_windows_acl

_CRYPTPROTECT_UI_FORBIDDEN = 0x1
_AEAD_PREFIX = "sfkey:v2:"


class _DataBlob(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_byte)),
    ]


def _blob(data: bytes) -> tuple[_DataBlob, ctypes.Array]:
    buffer = ctypes.create_string_buffer(data, len(data))
    return (
        _DataBlob(
            len(data),
            ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte)),
        ),
        buffer,
    )


def dpapi_protect(plaintext: str) -> str:
    if os.name != "nt":
        raise RuntimeError("当前环境不支持 Windows DPAPI")
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    in_blob, _buffer = _blob(plaintext.encode("utf-8"))
    out_blob = _DataBlob()
    ok = crypt32.CryptProtectData(
        ctypes.byref(in_blob),
        None,
        None,
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    )
    if not ok:
        raise OSError(ctypes.get_last_error(), "CryptProtectData 失败")
    try:
        encrypted = ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)
    return base64.b64encode(encrypted).decode("ascii")


def dpapi_unprotect(token: str) -> str:
    if os.name != "nt":
        raise RuntimeError("当前环境不支持 Windows DPAPI")
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    raw = base64.b64decode(token)
    in_blob, _buffer = _blob(raw)
    out_blob = _DataBlob()
    ok = crypt32.CryptUnprotectData(
        ctypes.byref(in_blob),
        None,
        None,
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    )
    if not ok:
        raise OSError(ctypes.get_last_error(), "CryptUnprotectData 失败")
    try:
        decrypted = ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)
    return decrypted.decode("utf-8")


class SecretStore:
    def __init__(self, keyring_path: Path) -> None:
        self.keyring_path = Path(keyring_path)
        self._lock = threading.RLock()
        self._keyring = self._load_or_create()

    def _load_or_create(self) -> dict:
        with self._lock:
            self.keyring_path.parent.mkdir(parents=True, exist_ok=True)
            restrict_windows_acl(self.keyring_path.parent, directory=True)
            if self.keyring_path.is_file():
                restrict_windows_acl(self.keyring_path)
                value = json.loads(self.keyring_path.read_text(encoding="utf-8"))
                if value.get("version") != 1 or not value.get("keys"):
                    raise ValueError("密钥环格式无效")
                return value
            value = {
                "version": 1,
                "active": "key-1",
                "keys": {"key-1": base64.b64encode(os.urandom(32)).decode("ascii")},
            }
            self._write(value)
            return value

    def _write(self, value: dict) -> None:
        self.keyring_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.keyring_path.with_suffix(self.keyring_path.suffix + ".tmp")
        descriptor = os.open(
            temporary,
            os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
            0o600,
        )
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump(value, handle, ensure_ascii=False, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(temporary, 0o600)
            temporary.replace(self.keyring_path)
            restrict_windows_acl(self.keyring_path)
        finally:
            temporary.unlink(missing_ok=True)

    def _key(self, key_id: str | None = None) -> tuple[str, bytes]:
        selected = key_id or str(self._keyring["active"])
        encoded = self._keyring.get("keys", {}).get(selected)
        if not encoded:
            raise ValueError("找不到对应的密钥版本")
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) != 32:
            raise ValueError("密钥版本长度无效")
        return selected, raw

    def protect(self, plaintext: str) -> str:
        if not isinstance(plaintext, str) or not plaintext:
            raise ValueError("密钥内容不能为空")
        key_id, key = self._key()
        nonce = os.urandom(12)
        ciphertext = AESGCM(key).encrypt(
            nonce,
            plaintext.encode("utf-8"),
            key_id.encode("ascii"),
        )
        payload = base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")
        return f"{_AEAD_PREFIX}{key_id}:{payload}"

    def unprotect(self, token: str) -> str:
        if not token.startswith(_AEAD_PREFIX):
            if os.name == "nt":
                return dpapi_unprotect(token)
            raise ValueError("旧 DPAPI 密文只能在原 Windows 用户环境解密，请重新录入 Key")
        try:
            remainder = token[len(_AEAD_PREFIX):]
            key_id, payload = remainder.split(":", 1)
            raw = base64.urlsafe_b64decode(payload.encode("ascii"))
            nonce, ciphertext = raw[:12], raw[12:]
            _key_id, key = self._key(key_id)
            plaintext = AESGCM(key).decrypt(
                nonce,
                ciphertext,
                key_id.encode("ascii"),
            )
            return plaintext.decode("utf-8")
        except Exception as exc:
            raise ValueError("API Key 无法解密") from exc

    def rotate(self) -> dict:
        with self._lock:
            next_index = len(self._keyring.get("keys", {})) + 1
            key_id = f"key-{next_index}"
            self._keyring["keys"][key_id] = base64.b64encode(os.urandom(32)).decode("ascii")
            self._keyring["active"] = key_id
            self._write(self._keyring)
            return {"active_key_id": key_id, "key_count": len(self._keyring["keys"])}


def protect(plaintext: str) -> str:
    """Legacy function used only by old callers."""
    return dpapi_protect(plaintext)


def unprotect(token: str) -> str:
    """Legacy function used only by old callers."""
    return dpapi_unprotect(token)
