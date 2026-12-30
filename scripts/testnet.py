"""Plays the whole story on Stellar's test network and writes down what happened.

    python scripts/testnet.py

New accounts, free test money, nothing to set up. Writes docs/TESTNET.md.
"""
import asyncio
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
from stellar_sdk import Keypair, scval

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from lumengate.buyer import Buyer, OverBudget  # noqa: E402
from lumengate.chain import NETWORKS, Chain  # noqa: E402
from lumengate.errors import Refused  # noqa: E402
from lumengate.money import from_stroops, to_stroops  # noqa: E402

NET = NETWORKS["testnet"]
FRIENDBOT = os.environ.get("FRIENDBOT_URL") or NET["friendbot"]
REPORT = "http://shop/report/paid-apis-on-stellar"


def link(kind: str, name: str) -> str:
    return f"[`{name[:8]}...`]({NET['explorer']}/{kind}/{name})"


async def main() -> None:
    async with httpx.AsyncClient(timeout=90) as net:
        async def person() -> Keypair:
            pair = Keypair.random()
            for attempt in range(6):
                if (await net.get(FRIENDBOT, params={"addr": pair.public_key})).is_success:
                    return pair
                await asyncio.sleep(3 * (attempt + 1))
            raise SystemExit("the test network would not give out test money")

        seller = await person()
        os.environ["PAY_TO"] = seller.public_key
        os.environ["ORIGIN"] = "http://shop"
        os.environ["SHOP_NAME"] = f"testnet run {int(time.time())}"  # so that it starts with no buyers
        from examples.shop import app, gate

        shop = httpx.AsyncClient(timeout=90, mounts={"http://shop": httpx.ASGITransport(app)})
        token = Chain(gate.token, gate.chain.passphrase, gate.chain.rpc)

        async def balance(address: str) -> int:
            return await token._ask("balance", [scval.to_address(address)])

        contract, terms = gate.chain.contract, gate.terms("/report/paid-apis-on-stellar", to_stroops("10"), to_stroops("1"), 600)
        sales: list[str] = []
        real_buy = Chain.buy

        async def noted(self, *args):
            sales.append(await real_buy(self, *args))
            return sales[-1]
        Chain.buy = noted
        await gate.wake_play_accounts()
        begin = await balance(seller.public_key)

        def buyer(pair: Keypair, limit: str = "10") -> Buyer:
            return Buyer(pair.secret, max_per_item=limit, budget=limit, contract=contract, rpc=gate.chain.rpc, http=shop)

        rows, everybody = [], []
        for number in range(1, 6):
            b = buyer(await person())
            answer = await b.get(REPORT)
            assert answer.status_code == 200, answer.text
            everybody.append(b)
            each = (await gate.chain.quote(terms))["each"]
            rows.append(f"| {number} | {from_stroops(b.spent)} | {from_stroops(each)} | {link('tx', sales[-1])} |")
            print(f"buyer {number} paid {from_stroops(b.spent)}, everybody is now at {from_stroops(each)}")

        # Two who both saw the same price, sent together.
        c, d = await person(), await person()
        price = (await gate.chain.quote(terms))["next"]
        await asyncio.gather(gate.chain.buy(c, terms, price, []), gate.chain.buy(d, terms, price, []))
        pair = " and ".join(link("tx", s) for s in sales[-2:])
        for person_ in [*everybody]:
            address = person_.keypair.public_key
            if (await gate.chain.seat(terms, address))["owed"]:
                await gate.chain.claim(c, terms, address)
        for one in (c, d):
            if (await gate.chain.seat(terms, one.public_key))["owed"]:
                await gate.chain.claim(d, terms, one.public_key)
        print("two bought at the same moment")

        refused = []
        for what, attempt in {
            "Buying it a second time": lambda: gate.chain.buy(c, terms, price, []),
            "Paying one stroop": lambda: _new(person, gate, terms),
            "Asking for money without having bought": lambda: gate.chain.claim(c, terms, seller.public_key),
        }.items():
            try:
                await attempt()
                raise SystemExit(f"{what} should have been refused")
            except Refused as exc:
                refused.append(f"- {what}: *{exc}*")
        try:
            await buyer(await person(), "1").get(REPORT)
            raise SystemExit("the limit did not hold")
        except OverBudget as exc:
            refused.append(f"- An agent with a limit of 1 XLM: *{exc}*. It refuses by itself, before paying")

        # A seller who takes the money and has nothing to give.
        start, c1, c2 = time.time(), await person(), await person()
        broken = [buyer(c1), buyer(c2)]
        before = [await balance(b.keypair.public_key) for b in broken]
        for b in broken:
            assert (await b.get("http://shop/never")).status_code == 500
        late = broken[0].bought[0]
        try:
            await gate.chain.refund(c1, late)
            raise SystemExit("a refund before the time was over")
        except Refused as exc:
            refused.append(f"- A refund while the seller still has time: *{exc}*")
        while True:  # the ledger's clock decides, not ours
            await asyncio.sleep(6)
            try:
                back = await gate.chain.refund(c1, late)
                break
            except Refused:
                if time.time() - start > 300:
                    raise
        after = [await balance(b.keypair.public_key) for b in broken]
        fees = [from_stroops(x - y) for x, y in zip(before, after)]
        assert all(x - y < to_stroops("3") for x, y in zip(before, after)), fees
        assert not await gate.chain.buyers(late)
        print("the seller who never delivers: everybody refunded, network fees", fees)

        # What the network itself charges for one purchase.
        payer = await person()
        had = await balance(payer.public_key)
        price_now = (await gate.chain.quote(terms))["next"]
        one = buyer(payer)
        await one.get(REPORT)
        fee = from_stroops(had - await balance(payer.public_key) - price_now)

        seats = list(reversed(await gate.chain.buyers(terms)))
        costs = {from_stroops(s["paid"] - s["back"] - s["owed"]) for s in seats}
        assert len(costs) == 1 and all(s["owed"] == 0 for s in seats), seats
        earned = await balance(seller.public_key) - begin
        assert earned == to_stroops("17"), earned
        final = "\n".join(
            f"| {s['number']} | {link('account', s['buyer'])} | {from_stroops(s['paid'])} | {from_stroops(s['back'])} "
            f"| **{from_stroops(s['paid'] - s['back'])}** |" for s in seats)

    text = f"""# What happened on Stellar's test network

Played on {datetime.now(timezone.utc):%d %B %Y at %H:%M} UTC by [`scripts/testnet.py`](../scripts/testnet.py), with new accounts and test money.

The contract: {link('contract', contract)} `{contract}`

One report. The first buyer pays 10 XLM, and the seller gets 1 XLM from every later sale.

| Buyer | Paid | Everybody has now paid | Transaction |
|---|---|---|---|
{chr(10).join(rows)}

Each of these is one transaction: it pays, takes a seat, and sends the earlier buyers their money.

Then two people bought at the same moment, both having seen {from_stroops(price)}: {pair}. Both went through, and the one who came second got the difference back.

## In the end

| Buyer | Account | Paid | Got back | Cost |
|---|---|---|---|---|
{final}

The seller earned {from_stroops(earned)} XLM: 10 from the first sale and 1 from each of the other {len(seats) - 1}.

The network charged the last buyer {fee} XLM for the transaction.

## A seller who never delivers

Two people paid for `/never`, 10 and 5.5 XLM. The contract kept the seller's money, because no answer came within 45 seconds. Then
one transaction gave both of them everything back: {link('tx', back)}. All they lost was the network's fee: {fees[0]} XLM for the one
who also started the refunds, and {fees[1]} XLM.

## What was refused

{chr(10).join(refused)}
"""
    (ROOT / "docs").mkdir(exist_ok=True)
    (ROOT / "docs/TESTNET.md").write_text(text)
    print("\n" + text)


async def _new(person, gate, terms):
    await gate.chain.buy(await person(), terms, 1, [])


asyncio.run(main())
