"""Many buyers at once, on Stellar's test network or a local one. Writes docs/STRESS.md.

    python scripts/stress.py [crowd]
"""
import asyncio
import os
import random
import statistics
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import httpx
from stellar_sdk import Keypair, scval

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from lumengate.buyer import Buyer  # noqa: E402
from lumengate.chain import NETWORKS, Chain  # noqa: E402
from lumengate.errors import LedgerFailure, Refused  # noqa: E402
from lumengate.money import from_stroops, to_stroops  # noqa: E402

FRIENDBOT = os.environ.get("FRIENDBOT_URL") or NETWORKS["testnet"]["friendbot"]
SHARED, LATE = "http://shop/report/paid-apis-on-stellar", "http://shop/never"


async def main(crowd: int) -> None:
    async with httpx.AsyncClient(timeout=90) as net:
        gentle = asyncio.Semaphore(4)

        async def person() -> Keypair:
            pair = Keypair.random()
            async with gentle:
                for attempt in range(8):
                    try:
                        if (await net.get(FRIENDBOT, params={"addr": pair.public_key})).is_success:
                            return pair
                    except httpx.HTTPError:
                        pass
                    await asyncio.sleep(2 * (attempt + 1))
            raise SystemExit("the test network would not give out test money")

        seller = await person()
        os.environ["PAY_TO"] = seller.public_key
        os.environ["ORIGIN"] = "http://shop"
        os.environ["SHOP_NAME"] = f"stress {time.time_ns()}"
        from examples.shop import app, gate
        await gate.wake_play_accounts()
        shop = httpx.AsyncClient(timeout=90, mounts={"http://shop": httpx.ASGITransport(app)})
        token = Chain(gate.token, gate.chain.passphrase, gate.chain.rpc)
        chain = gate.chain

        async def balance(address: str) -> int:
            return await token._ask("balance", [scval.to_address(address)])

        failures: Counter = Counter()
        real_send = Chain._send

        async def counted(self, who, function, args):
            began = time.perf_counter()
            try:
                name = await real_send(self, who, function, args)
                times.setdefault(function, []).append(time.perf_counter() - began)
                return name
            except LedgerFailure:
                failures[function] += 1
                raise
        times: dict[str, list[float]] = {}
        Chain._send = counted

        people = await asyncio.gather(*(person() for _ in range(crowd)))
        start = {p.public_key: await balance(p.public_key) for p in people[:3]}
        sellers = await balance(seller.public_key)
        print(f"{crowd} buyers are ready")

        # 1. Everybody presses the button at the same moment.
        buyers = [Buyer(p.secret, max_per_item="10", budget="20", contract=chain.contract, rpc=chain.rpc, http=shop)
                  for p in people]
        began = time.perf_counter()
        answers = await asyncio.gather(*(b.get(SHARED) for b in buyers), return_exceptions=True)
        rush = time.perf_counter() - began
        good = sum(not isinstance(a, BaseException) and a.status_code == 200 for a in answers)
        other = Counter(repr(a)[:150] for a in answers if isinstance(a, BaseException) or a.status_code != 200)
        print(f"rush: {good} of {crowd} in {rush:.0f}s", dict(other), "retries", dict(failures))

        terms = gate.terms("/report/paid-apis-on-stellar", to_stroops("10"), to_stroops("1"), 600)
        seats = await chain.buyers(terms, most=1000)
        each = (await chain.quote(terms))["each"]
        waiting = [s for s in seats if s["owed"]]

        # 2. Everybody who is still owed something collects it at the same moment.
        by_name = {p.public_key: p for p in people}
        claims = await asyncio.gather(*(chain.claim(by_name[s["buyer"]], terms, s["buyer"]) for s in waiting),
                                      return_exceptions=True)
        broken = [repr(c)[:150] for c in claims if isinstance(c, BaseException)]
        seats = await chain.buyers(terms, most=1000)
        level = {s["paid"] - s["back"] for s in seats}
        earned = await balance(seller.public_key) - sellers
        print(f"claims: {len(waiting)} at once, {len(broken)} failed; everybody paid {[from_stroops(x) for x in level]}")

        # 3. Twenty people buy together. All of them join at the same moment.
        together = [Buyer((await person()).secret, max_per_item="10", budget="10", contract=chain.contract, rpc=chain.rpc, http=shop)
                    for _ in range(20)]
        began = time.perf_counter()
        joined = await asyncio.gather(*(b.join(SHARED + "?room=group", "1.5", patience=240, every=3) for b in together),
                                      return_exceptions=True)
        group_time = time.perf_counter() - began
        bad = Counter(repr(j)[:150] for j in joined if isinstance(j, BaseException) or j.status_code != 200)
        group_terms = gate.terms("/report/paid-apis-on-stellar?room=group", to_stroops("10"), to_stroops("1"), 600)
        group_cost = {s["paid"] - s["back"] - s["owed"] for s in await chain.buyers(group_terms)}
        print(f"group: {len(joined) - sum(bad.values())} of 20 in {group_time:.0f}s", dict(bad), group_cost, "retries", dict(failures))

        # Two people pay in dollars: Circle's test USDC, which they buy with test XLM on testnet's own exchange.
        # The local network for tests has no ordinary assets, so this part runs on the real one only.
        dollars = "not run on the local network"
        if "127.0.0.1" not in chain.rpc and "localhost" not in chain.rpc:
            from lumengate import USDC_TESTNET
            usdc = Chain(USDC_TESTNET.contract(chain.passphrase), chain.passphrase, chain.rpc)
            await chain.trust(seller, USDC_TESTNET)
            payers = [await person() for _ in range(2)]
            for p in payers:
                await chain.test_dollars(p, USDC_TESTNET, to_stroops("10"))
            in_dollars = [Buyer(p.secret, max_per_item="2", budget="2", asset=USDC_TESTNET, contract=chain.contract, rpc=chain.rpc,
                                http=shop) for p in payers]
            for b in in_dollars:
                assert (await b.get("http://shop/report/in-dollars")).status_code == 200
            await in_dollars[0].money_back()
            held = [await usdc._ask("balance", [scval.to_address(p.public_key)]) for p in payers]
            earned = await usdc._ask("balance", [scval.to_address(seller.public_key)])
            print("dollars: buyers hold", [from_stroops(h) for h in held], "seller holds", from_stroops(earned))
            assert held == [to_stroops("8.9")] * 2 and earned == to_stroops("2.2"), (held, earned)
            dollars = "each paid 1.10 USDC, the seller got 2.20"

        # 4. A crowd at a seller who never delivers, refunded in batches.
        some = buyers[:min(20, crowd)]
        await asyncio.gather(*(b.get(LATE) for b in some), return_exceptions=True)
        late = gate.terms("/never", to_stroops("10"), to_stroops("1"), 45)
        trapped = len(await chain.buyers(late))
        batches = 0
        deadline = time.time() + 400
        while (left := (await chain.quote(late))["buyers"]) and time.time() < deadline:
            try:
                await chain.refund(people[0], late, 8)
                batches += 1
            except Refused:
                await asyncio.sleep(5)
        print(f"refunds: {trapped} buyers in {batches} transactions, {left} left")

        # 5. The server under load: owners reading, strangers asking, and nonsense.
        from lumengate import proof
        cards = [proof.make(p, "shop") for p in people]
        rng = random.Random(5)
        junk = ["", "x", "e30=", "W10=", "A" * 20_000, "\u00e9", cards[0][:-9], cards[0].swapcase()]

        async def knock(i: int) -> tuple[str, int]:
            kind = i % 5
            if kind < 2:
                return "owner", (await shop.get(SHARED, headers={"PAYMENT-SIGNATURE": rng.choice(cards)})).status_code
            if kind == 2:
                return "stranger", (await shop.get(SHARED)).status_code
            if kind == 3:
                raw = rng.choice(junk).encode("latin-1", "ignore")
                return "nonsense", (await shop.get(SHARED, headers={"PAYMENT-SIGNATURE": raw})).status_code
            path = rng.choice(["/lumengate", "/lumengate/live?resource=/never", "/lumengate/live?resource=%00%ff",
                               "/lumengate/cheat?resource=/checksum", "/lumengate/routes", "/lumengate/web/style.css",
                               "/lumengate/web/%2e%2e%2fgate.py", "/checksum?text=" + "z" * 3000])
            return "pages", (await shop.get("http://shop" + path)).status_code
        began = time.perf_counter()
        knocks = Counter(await asyncio.gather(*(knock(i) for i in range(2_000))))
        load = time.perf_counter() - began
        print(f"server: 2000 requests in {load:.1f}s", dict(knocks))
        crashes = sum(n for (_, status), n in knocks.items() if status >= 500)

        fair = to_stroops("1") + -(-to_stroops("9") // crowd)
        cost = {k: start[k] - await balance(k) for k in start}
        assert good == crowd, other
        assert not broken, broken
        assert level == {fair} and each == fair and len(seats) == crowd
        assert earned == to_stroops("10") + (crowd - 1) * to_stroops("1"), earned
        assert trapped == len(some) and left == 0
        assert not bad and group_cost == {to_stroops("1.45")}, (bad, group_cost)
        assert crashes == 0, knocks
        assert {s for (k, s) in knocks if k == "owner"} == {200}
        assert not {s for (k, s) in knocks if k in ("stranger", "nonsense")} - {401, 402}

        def pace(name: str) -> str:
            t = sorted(times.get(name, [0]))
            return f"{statistics.median(t):.1f} s, slowest {t[-1]:.1f} s"
        text = f"""# Stress test on Stellar's test network

Run on {datetime.now(timezone.utc):%d %B %Y at %H:%M} UTC by [`scripts/stress.py`](../scripts/stress.py) against the contract `{chain.contract}`.

| What | Result |
|---|---|
| {crowd} people buy the same thing at the same moment | {good} of {crowd} got it, in {rush:.0f} s for all together |
| Transactions that had to be sent again because the item changed in that second | {sum(failures.values())} |
| What each of them paid in the end | {from_stroops(fair)} XLM, exactly the same for everybody |
| What the seller earned | {from_stroops(earned)} XLM, exactly 10 + {crowd - 1} x 1 |
| Buyers still owed money afterwards, all collecting at once | {len(waiting)}, no failures |
| Two people buy an item priced at 2 USDC (Circle's test USDC, bought with test XLM on testnet's exchange) | {dollars} |
| 20 people who would each pay 1.50 at most join a group at the same moment | all bought together, for 1.45 each, in {group_time:.0f} s |
| {trapped} buyers of something that never came | all refunded, in {batches} transactions |
| 2,000 requests to the server at once: owners, strangers, nonsense, pages | {load:.1f} s, no crash, nobody got in without paying |
| Time for one purchase on the network | {pace('buy')} |

"""
        (ROOT / "docs").mkdir(exist_ok=True)
        (ROOT / "docs/STRESS.md").write_text(text)
        print("\n" + text, cost)


asyncio.run(main(int(sys.argv[1]) if len(sys.argv) > 1 else 40))
