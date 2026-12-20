"""Secure Tapo/Kasa credential storage via OS Keyring."""

from __future__ import annotations

import contextlib
import logging
import os
from dataclasses import dataclass

import keyring
from keyring.errors import KeyringError, NoKeyringError

from tapodesk import APP_NAME

logger = logging.getLogger(__name__)
KEYRING_SERVICE = APP_NAME


@dataclass(slots=True)
class CredentialStatus:
    has_credentials: bool
    email: str
    backend_available: bool
    backend_name: str
    source: str  # "keyring" | "env" | "memory" | "none"


class CredentialStore:
    """Stores Tapo/Kasa password in the OS keyring without ever writing plaintext to disk."""

    def __init__(self, service_name: str = KEYRING_SERVICE) -> None:
        self.service_name = service_name
        self._session_password: str | None = None
        self._session_email: str | None = None

    def backend_info(self) -> tuple[bool, str]:
        try:
            backend = keyring.get_keyring()
            name = f"{backend.__class__.__module__}.{backend.__class__.__name__}"
            if "fail.Keyring" in name or "null" in name.lower():
                return False, name
            return True, backend.__class__.__name__
        except Exception as exc:
            return False, str(exc)

    def get_password(self, email: str) -> str | None:
        email = (email or "").strip()
        if not email:
            return None

        env_pw = os.environ.get("TAPODESK_PASSWORD")
        if env_pw:
            return env_pw

        if self._session_email == email and self._session_password:
            return self._session_password

        try:
            secret = keyring.get_password(self.service_name, email)
            if secret:
                return secret
        except (NoKeyringError, KeyringError, Exception) as exc:
            logger.warning("OS keyring unavailable while reading password: %s", exc)
        return None

    def set_password(self, email: str, password: str) -> tuple[bool, str]:
        """Store password in OS keyring. Falls back to in-memory session if keyring unavailable."""
        email = (email or "").strip()
        if not email or not password:
            return False, "Email and password are required."

        self._session_email = email
        self._session_password = password

        try:
            keyring.set_password(self.service_name, email, password)
            return True, "keyring"
        except (NoKeyringError, KeyringError, Exception) as exc:
            logger.warning("Could not write to OS keyring (%s); using session memory only.", exc)
            return False, (
                "OS keyring is unavailable in this environment. Credentials are kept in memory "
                "for this session only; set TAPODESK_PASSWORD for headless persistence."
            )

    def delete_password(self, email: str) -> None:
        email = (email or "").strip()
        if self._session_email == email:
            self._session_password = None
            self._session_email = None
        if not email:
            return
        with contextlib.suppress(Exception):
            keyring.delete_password(self.service_name, email)

    def status(self, email: str) -> CredentialStatus:
        email = (email or "").strip()
        available, backend_name = self.backend_info()
        if not email:
            return CredentialStatus(False, "", available, backend_name, "none")

        if os.environ.get("TAPODESK_PASSWORD"):
            return CredentialStatus(True, email, available, backend_name, "env")

        if available:
            try:
                if keyring.get_password(self.service_name, email):
                    return CredentialStatus(True, email, True, backend_name, "keyring")
            except Exception:
                available = False

        if self._session_email == email and self._session_password:
            return CredentialStatus(True, email, available, backend_name, "memory")

        return CredentialStatus(False, email, available, backend_name, "none")
