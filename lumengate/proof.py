"""How a buyer shows a server which account they are.

They sign one sentence with the account that paid. No password, no session kept by
the server, and nothing about the payment: who has paid is a question for the chain.

The signature format is SEP-53, which is what `signMessage` in Freighter and other
Stellar wallets produces. The host is part of the sentence, so a signature given to
one site is useless on another.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import time

from stellar_sdk import Keypair
from stellar_sdk.exceptions import BadSignatureError, Ed25519PublicKeyInvalidError

from .errors import BadProof

LONGEST = 7 * 24 * 3600
_PREFIX = b"Stellar Signed Message:\n"


def sentence(host: str, address: str, until: int) -> str:
    return f"Open what I bought at {host}\nAccount: {address}\nValid until: {until}"


def _digest(text: str) -> bytes:
    return hashlib.sha256(_PREFIX + text.encode()).digest()


def make(keypair: Keypair, host: str, seconds: int = 24 * 3600) -> str:
    until = int(time.time()) + seconds
    signature = keypair.sign(_digest(sentence(host, keypair.public_key, until)))
    body = {"address": keypair.public_key, "until": until,
            "signature": base64.b64encode(signature).decode()}
    return base64.b64encode(json.dumps(body).encode()).decode()


def check(header: str, host: str) -> str:
    """Returns the account that signed, or raises BadProof."""
    try:
        body = json.loads(base64.b64decode(header, validate=True))
        address, until = body["address"], body["until"]
        signature = base64.b64decode(body["signature"], validate=True)
        if type(until) is not int or not isinstance(address, str) or len(signature) != 64:
            raise ValueError
        keypair = Keypair.from_public_key(address)
    except (ValueError, KeyError, TypeError, binascii.Error, Ed25519PublicKeyInvalidError) as exc:
        raise BadProof("The signature header could not be read.") from exc
    now = time.time()
    if until < now:
        raise BadProof("That signature has run out. Sign again. You do not have to pay again.")
    if until > now + LONGEST + 300:
        raise BadProof("That signature is valid for too long.")
    try:
        keypair.verify(_digest(sentence(host, address, until)), signature)
    except BadSignatureError as exc:
        raise BadProof("The signature does not match this account and this site.") from exc
    return address
