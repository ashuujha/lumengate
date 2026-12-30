import asyncio
import base64
import hashlib
import json

import httpx
import pytest
from fastapi import FastAPI, HTTPException, Response
from stellar_sdk import Keypair, scval

from lumengate import Lumengate, proof
from lumengate.buyer import BadOffer, Buyer, OverBudget
from lumengate.chain import Chain, Terms
from lumengate.errors import Refused
from lumengate.money import STROOPS, to_stroops

counter = iter(range(10**6))


class Shop:
    def __init__(self, net, person):
        self.net, self.person = net, person
        self.seller, self.keeper = person(), person()
        self.app = FastAPI()
        self.runs, self.broken = 0, False
        self.http = httpx.AsyncClient(timeout=60, mounts={
            "http://shop": httpx.ASGITransport(self.app, raise_app_exceptions=False)})
        self.gate = self.new_gate(self.app)
        self.chain = self.gate.chain

    def new_gate(self, app, name=None):
        self.name = name or f"shop {next(counter)}"
        gate = Lumengate(self.seller.public_key, name=self.name, keeper=self.keeper.secret, contract=self.net["contract"],
                         rpc=self.net["rpc"], http=self.http)
        gate.init_app(app)

        @app.get("/report")
        @gate.share("10", floor="1")
        async def report(q: str = "a"):
            """A report"""
            self.runs += 1
            if self.broken:
                raise HTTPException(500, "the printer is on fire")
            return {"q": q, "run": self.runs}

        @app.get("/fixed/{n}")
        @gate.share("2", floor="2")
        def fixed(n: int):
            return Response(f"number {n}", media_type="text/plain")

        @app.get("/plain")
        @gate.share("3", deliver_within=0)
        def plain():
            return {"plain": True}

        @app.get("/slow")
        @gate.share("10", deliver_within=1)
        async def slow():
            raise HTTPException(503, "never")
        return gate

    def buyer(self, **kw):
        return Buyer(self.person().secret, **{"max_per_item": "10", "budget": "50", **kw},
                     contract=self.net["contract"], rpc=self.net["rpc"], http=self.http)

    async def balance(self, address):
        return await self.chain_token("balance", [scval.to_address(address)])

    async def chain_token(self, function, args):
        token = Chain(self.gate.token, self.chain.passphrase, self.chain.rpc, self.http)
        return await token._ask(function, args)


@pytest.fixture
def shop(net, person):
    return Shop(net, person)


def go(coroutine):
    return asyncio.run(coroutine)


def test_the_whole_story(shop):
    async def story():
        start = await shop.balance(shop.seller.public_key)
        people = [shop.buyer() for _ in range(5)]
        for n, b in enumerate(people, 1):
            answer = await b.get("http://shop/report")
            assert answer.json() == {"q": "a", "run": 1}
            fair = to_stroops("1") + -(-to_stroops("9") // n)
            for p in people[:n]:
                assert await p.really_spent() == fair
        assert await shop.balance(shop.seller.public_key) - start == 14 * STROOPS
        # Everybody was paid back inside the purchases. Nobody had to come and collect.
        seats = await shop.chain.buyers(people[0].bought[0])
        assert [s["owed"] for s in seats] == [0] * 5
    go(story())


def test_nothing_is_bought_twice_even_by_a_buyer_with_no_memory(shop):
    async def story():
        b = shop.buyer()
        await b.get("http://shop/report")
        again = Buyer(b.keypair.secret, max_per_item="10", budget="10", contract=shop.net["contract"],
                      rpc=shop.net["rpc"], http=shop.http)
        assert (await again.get("http://shop/report")).status_code == 200
        assert again.spent == 0
    go(story())


def test_a_new_server_with_an_empty_disk_still_knows_who_paid(shop):
    async def story():
        b = shop.buyer()
        await b.get("http://shop/report")
        fresh = FastAPI()
        shop.new_gate(fresh, name=shop.name)
        client = httpx.AsyncClient(transport=httpx.ASGITransport(fresh))
        r = await client.get("http://shop/report", headers={"PAYMENT-SIGNATURE": proof.make(b.keypair, "shop")})
        assert r.status_code == 200
    go(story())


def test_two_people_buying_at_the_same_moment(shop):
    """Both prepare their payment when there are no buyers. Both succeed, at the right price."""
    async def story():
        a, b = shop.person(), shop.person()
        terms = shop.gate.terms("/report", to_stroops("10"), to_stroops("1"))
        ready = asyncio.Event()
        real, waiting = shop.chain.call, []

        async def together(method, params):
            if method == "sendTransaction":
                waiting.append(1)
                if len(waiting) == 2:
                    ready.set()
                await ready.wait()
            return await real(method, params)

        shop.chain.call = together
        await asyncio.gather(shop.chain.buy(a, terms, 10 * STROOPS, []), shop.chain.buy(b, terms, 10 * STROOPS, []))
        shop.chain.call = real
        seats = await shop.chain.buyers(terms)
        assert [s["paid"] - s["back"] - s["owed"] for s in seats] == [55_000_000] * 2
    go(story())


def test_a_crash_costs_the_buyer_nothing_more(shop):
    async def story():
        b = shop.buyer()
        shop.broken = True
        assert (await b.get("http://shop/report")).status_code == 500
        shop.broken = False
        assert (await b.get("http://shop/report")).status_code == 200
        assert b.spent == 10 * STROOPS
    go(story())


def test_each_url_is_its_own_thing(shop):
    async def story():
        b = shop.buyer()
        assert (await b.get("http://shop/report?q=x")).json()["q"] == "x"
        assert (await b.get("http://shop/report", {"q": "y"})).json()["q"] == "y"
        assert (await b.get("http://shop/fixed/7")).text == "number 7"
        assert b.spent == 22 * STROOPS
        names = [i["resource"] for i in (await shop.http.get("http://shop/lumengate/routes")).json()]
        assert names == ["/report", "/plain", "/slow", "/fixed/7", "/report?q=y", "/report?q=x"]
    go(story())


def test_signatures(shop):
    async def story():
        b = shop.buyer()
        await b.get("http://shop/report")

        async def ask(header):
            return (await shop.http.get("http://shop/report", headers={"PAYMENT-SIGNATURE": header})).status_code
        good = proof.make(b.keypair, "shop")
        assert await ask(good) == 200
        assert await ask(proof.make(b.keypair, "other.example")) == 401
        assert await ask(proof.make(b.keypair, "shop", -5)) == 401
        assert await ask(proof.make(b.keypair, "shop", 10**8)) == 401
        assert await ask(proof.make(Keypair.random(), "shop")) == 402
        body = json.loads(base64.b64decode(good))
        for change in ({"address": Keypair.random().public_key}, {"until": body["until"] + 1}, {"until": True},
                       {"address": 5}, {"signature": "x"}, {"signature": None}):
            assert await ask(base64.b64encode(json.dumps({**body, **change}).encode()).decode()) == 401
        for junk in ("", "x", "e30=", "W10=", "bnVsbA=="):
            assert await ask(junk) in (401, 402)
    go(story())


def test_the_buyer_keeps_to_its_limits(shop):
    async def story():
        with pytest.raises(OverBudget):
            await shop.buyer(max_per_item="9").get("http://shop/report")
        b = shop.buyer(budget="11")
        await b.get("http://shop/report")
        with pytest.raises(OverBudget):
            await b.get("http://shop/report?q=2")

        offer = (await shop.http.get("http://shop/report?q=3")).json()
        want = offer["accepts"][0]

        def lie(**top):
            return {"accepts": [{**want, **top}]}
        poor = shop.buyer(max_per_item="1")
        with pytest.raises(OverBudget):  # the seller says it costs one stroop
            await poor._pay(lie(amount="1"))
        with pytest.raises(BadOffer):
            await poor._pay(lie(network="stellar:pubnet"))
        with pytest.raises(BadOffer):
            await poor._pay(lie(payTo=shop.gate.token))
        with pytest.raises(BadOffer):
            await poor._pay({"accepts": []})
        assert poor.spent == 0
    go(story())


def test_anybody_can_send_a_buyer_their_money(shop):
    async def story():
        a, b, stranger = shop.person(), shop.person(), shop.person()
        terms = shop.gate.terms("/report", to_stroops("10"), 0)
        await shop.chain.buy(a, terms, 10 * STROOPS, [])
        await shop.chain.buy(b, terms, 5 * STROOPS, [])
        before = await shop.balance(a.public_key)
        assert (await shop.chain.seat(terms, a.public_key))["owed"] == 5 * STROOPS
        await shop.chain.claim(stranger, terms, a.public_key)
        assert await shop.balance(a.public_key) == before + 5 * STROOPS
        with pytest.raises(Refused, match="already"):
            await shop.chain.buy(a, terms, 10 * STROOPS, [])
    go(story())


def test_what_an_offer_says(shop):
    async def story():
        r = await shop.http.get("http://shop/report")
        offer = r.json()
        assert r.status_code == 402
        assert json.loads(base64.b64decode(r.headers["PAYMENT-REQUIRED"]))["accepts"] == offer["accepts"]
        assert offer["accepts"][0]["extra"]["sha256"] is None
        got = await shop.buyer().get("http://shop/report")
        extra = (await shop.http.get("http://shop/lumengate/routes")).json()[0]["offer"]["extra"]
        assert extra["sha256"] == hashlib.sha256(got.content).hexdigest()
        page = await shop.http.get("http://shop/report?q=</script><b>", headers={"Accept": "text/html"})
        assert page.status_code == 402 and "</script><b>" not in page.text and "__" not in page.text.split("<body")[0]
        assert (await shop.http.get("http://shop/lumengate/live", params={"resource": "/nope"})).status_code == 307
        assert (await shop.http.get("http://shop/lumengate/health")).json()["status"] == "ok"
        assert (await shop.http.get("http://shop/lumengate/web/..%2fgate.py")).status_code == 404
    go(story())


def test_when_stellar_is_down_nobody_is_told_to_pay_again(shop):
    async def story():
        b = shop.buyer()
        await b.get("http://shop/report")
        shop.gate._seated.clear()
        shop.chain.rpc = "http://127.0.0.1:1"
        r = await shop.http.get("http://shop/report", headers={"PAYMENT-SIGNATURE": proof.make(b.keypair, "shop")})
        assert r.status_code == 503 and r.headers["Retry-After"]
    go(story())


def test_settings_that_make_no_sense(shop):
    with pytest.raises(ValueError):
        shop.gate.share("1", floor="2")
    with pytest.raises(TypeError):
        shop.gate.share(0.1)
    with pytest.raises(ValueError):
        Lumengate("not an address", contract=shop.net["contract"])
    assert Terms.name("a", "b") != Terms.name("ab", "")


def test_the_seller_is_paid_only_when_the_answer_is_there(shop):
    async def story():
        start = await shop.balance(shop.seller.public_key)
        b = shop.buyer()
        shop.broken = True
        await b.get("http://shop/report")
        assert await shop.balance(shop.seller.public_key) == start
        assert (await b.look("http://shop/report"))["sha256"] is None
        shop.broken = False
        got = await b.get("http://shop/report")
        assert await shop.balance(shop.seller.public_key) == start + 10 * STROOPS
        # The fingerprint is on the ledger, not only in the server's words.
        assert (await shop.chain.quote(b.bought[0]))["print"] == hashlib.sha256(got.content).digest()
    go(story())


def test_no_answer_means_all_the_money_back(shop):
    async def story():
        a, b = shop.buyer(), shop.buyer()
        for one in (a, b):
            assert (await one.get("http://shop/slow")).status_code == 503
        terms = a.bought[0]
        with pytest.raises(Refused, match="nothing to refund"):
            await shop.chain.refund(shop.keeper, terms)
        await asyncio.sleep(2.2)
        with pytest.raises(Refused, match="only refunds"):
            await shop.buyer().get("http://shop/slow")
        await shop.chain.refund(shop.keeper, terms)
        assert await shop.chain.buyers(terms) == []
        for one in (a, b):
            assert 10_000 * STROOPS - await shop.balance(one.keypair.public_key) < STROOPS  # fees
    go(story())


def test_two_servers_deliver_once(shop):
    async def story():
        twin = FastAPI()
        other = shop.new_gate(twin, name=shop.name)
        b = shop.buyer()
        await b._pay((await shop.http.get("http://shop/report")).json())
        card = {"PAYMENT-SIGNATURE": proof.make(b.keypair, "shop")}
        client = httpx.AsyncClient(transport=httpx.ASGITransport(twin))
        # Both make their own copy, which differ. The ledger keeps one fingerprint.
        r = await asyncio.gather(shop.http.get("http://shop/report", headers=card),
                                 client.get("http://shop/report", headers=card))
        assert [x.status_code for x in r] == [200, 200]
        assert other.keeper == shop.gate.keeper
    go(story())


def test_waiting_for_a_better_price(shop):
    async def story():
        await shop.buyer().get("http://shop/report")
        patient = shop.buyer()
        waiting = asyncio.create_task(patient.get_when("http://shop/report", "4", patience=20, every=0.1))
        await asyncio.sleep(0.5)
        assert patient.spent == 0
        await shop.buyer().get("http://shop/report")
        assert (await waiting).status_code == 200
        assert patient.spent == 4 * STROOPS and patient.max_per_item == 10 * STROOPS
        with pytest.raises(OverBudget):
            await shop.buyer().get_when("http://shop/report", "1.5", patience=0.3, every=0.1)
    go(story())


def test_an_assistant_can_buy_within_its_limit(shop):
    from lumengate.mcp import build

    async def story():
        server = build(shop.buyer(budget="12"))

        async def use(tool, **args):
            result = await server.call_tool(tool, args)
            return json.loads(result.content[0].text)
        assert (await use("look", url="http://shop/report"))["price_now"] == "10"
        assert (await use("buy", url="http://shop/report"))["paid"] == "10"
        assert (await use("buy", url="http://shop/report"))["paid"] == "0"
        assert "budget" in (await use("buy", url="http://shop/report?q=2"))["error"]
        await shop.buyer().get("http://shop/report")
        assert (await use("spent")) == {"paid": "10", "cost_by_now": "5.5", "budget": "12"}
    go(story())
