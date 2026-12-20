"""Derive the SES SMTP password of an IAM secret access key (SPEC 15b).

Reads the secret access key from stdin, never from an argument (it would stay in the shell's
history), and prints the SMTP password for the region. The algorithm is AWS's own, documented
in "Obtaining Amazon SES SMTP credentials". Nothing is stored or sent.

    aws iam create-access-key --user-name sobreplano-ses-smtp   # by hand, once
    python3 scripts/ses_smtp_password.py us-east-1              # paste the secret, Ctrl-D
"""

import base64
import hashlib
import hmac
import sys

DATE = "11111111"
SERVICE = "ses"
MESSAGE = "SendRawEmail"
TERMINAL = "aws4_request"
VERSION = 0x04


def _sign(key: bytes, message: str) -> bytes:
    return hmac.new(key, message.encode("utf-8"), hashlib.sha256).digest()


def smtp_password(secret_access_key: str, region: str) -> str:
    """The SMTP password AWS derives from a secret access key for one region."""
    signature = _sign(("AWS4" + secret_access_key).encode("utf-8"), DATE)
    for part in (region, SERVICE, TERMINAL, MESSAGE):
        signature = _sign(signature, part)
    return base64.b64encode(bytes([VERSION]) + signature).decode("utf-8")


if __name__ == "__main__":
    region = sys.argv[1] if len(sys.argv) > 1 else "us-east-1"
    secret = sys.stdin.read().strip()
    if not secret:
        raise SystemExit("paste the secret access key on stdin")
    print(smtp_password(secret, region))
