"""End-to-end encryption (P-256 ECDH + HKDF-SHA256 + AES-256-GCM) and QR encoding for FETCH Sync."""

from __future__ import annotations

import base64
import io
import json
import os
import socket
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import qrcode
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

_E2EE_SALT = b"fetch-sync-e2ee-v1"
_E2EE_INFO = b"fetch-sync-transfer"


@dataclass
class DeviceIdentity:
    device_id: str
    device_name: str
    platform: str
    private_pem: str
    public_key_b64: str  # SPKI DER base64 (compatible with Android X509EncodedKeySpec & Node SPKI)
    relay_url: str
    auth_token: str = ""
    registered_relay_url: str = ""
    remote_clipboard_enabled: bool = True
    remote_notifications_enabled: bool = True


def _default_device_name() -> str:
    host = socket.gethostname().strip()
    return f"{host} (PC)" if host else "Windows PC"


def generate_ec_keypair() -> tuple[str, str]:
    """Generate NIST P-256 keypair -> (private_pkcs8_pem, spki_der_b64)."""
    priv = ec.generate_private_key(ec.SECP256R1())
    priv_pem = priv.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")
    pub_der = priv.public_key().public_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return priv_pem, base64.b64encode(pub_der).decode("ascii")


def load_or_create_identity(identity_path: Path, default_relay_url: str) -> DeviceIdentity:
    if identity_path.exists():
        try:
            raw = json.loads(identity_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and raw.get("device_id") and raw.get("private_pem") and raw.get("public_key_b64"):
                return DeviceIdentity(
                    device_id=str(raw["device_id"]),
                    device_name=str(raw.get("device_name") or _default_device_name()),
                    platform=str(raw.get("platform") or "windows"),
                    private_pem=str(raw["private_pem"]),
                    public_key_b64=str(raw["public_key_b64"]),
                    relay_url=str(raw.get("relay_url") or default_relay_url),
                    auth_token=str(raw.get("auth_token") or ""),
                    registered_relay_url=str(raw.get("registered_relay_url") or ""),
                    remote_clipboard_enabled=bool(raw.get("remote_clipboard_enabled", True)),
                    remote_notifications_enabled=bool(raw.get("remote_notifications_enabled", True)),
                )
        except (OSError, ValueError):
            pass

    priv_pem, pub_b64 = generate_ec_keypair()
    ident = DeviceIdentity(
        device_id=str(uuid.uuid4()),
        device_name=_default_device_name(),
        platform="windows",
        private_pem=priv_pem,
        public_key_b64=pub_b64,
        relay_url=default_relay_url,
    )
    save_identity(identity_path, ident)
    return ident


def save_identity(identity_path: Path, ident: DeviceIdentity) -> None:
    identity_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "device_id": ident.device_id,
        "device_name": ident.device_name,
        "platform": ident.platform,
        "private_pem": ident.private_pem,
        "public_key_b64": ident.public_key_b64,
        "relay_url": ident.relay_url,
        "auth_token": ident.auth_token,
        "registered_relay_url": ident.registered_relay_url,
        "remote_clipboard_enabled": ident.remote_clipboard_enabled,
        "remote_notifications_enabled": ident.remote_notifications_enabled,
    }
    tmp = identity_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    tmp.replace(identity_path)


def derive_shared_aes_key(private_pem: str, peer_public_b64: str) -> bytes:
    """Derive 32-byte AES-256-GCM key via ECDH(P-256) + HKDF-SHA256."""
    priv = serialization.load_pem_private_key(private_pem.encode("utf-8"), password=None)
    peer_der = base64.b64decode(peer_public_b64)
    peer_pub = serialization.load_der_public_key(peer_der)
    shared_secret = priv.exchange(ec.ECDH(), peer_pub)  # type: ignore[arg-type]
    return HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=_E2EE_SALT,
        info=_E2EE_INFO,
    ).derive(shared_secret)


def encrypt_json_payload(private_pem: str, peer_public_b64: str, payload: dict[str, Any]) -> tuple[str, str]:
    """Return (ciphertext_b64, nonce_b64) for AES-256-GCM encrypted payload."""
    key = derive_shared_aes_key(private_pem, peer_public_b64)
    nonce = os.urandom(12)
    pt = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    ct = AESGCM(key).encrypt(nonce, pt, None)
    return base64.b64encode(ct).decode("ascii"), base64.b64encode(nonce).decode("ascii")


def decrypt_json_payload(private_pem: str, peer_public_b64: str, ciphertext_b64: str, nonce_b64: str) -> dict[str, Any]:
    """Decrypt and verify AES-256-GCM payload from paired peer."""
    key = derive_shared_aes_key(private_pem, peer_public_b64)
    nonce = base64.b64decode(nonce_b64)
    ct = base64.b64decode(ciphertext_b64)
    pt = AESGCM(key).decrypt(nonce, ct, None)
    parsed = json.loads(pt.decode("utf-8"))
    if not isinstance(parsed, dict):
        raise ValueError("Invalid encrypted payload structure")
    return parsed


def build_qr_png_bytes(text: str, box_size: int = 8) -> bytes:
    """Render a crisp high-contrast PNG QR code image."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=box_size,
        border=2,
    )
    qr.add_data(text)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#111114", back_color="#FFFFFF")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()
