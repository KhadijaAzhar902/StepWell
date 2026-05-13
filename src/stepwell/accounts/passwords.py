"""Password hashing with scrypt, at the strength OWASP recommends."""

import asyncio
import hashlib
import hmac
import secrets

_LOG_N, _R, _P = 16, 8, 2


def _scrypt(password: str, salt: bytes, log_n: int, r: int, p: int) -> bytes:
    n = 1 << log_n
    return hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, maxmem=256 * n * r)


class Passwords:
    def __init__(self) -> None:
        # Each hash needs 64 MB, so a rush of sign-ins must queue, not exhaust memory.
        self._slots = asyncio.Semaphore(4)

    async def hash(self, password: str) -> str:
        salt = secrets.token_bytes(16)
        async with self._slots:
            digest = await asyncio.to_thread(_scrypt, password, salt, _LOG_N, _R, _P)
        return f"scrypt${_LOG_N}${_R}${_P}${salt.hex()}${digest.hex()}"

    async def matches(self, password: str, stored: str | None) -> bool:
        """Takes as long for an unknown account, so timing does not reveal who has one."""
        known = stored or f"scrypt${_LOG_N}${_R}${_P}${'00' * 16}${'00' * 64}"
        _, log_n, r, p, salt, digest = known.split("$")
        cost = int(log_n), int(r), int(p)
        async with self._slots:
            actual = await asyncio.to_thread(_scrypt, password, bytes.fromhex(salt), *cost)
        return hmac.compare_digest(actual, bytes.fromhex(digest)) and stored is not None
