"""Checking that an interaction really came from Discord.

Discord signs every request it sends to the interactions endpoint with the application's
Ed25519 key, over the timestamp header followed by the raw body.
https://discord.com/developers/docs/interactions/overview#setting-up-an-endpoint-validating-security-request-headers
"""

from nacl.exceptions import BadSignatureError
from nacl.signing import VerifyKey


def verify_signature(
    public_key_hex: str, signature_hex: str, timestamp: str, body: bytes
) -> bool:
    """True if `signature_hex` is a valid signature of timestamp + body. Never raises."""
    if not (public_key_hex and signature_hex and timestamp):
        return False
    try:
        VerifyKey(bytes.fromhex(public_key_hex)).verify(
            timestamp.encode() + body, bytes.fromhex(signature_hex)
        )
    except (BadSignatureError, ValueError, TypeError):
        return False
    return True
