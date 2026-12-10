"""Password hashing with the standard library's memory-hard scrypt."""

import base64
import hashlib
import hmac
import secrets

N, R, P, KEY_BYTES = 2**14, 8, 1, 32


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


class ScryptPasswordHasher:
    def hash(self, password: str) -> str:
        salt = secrets.token_bytes(16)
        key = hashlib.scrypt(password.encode(), salt=salt, n=N, r=R, p=P, dklen=KEY_BYTES)
        return f"scrypt${N}${R}${P}${_b64(salt)}${_b64(key)}"

    def verify(self, password: str, encoded: str) -> bool:
        try:
            name, n, r, p, salt, expected = encoded.split("$")
            if name != "scrypt":
                return False
            key = hashlib.scrypt(
                password.encode(),
                salt=base64.b64decode(salt),
                n=int(n),
                r=int(r),
                p=int(p),
                dklen=len(base64.b64decode(expected)),
            )
        except ValueError:
            return False
        return hmac.compare_digest(key, base64.b64decode(expected))
