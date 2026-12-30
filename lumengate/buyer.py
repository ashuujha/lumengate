"""Lets a script or an AI agent buy, inside limits that the seller cannot move.

    buyer = Buyer(secret, max_per_item="10", budget="50")
    response = await buyer.get("https://shop.example/report")

or from a shell, where the secret comes from LUMENGATE_SECRET:

    python -m lumengate.buyer https://shop.example/report --max 10
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import ipaddress
import os
import random
import socket
import sys
import time

import httpx
from stellar_sdk import Keypair

from . import proof
from .chain import GROUP, NETWORKS, Chain, Terms, deployed, each, people_needed
from .errors import LumengateError, Refused
from .money import XLM, Asset, from_stroops, to_stroops

PAY_BACK = 8  # how many earlier buyers to pay in our own transaction


class OverBudget(LumengateError):
    pass


class StillWaiting(LumengateError):
    """The group is not complete yet. The money stays locked until it is, or until money_back()."""

    def __init__(self, here: int, needed: int) -> None:
        super().__init__(f"{here} of {needed} people are in")
        self.here, self.needed = here, needed


class TooFew(LumengateError):
    """The group did not come together in time. Nothing was paid."""


class BadOffer(LumengateError):
    """The seller asks for something this buyer was not set up to pay."""


class WrongCopy(LumengateError):
    """The seller gave something else than what the contract has on record for every buyer."""

    def __init__(self, response: httpx.Response) -> None:
        super().__init__("this is not the copy that the seller put on the ledger for everybody")
        self.response = response


class Buyer:
    def __init__(self, secret: str, *, max_per_item: str, budget: str, asset: Asset = XLM,
                 network: str = "testnet", contract: str | None = None, rpc: str | None = None,
                 http: httpx.AsyncClient | None = None, trust_seller: bool = False, longest_wait: int = 86_400,
                 local: bool = True) -> None:
        """
        budget        the most to pay in total, for as long as this object lives.
        trust_seller  also pay sellers whose terms promise no refund.
        longest_wait  how many seconds a seller may take before refunds start.
        local         may open addresses on this computer and the network around it. Turn it
                      off when something that reads web pages, such as an assistant, picks the URLs.
        """
        self.trust_seller, self.longest_wait, self.local = trust_seller, longest_wait, local
        self.keypair = Keypair.from_secret(secret)
        self.max_per_item = to_stroops(max_per_item)
        self.budget = to_stroops(budget)
        self.spent = 0
        self.http = http or httpx.AsyncClient(timeout=60)
        net = NETWORKS[network]
        contract = contract or deployed(network)
        if not contract:
            raise ValueError(f"no Lumengate contract is known for {network}")
        self.network = net["id"]
        self.token = asset.contract(net["passphrase"])
        self.chain = Chain(contract, net["passphrase"], rpc or net["rpc"], self.http)
        self.bought: list[Terms] = []
        self.waiting: dict[Terms, int] = {}  # what is locked for groups, in stroops
        self._seen: dict[str, Terms] = {}
        self._lock = asyncio.Lock()

    async def get(self, url: str, params: dict | None = None) -> httpx.Response:
        """The page. Pays for it when that is needed, and checks that it is the right copy."""
        target = httpx.URL(url)
        if params:
            target = target.copy_merge_params(params)
        # One at a time, so that the budget has seen every earlier payment.
        async with self._lock:
            # Asking with our signature first means that nothing is ever bought twice.
            response = await self._open(target)
            if response.status_code != 402:
                return await self._checked(response)
            self._seen[str(response.url)] = await self._pay(response.json())
            return await self._wait_for(response.url)

    async def _wait_for(self, target: httpx.URL) -> httpx.Response:
        for _ in range(10):
            response = await self._open(target)
            if response.status_code != 402 and "Retry-After" not in response.headers:
                break
            await asyncio.sleep(1)
        return await self._checked(response)

    async def _open(self, target: httpx.URL, signed: bool = True) -> httpx.Response:
        host = target.netloc.decode()
        headers = {"PAYMENT-SIGNATURE": proof.make(self.keypair, host, 3600)} if signed else {}
        for _ in range(4):
            if not self.local:
                await _must_be_public(target)
            response = await self.http.get(target, headers=headers, follow_redirects=False)
            if not response.is_redirect:
                return response
            target = target.join(response.headers["location"])
            if target.netloc.decode() != host:  # the signature is for that shop only
                raise BadOffer("the page sends us to another site")
        raise BadOffer("the page sends us round in circles")

    async def _checked(self, response: httpx.Response) -> httpx.Response:
        terms = self._seen.get(str(response.url))
        if response.is_success and terms:
            print_ = (await self.chain.quote(terms))["print"]
            if print_ is not None and print_ != hashlib.sha256(response.content).digest():
                raise WrongCopy(response)
        return response

    async def join(self, url: str, at_most: str, *, patience: float, every: float = 5, stay: bool = False) -> httpx.Response:
        """Buys it together with others, for `at_most` or less, or not at all.

        The contract locks the money and buys for everybody as soon as enough have joined.
        After `patience` seconds without that, this takes the money back and raises TooFew.
        With `stay` it keeps the place instead and raises StillWaiting: call again to go on
        waiting, or money_back() to give up. A place from an earlier run of the program is
        found again, so locked money is never forgotten.
        """
        most = to_stroops(at_most)
        async with self._lock:
            response = await self._open(httpx.URL(url))
            if response.status_code != 402:
                await self._places()
                return await self._checked(response)
            terms, target, me = self._terms(response.json()), response.url, self.keypair.public_key
            quote = await self.chain.quote(terms)
            mine = next((p["most"] for p in await self.chain.waiting(terms) if p["buyer"] == me), None)
            if mine is None and quote["next"] <= most:
                self._seen[str(target)] = await self._pay(response.json())
                return await self._wait_for(target)
            if mine is None:
                self._afford(most)
                try:
                    needed = people_needed(terms.price, terms.floor, most)
                except ValueError as exc:
                    raise BadOffer(str(exc)) from exc
                if needed > quote["buyers"] + GROUP:
                    raise BadOffer(f"that takes {needed} people, and only {GROUP} can wait at a time. Offer more")
                await self._spend(most, self.chain.join(self.keypair, terms, most))
                mine = most
            elif terms not in self.waiting:
                self.spent += mine  # locked by an earlier run of this program. It is ours, and it counts
            self.waiting[terms] = mine
            needed = people_needed(terms.price, terms.floor, mine)
            end, stepped_back = time.monotonic() + patience, False
            while await self.chain.seat(terms, me) is None:
                line = await self.chain.waiting(terms)
                had = (await self.chain.quote(terms))["buyers"]
                if all(p["buyer"] != me for p in line):
                    if await self.chain.seat(terms, me):
                        break  # bought between the two questions
                    self._unlock(terms)
                    raise TooFew("the group was full, and somebody who offered more took this place. The money is back")
                if _complete(terms, [p["most"] for p in line], had):
                    # Everybody sees at the same moment that the group is complete. The first
                    # in line pays the fee. The others step in when that takes too long.
                    if line[0]["buyer"] != me and not stepped_back:
                        stepped_back = True
                        await self._seat_within(terms, 12 + random.random() * 12)
                        continue
                    try:
                        await self.chain.start(self.keypair, terms)
                    except Refused:  # somebody else was faster, or somebody just left
                        await asyncio.sleep(0.5)
                elif time.monotonic() > end:
                    if stay:
                        raise StillWaiting(min(had + sum(p["most"] >= mine for p in line), needed), needed)
                    try:
                        await self.chain.leave(self.keypair, terms)
                    except Refused:
                        if await self.chain.seat(terms, me) is None:
                            raise
                        break  # it was bought in that very second
                    self._unlock(terms)
                    raise TooFew(f"not enough people joined at {at_most}. The money is back")
                else:
                    await asyncio.sleep(every)
            self.waiting.pop(terms, None)
            self.bought.append(terms)
            self._seen[str(target)] = terms
            return await self._wait_for(target)

    async def _places(self) -> None:
        """A group can be bought for us while we are not looking."""
        for terms in list(self.waiting):
            if await self.chain.seat(terms, self.keypair.public_key):
                self.waiting.pop(terms)
                self.bought.append(terms)

    def _unlock(self, terms: Terms) -> int:
        most = self.waiting.pop(terms, 0)
        self.spent -= most
        return most

    async def _spend(self, amount: int, payment) -> str:
        # Counted before sending: a lost connection can still mean a payment.
        self.spent += amount
        try:
            return await payment
        except Refused:  # the network said no, so nothing was paid
            self.spent -= amount
            raise

    async def _seat_within(self, terms: Terms, seconds: float) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end and await self.chain.seat(terms, self.keypair.public_key) is None:
            await asyncio.sleep(1)

    async def money_back(self, groups: bool = True) -> int:
        """Collects everything that is ours: refunds from sellers who did not deliver, what
        later buyers paid back, and, unless `groups` is off, the money that is locked for
        groups which have not come together. Returns how much came, in stroops."""
        came, me = 0, self.keypair.public_key
        async with self._lock:
            await self._places()
            for terms in list(self.waiting) if groups else []:
                if await self.chain.seat(terms, me) is None:
                    try:
                        await self.chain.leave(self.keypair, terms)
                    except Refused:
                        # Not waiting any more: bought in this second, or pushed out and paid back.
                        if await self.chain.seat(terms, me) is None:
                            self._unlock(terms)
                        continue
                    came += self._unlock(terms)
            for terms in list(self.bought):
                seat, quote = await self.chain.seat(terms, me), await self.chain.quote(terms)
                if seat and quote["until"] and quote["until"] < time.time():
                    try:
                        while await self.chain.seat(terms, me):
                            await self.chain.refund(self.keypair, terms)
                    except Refused:
                        continue  # the ledger's clock is a little behind ours. Next time
                    came += seat["paid"] - seat["back"]
                    seat = None
                elif seat and seat["owed"]:
                    came += seat["owed"]
                    await self.chain.claim(self.keypair, terms, me)
                if seat is None:
                    self.bought.remove(terms)
        return came

    async def get_when(self, url: str, at_most: str, *, patience: float, every: float = 10) -> httpx.Response:
        """Buys as soon as the price has fallen to `at_most`. Gives up after `patience` seconds.

        Early buyers lose nothing by going first if others follow, so this is for buyers
        who would rather not have it than pay more.
        """
        limit, wanted = self.max_per_item, to_stroops(at_most)
        if wanted > limit:
            raise OverBudget("that is over the limit for one item")
        end = asyncio.get_running_loop().time() + patience
        while True:
            try:
                self.max_per_item = wanted
                return await self.get(url)
            except OverBudget:
                if self.spent + wanted > self.budget or asyncio.get_running_loop().time() + every > end:
                    raise
            finally:
                self.max_per_item = limit
            await asyncio.sleep(every)

    async def look(self, url: str) -> dict:
        """What it costs now, how many have it, and what the seller promises. Buys nothing."""
        response = await self._open(httpx.URL(url), signed=False)
        if response.status_code != 402:
            return {"url": url, "for_sale": False, "status": response.status_code}
        terms = self._terms(response.json())
        quote = await self.chain.quote(terms)
        return {
            "url": url, "for_sale": True, "price_now": from_stroops(quote["next"]),
            "first_price": from_stroops(terms.price), "never_below": from_stroops(terms.floor),
            "buyers": quote["buyers"], "waiting_for_a_group": len(await self.chain.waiting(terms)), "refund_if_not_delivered_in_seconds": terms.wait or None,
            "sha256": quote["print"].hex() if quote["print"] else None,
        }

    def _terms(self, offer: dict) -> Terms:
        want = next((a for a in offer.get("accepts", []) if a.get("scheme") == "equal-share"), None)
        if want is None:
            raise BadOffer("the seller offers no equal-share price")
        terms = Terms.from_json(want["extra"]["terms"])
        if want["network"] != self.network or want["payTo"] != self.chain.contract:
            raise BadOffer("the seller uses another network or another contract")
        if terms.token != self.token:
            raise BadOffer("the seller wants another asset")
        if not self.trust_seller and not 0 < terms.wait <= self.longest_wait:
            raise BadOffer("the seller promises no refund in time. Set trust_seller=True to buy anyway")
        return terms

    def _afford(self, price: int) -> None:
        if price > self.max_per_item:
            raise OverBudget(f"{from_stroops(price)} is over the limit for one item")
        if self.spent + price > self.budget:
            raise OverBudget(f"{from_stroops(price)} would go over the budget")

    async def _pay(self, offer: dict) -> Terms:
        terms = self._terms(offer)
        # The price comes from the contract. What the seller says it is does not matter.
        price = (await self.chain.quote(terms))["next"]
        self._afford(price)
        before = await self.chain.buyers(terms)
        most = sorted((b for b in before), key=lambda b: -(b["paid"] - b["back"]))[:PAY_BACK]
        await self._spend(price, self.chain.buy(self.keypair, terms, price, [b["buyer"] for b in most]))
        self.bought.append(terms)
        return terms

    async def really_spent(self) -> int:
        """What everything has cost by now, in stroops. It goes down as others buy."""
        seats = [await self.chain.seat(t, self.keypair.public_key) for t in self.bought]
        return sum(s["paid"] - s["back"] - s["owed"] for s in seats if s)


def _complete(terms: Terms, waiting: list[int], had: int) -> bool:
    """Whether the contract would buy for a group now. The same rule as in `start`."""
    return any(sum(m >= each(terms.price, terms.floor, had + k) for m in waiting) >= k for k in range(1, len(waiting) + 1))


async def _must_be_public(url: httpx.URL) -> None:
    """Stops a web page from making an assistant ask machines that only this computer can reach."""
    found = []
    if url.scheme in ("http", "https") and url.host:
        try:
            found = await asyncio.to_thread(socket.getaddrinfo, url.host, url.port or 443, type=socket.SOCK_STREAM)
        except OSError:
            pass
    if not found or not all(ipaddress.ip_address(f[4][0].split("%")[0]).is_global for f in found):
        raise BadOffer(f"{url.host or url} is not a public address")


async def _main() -> int:
    cli = argparse.ArgumentParser(prog="python -m lumengate.buyer", description="Buy one page and print it.")
    cli.add_argument("url")
    cli.add_argument("--max", required=True, help="the most to pay, such as 10")
    cli.add_argument("--network", default="testnet", choices=list(NETWORKS))
    args = cli.parse_args()
    secret = os.environ.get("LUMENGATE_SECRET")
    if not secret:
        cli.error("set LUMENGATE_SECRET to the secret key of the paying account")
    buyer = Buyer(secret, max_per_item=args.max, budget=args.max, network=args.network)
    try:
        response = await buyer.get(args.url)
    except LumengateError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(response.text)
    print(f"paid {from_stroops(buyer.spent)}, sha256 {hashlib.sha256(response.content).hexdigest()}", file=sys.stderr)
    return 0 if response.is_success else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(_main()))
