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
import os
import sys

import httpx
from stellar_sdk import Keypair

from . import proof
from .chain import NETWORKS, Chain, Terms, deployed
from .errors import LumengateError
from .money import XLM, Asset, from_stroops, to_stroops

PAY_BACK = 8  # how many earlier buyers to pay in our own transaction


class OverBudget(LumengateError):
    pass


class BadOffer(LumengateError):
    """The seller asks for something this buyer was not set up to pay."""


class Buyer:
    def __init__(self, secret: str, *, max_per_item: str, budget: str, asset: Asset = XLM,
                 network: str = "testnet", contract: str | None = None, rpc: str | None = None,
                 http: httpx.AsyncClient | None = None) -> None:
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
        self._lock = asyncio.Lock()

    async def get(self, url: str, params: dict | None = None) -> httpx.Response:
        target = httpx.URL(url)
        if params:
            target = target.copy_merge_params(params)
        host = target.netloc.decode()
        headers = {"PAYMENT-SIGNATURE": proof.make(self.keypair, host, 3600)}
        # One at a time, so that the budget has seen every earlier payment.
        async with self._lock:
            # Asking with our signature first means that nothing is ever bought twice.
            response = await self.http.get(target, headers=headers)
            if response.status_code != 402:
                return response
            await self._pay(response.json())
            for _ in range(10):
                response = await self.http.get(target, headers=headers)
                if response.status_code != 402 and "Retry-After" not in response.headers:
                    return response
                await asyncio.sleep(1)
            return response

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
        response = await self.http.get(url)
        if response.status_code != 402:
            return {"url": url, "for_sale": False, "status": response.status_code}
        terms = self._terms(response.json())
        quote = await self.chain.quote(terms)
        return {
            "url": url, "for_sale": True, "price_now": from_stroops(quote["next"]),
            "first_price": from_stroops(terms.price), "never_below": from_stroops(terms.floor),
            "buyers": quote["buyers"], "refund_if_not_delivered_in_seconds": terms.wait or None,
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
        return terms

    async def _pay(self, offer: dict) -> None:
        terms = self._terms(offer)
        # The price comes from the contract. What the seller says it is does not matter.
        price = (await self.chain.quote(terms))["next"]
        if price > self.max_per_item:
            raise OverBudget(f"{from_stroops(price)} is over the limit for one item")
        if self.spent + price > self.budget:
            raise OverBudget(f"{from_stroops(price)} would go over the budget")
        before = await self.chain.buyers(terms)
        most = sorted((b for b in before), key=lambda b: -(b["paid"] - b["back"]))[:PAY_BACK]
        # Counted before sending: a lost connection can still mean a payment.
        self.spent += price
        await self.chain.buy(self.keypair, terms, price, [b["buyer"] for b in most])
        self.bought.append(terms)

    async def really_spent(self) -> int:
        """What everything has cost by now, in stroops. It goes down as others buy."""
        seats = [await self.chain.seat(t, self.keypair.public_key) for t in self.bought]
        return sum(s["paid"] - s["back"] - s["owed"] for s in seats if s)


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
