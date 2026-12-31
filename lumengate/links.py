"""Sell a text without writing code, and without the shop keeping a database.

The link itself holds the text, encrypted with a key that only the shop has. Whoever
has the link can read the title and the price. The text comes out after the payment.
"""
from __future__ import annotations

import base64
import hashlib
import json
import zlib
from dataclasses import dataclass

from nacl.exceptions import CryptoError
from nacl.secret import SecretBox
from stellar_sdk import StrKey

from .errors import LumengateError
from .chain import GROUP
from .money import from_stroops, to_stroops

LONGEST_TEXT, LONGEST_TITLE, LONGEST_SAMPLE = 4_000, 80, 300
LONGEST_LINK = 3_000  # so that the link fits in every browser, proxy and header


class BadLink(LumengateError):
    status = 400


@dataclass(frozen=True)
class Item:
    title: str
    text: str
    price: int
    floor: int
    pay_to: str
    preview: str = ""  # a free sample, which everybody sees
    file: str = ""     # where the encrypted file is, when it is a file and not a text
    goal: int = 0      # how many buyers the seller hopes for. The page then offers a group first
    sha256: str = ""   # for a file: what it was when the link was made. It cannot change afterwards
    size: int = 0
    kind: str = ""


class Links:
    def __init__(self, secret: str) -> None:
        self._box = SecretBox(hashlib.sha256(b"lumengate links " + secret.encode()).digest())

    def make(self, title: object, text: object, price: object, floor: object, pay_to: object,
             preview: object = "", goal: object = 0, file: object = "") -> str:
        """Checks everything that a stranger typed, and returns the end of the link."""
        if not all(isinstance(v, str) for v in (title, text, price, floor, pay_to, preview)):
            raise BadLink("Fill in every field.")
        title, text, pay_to, preview = " ".join(title.split()), text.strip(), pay_to.strip(), preview.strip()
        if len(preview) > LONGEST_SAMPLE:
            raise BadLink(f"The free sample can have {LONGEST_SAMPLE} characters.")
        if not title or len(title) > LONGEST_TITLE or not title.isprintable():
            raise BadLink(f"The title needs 1 to {LONGEST_TITLE} characters.")
        found = self.open_file(file) if file else []
        if found:
            text = ""
        elif file:
            raise BadLink("The file did not arrive. Choose it again.")
        elif not text or len(text) > LONGEST_TEXT:
            raise BadLink(f"The text needs 1 to {LONGEST_TEXT} characters. For something longer, sell a link to it.")
        try:
            top, low = to_stroops(price.strip()), to_stroops(floor.strip() or "0", zero_ok=True)
        except (ValueError, TypeError) as exc:
            raise BadLink("Write the prices as numbers, such as 10 or 0.5.") from exc
        if low > top:
            raise BadLink("The lowest price cannot be higher than the first price.")
        goal = check_goal(goal, top, low)
        if not StrKey.is_valid_ed25519_public_key(pay_to):
            raise BadLink("That is not a Stellar address. It starts with G and has 56 characters.")
        body = json.dumps([title, text, top, low, pay_to, preview, goal, *found], ensure_ascii=False, separators=(",", ":")).encode()
        sealed = base64.urlsafe_b64encode(self._box.encrypt(zlib.compress(body, 9))).decode().rstrip("=")
        if len(sealed) > LONGEST_LINK:
            raise BadLink("That makes the link too long. Shorten the text, or sell a private link to it.")
        return sealed

    def open(self, sealed: str) -> Item | None:
        """None for anything that this shop did not make."""
        try:
            raw = base64.urlsafe_b64decode(sealed + "=" * (-len(sealed) % 4))
            if base64.urlsafe_b64encode(raw).decode().rstrip("=") != sealed:
                return None  # a second spelling of the same link would be a second item
            # Links from before samples and goals have five parts.
            title, text, price, floor, pay_to, *more = json.loads(zlib.decompress(self._box.decrypt(raw)))
            # Links from before file fingerprints have eight.
            none = ("", 0, "", "", 0, "")
            preview, goal, file, sha256, size, kind = (*more, *none[len(more):])
        except (ValueError, CryptoError, zlib.error):
            return None
        return Item(title, text, price, floor, pay_to, preview, file, goal, sha256, size, kind)

    # A file goes to the store encrypted. The store never sees what it holds, and the way
    # to it is inside the link, which only this shop can read.

    def lock(self, body: bytes) -> bytes:
        return bytes(self._box.encrypt(body))

    def unlock(self, body: bytes) -> bytes:
        return self._box.decrypt(body)

    def seal_file(self, where: str, body: bytes) -> str:
        """What the seller's browser hands back when it makes the link: where the file is, and its
        fingerprint, size and type. The link holds them, and the link is part of the item's name
        in the contract. So a seller cannot promise one file and hand out another."""
        facts = [where, hashlib.sha256(body).hexdigest(), len(body), kind_of(body)]
        return base64.urlsafe_b64encode(self._box.encrypt(b"file " + json.dumps(facts).encode())).decode()

    def open_file(self, sealed: object) -> list:
        try:
            raw = self._box.decrypt(base64.urlsafe_b64decode(str(sealed)))
        except (ValueError, CryptoError):
            return []
        return json.loads(raw[5:]) if raw.startswith(b"file [") else []

    @staticmethod
    def info(item: Item, wait: int) -> dict:
        return {"price": from_stroops(item.price), "floor": from_stroops(item.floor), "asset": "XLM", "wait": wait, "title": item.title,
                "preview": item.preview, "goal": item.goal,
                "file": {"sha256": item.sha256, "bytes": item.size, "type": item.kind} if item.sha256 else None}


def kind_of(body: bytes) -> str:
    """The type of a file, by what is in it. Only types that cannot run anything."""
    for start, kind in ((b"%PDF-", "application/pdf"), (b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg")):
        if body.startswith(start):
            return kind
    raise BadLink("Only PDF, PNG and JPG files can be sold here.")


def check_goal(goal: object, price: int, floor: int) -> int:
    """A goal is a number of buyers that one group can hold. 0 means none."""
    if isinstance(goal, str) and goal.strip().isascii() and goal.strip().isdigit() and len(goal.strip()) < 4:
        goal = int(goal)
    if type(goal) is not int or not (goal == 0 or 2 <= goal <= GROUP):
        raise BadLink(f"A goal is 2 to {GROUP} buyers.")
    if goal and price == floor:
        raise BadLink("With a goal, the price has to fall as buyers come.")
    return goal
