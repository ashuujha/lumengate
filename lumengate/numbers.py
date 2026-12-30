"""What the contract did, counted from the events that it wrote on the ledger.

Nothing here is kept by the shop. Anybody can ask Stellar for the same events and count again.
"""
from __future__ import annotations

import asyncio
import time

from stellar_sdk import scval

from .chain import Chain
from .errors import ChainDown

KINDS = ("bought", "joined", "paid_back", "refunded", "delivered", "left")


class Numbers:
    def __init__(self, chain: Chain) -> None:
        self._chain = chain
        self._lock = asyncio.Lock()
        self._forget()

    def _forget(self) -> None:
        self._cursor: str | None = None
        self._from = ""
        self._seen: set[str] = set()
        self._count = dict.fromkeys(KINDS, 0)
        self._buyers: set[str] = set()
        self._items: set[str] = set()
        self._last: list[dict] = []
        self._read = 0.0

    async def now(self) -> dict:
        async with self._lock:
            if time.monotonic() - self._read > 10 or not self._read:
                await self._catch_up()
                self._read = time.monotonic()
            return {"since": self._from, "contract": self._chain.contract, "purchases": self._count["bought"],
                    "buyers": len(self._buyers), "items": len(self._items), "joined": self._count["joined"],
                    "paid_back": self._count["paid_back"], "refunded": self._count["refunded"], "latest": self._last[::-1]}

    async def _catch_up(self) -> None:
        where = {"filters": [{"type": "contract", "contractIds": [self._chain.contract]}]}
        for _ in range(60):  # one answer covers a limited stretch of ledgers
            if self._cursor is None:
                health = await self._chain.call("getHealth", {})
                if "oldestLedger" not in health:
                    raise ChainDown("This Stellar server keeps no history to count.")
                start = health["oldestLedger"] + 20  # the oldest ones are about to go
                page = await self._chain.call("getEvents", {**where, "startLedger": start, "pagination": {"limit": 1000}})
            else:
                page = await self._chain.call("getEvents", {**where, "pagination": {"cursor": self._cursor, "limit": 1000}})
            for event in page["events"]:
                self._add(event)
            before, self._cursor = self._cursor, page.get("cursor") or self._cursor
            if self._cursor is None or self._cursor == before or int(self._cursor.split("-")[0]) >> 32 >= page["latestLedger"]:
                return

    def _add(self, event: dict) -> None:
        if event["id"] in self._seen:
            return
        self._seen.add(event["id"])
        self._from = self._from or event["ledgerClosedAt"]  # they come in order
        topics = [scval.to_native(t) for t in event["topic"]]
        kind = topics[0]
        if kind not in KINDS:
            return
        self._count[kind] += 1
        self._items.add(topics[1].hex())
        who = topics[2].address if len(topics) > 2 else None
        if kind == "bought":
            self._buyers.add(who)
        if kind == "delivered" or kind == "left":
            return
        # One transaction, one line: a purchase, and how many earlier buyers it paid back.
        line = next((e for e in self._last if e["tx"] == event["txHash"]), None)
        if line:
            line["paid_back"] += kind == "paid_back"
            line["people"] += kind == line["what"]
            return
        data = scval.to_native(event["value"])
        amount = data.get("each", data.get("amount", data.get("most")))
        self._last.append({"what": kind, "who": who, "amount": str(amount), "number": data.get("number"),
                           "at": event["ledgerClosedAt"], "tx": event["txHash"],
                           "paid_back": int(kind == "paid_back"), "people": 1})
        del self._last[:-8]
