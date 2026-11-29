import hashlib
import hmac
import secrets


def generate_token() -> str:
    """URL-safe random token with 256 bits of entropy."""
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Session tokens are stored hashed, so a database leak does not expose live sessions."""
    return hashlib.sha256(token.encode()).hexdigest()


def tokens_match(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def generate_login_code(digits: int = 6) -> str:
    return f"{secrets.randbelow(10**digits):0{digits}d}"


def hash_login_code(secret_key: str, email: str, code: str) -> str:
    """Keyed hash of a one-time code, bound to the email it was sent to.

    A plain hash of a 6-digit code could be reversed by trying all million values, so the
    server secret is mixed in: a leaked database alone does not reveal valid codes.
    """
    message = f"{email.lower()}:{code}".encode()
    return hmac.new(secret_key.encode(), message, hashlib.sha256).hexdigest()
