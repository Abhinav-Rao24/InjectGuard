"""A headless client for the challenge service, used by the harness.

It registers a device credential, asks for a challenge and signs the proof. In a
browser the same steps run in WebCrypto; here they run in Python because the
harness has to know the issued content before it chooses which media to feed the
capture device.
"""
from __future__ import annotations

import base64
import hashlib
import time
from dataclasses import dataclass

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils

ORIGIN = "http://127.0.0.1:8090"


@dataclass
class Issued:
    session_id: str
    challenge_id: str
    token: str
    nonce: str
    content: str
    mode: str
    expires_at_ms: int
    proof: str


class HarnessClient:
    def __init__(self, base: str = ORIGIN):
        self.base = base
        self.key = ec.generate_private_key(ec.SECP256R1())
        der = self.key.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        self.pubkey_b64 = base64.b64encode(der).decode()
        self.session_id = self._session()

    def _post(self, path: str, body: dict) -> dict:
        res = httpx.post(f"{self.base}{path}", json=body, headers={"Origin": ORIGIN}, timeout=15.0)
        res.raise_for_status()
        return res.json()

    def _session(self) -> str:
        return self._post("/v1/session", {"credential_pubkey": self.pubkey_b64, "client_time_ms": int(time.time() * 1000)})[
            "session_id"
        ]

    def issue(self) -> Issued:
        ch = self._post("/v1/challenge", {"session_id": self.session_id})
        msg = f"sbc-v1|{ch['challenge_id']}|{self.session_id}|{ch['nonce']}".encode()
        sig = self.key.sign(msg, ec.ECDSA(hashes.SHA256()))
        der_sig = utils.encode_dss_signature(*utils.decode_dss_signature(sig))
        return Issued(
            session_id=self.session_id,
            challenge_id=ch["challenge_id"],
            token=ch["token"],
            nonce=ch["nonce"],
            content=ch["content"],
            mode=ch["mode"],
            expires_at_ms=ch["expires_at_ms"],
            proof=base64.b64encode(der_sig).decode(),
        )
