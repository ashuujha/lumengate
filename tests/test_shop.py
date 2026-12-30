import asyncio
import base64
import hashlib
import json
import tempfile
import time

import httpx
import pytest
from fastapi import FastAPI, HTTPException, Request, Response
from stellar_sdk import Keypair, scval

from lumengate.files import Folder
from lumengate import Lumengate, proof
from lumengate.buyer import BadOffer, Buyer, OverBudget, TooFew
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
                         rpc=self.net["rpc"], http=self.http, origin="http://shop", links=True,
                         files=Folder(tempfile.mkdtemp()))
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

        @app.get("/quick")
        @gate.share("10", deliver_within=1)
        async def quick():
            return {"quick": True}

        @app.get("/news")
        @gate.share("1", every=60)
        async def news():
            self.runs += 1
            return {"run": self.runs}

        @app.get("/hour")
        @gate.share("1", every=60)
        async def hour(request: Request, edition: int = 0):
            return {"edition": edition}

        @app.get("/slow")
        @gate.share("10", deliver_within=1)
        async def slow():
            raise HTTPException(503, "never")

        @app.get("/hidden")
        @gate.share("1", floor="1", title="Hidden from the shelf", shop=False)
        def hidden():
            return {"hidden": True}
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
        assert names == ["/report", "/plain", "/quick", "/news?edition=" + str(int(time.time()) // 60),
                         "/hour?edition=" + str(int(time.time()) // 60), "/slow"]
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
            await shop.chain.buy(shop.person(), terms, 10 * STROOPS, [])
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
        assert (await use("spent")) == {"paid": "10", "cost_by_now": "5.5", "budget": "12", "locked_for_groups": "0"}
    go(story())


def test_five_people_buy_together_what_none_would_buy_alone(shop):
    async def story():
        start = await shop.balance(shop.seller.public_key)
        five = [shop.buyer() for _ in range(5)]
        answers = await asyncio.gather(*(b.join("http://shop/report", "3", patience=60, every=0.2) for b in five))
        assert {a.text for a in answers} == {'{"q":"a","run":1}'}
        assert [b.spent for b in five] == [3 * STROOPS] * 5
        for b in five:
            assert await b.really_spent() == to_stroops("2.8")
            assert await b.money_back() == to_stroops("0.2")
        assert await shop.balance(shop.seller.public_key) - start == 14 * STROOPS
        assert await shop.balance(shop.net["contract"]) >= 0
    go(story())


def test_a_group_that_does_not_come_together_costs_nothing(shop):
    async def story():
        two = [shop.buyer(), shop.buyer()]
        r = await asyncio.gather(*(b.join("http://shop/report", "3", patience=1, every=0.2) for b in two), return_exceptions=True)
        assert [type(x) for x in r] == [TooFew] * 2 and [b.spent for b in two] == [0, 0]
        assert 10_000 * STROOPS - await shop.balance(two[0].keypair.public_key) < STROOPS  # fees
        with pytest.raises(BadOffer, match="never"):
            await two[0].join("http://shop/report", "1", patience=1)
        with pytest.raises(OverBudget):
            await shop.buyer(max_per_item="2").join("http://shop/report", "3", patience=1)
        assert (await shop.buyer().join("http://shop/report", "10", patience=1)).status_code == 200
    go(story())


def test_editions(shop, monkeypatch):
    async def story():
        clock = [int(time.time()) // 60 * 60 + 55]
        import lumengate.gate
        from types import SimpleNamespace
        monkeypatch.setattr(lumengate.gate, "time", SimpleNamespace(time=lambda: clock[0], monotonic=time.monotonic))
        old = clock[0] // 60
        a, b = shop.buyer(), shop.buyer()
        first = await a.get("http://shop/news")
        assert str(first.url).endswith(f"/news?edition={old}")
        late = (await shop.http.get(f"http://shop/news?edition={old}&x=1")).json()
        assert late["accepts"][0]["extra"]["buyers"] == 1
        clock[0] += 20
        second = await b.get("http://shop/news")
        assert second.json() != first.json() and b.spent == STROOPS  # a new edition, a new first buyer
        assert (await a.get(str(first.url))).json() == first.json() and a.spent == STROOPS
        for wrong in (old + 2, old - 1, "x", "-1", "01", "\u0661"):
            assert (await shop.http.get("http://shop/news", params={"edition": wrong})).status_code == 404
    go(story())


def test_anybody_can_sell_a_text(shop):
    async def story():
        author = shop.person()
        before = await shop.balance(author.public_key)
        form = {"title": "My notes", "text": "The answer is 42 \u2713", "price": "4", "floor": "1", "pay_to": author.public_key}

        async def make(**change):
            return await shop.http.post("http://shop/lumengate/sell", json={**form, **change})
        made = (await make()).json()
        page = await shop.http.get(made["url"], headers={"Accept": "text/html"})
        assert page.status_code == 402 and "My notes" in page.text and "The answer" not in page.text
        a, b = shop.buyer(), shop.buyer()
        assert (await a.get(made["url"])).text == form["text"]
        assert (await b.get(made["url"])).text == form["text"]
        assert await shop.balance(author.public_key) == before + 5 * STROOPS
        assert await a.really_spent() == to_stroops("2.5")
        assert (await shop.http.get("http://shop/lumengate/live", params={"resource": made["resource"]})).status_code == 200
        assert made["resource"] not in (await shop.http.get("http://shop/lumengate/routes")).text
        for change in ({"title": ""}, {"title": "x" * 81}, {"text": " "}, {"text": "x" * 4001}, {"price": "0"}, {"price": "-1"},
                       {"price": "abc"}, {"floor": "5"}, {"pay_to": "G"}, {"pay_to": Keypair.random().public_key},
                       {"title": 5}, {"text": None}, {"price": "1e400"}, {"price": "nan"}, {"text": "x" * 50_000}):
            assert (await make(**change)).status_code == 400, change
        for body in (b"", b"[]", b"{", b"5", b"\xff"):
            assert (await shop.http.post("http://shop/lumengate/sell", content=body)).status_code == 400
        end = made["resource"]
        for wrong in ("/s/", "/s/x", end[:-1], end + "A", end[:-1] + ("A" if end[-1] != "A" else "B"), "/s/%F0%9F%98%80"):
            assert (await shop.http.get("http://shop" + wrong)).status_code == 404, wrong
    go(story())


def test_a_busy_network_server_is_asked_again(shop, monkeypatch):
    """Stellar's public server answered this in the middle of a group purchase."""
    async def story():
        import lumengate.chain
        real_sleep, turns = asyncio.sleep, []

        async def quick(seconds):
            await real_sleep(min(seconds, 0.01))
        monkeypatch.setattr(lumengate.chain.asyncio, "sleep", quick)
        kinds = [httpx.Response(200, json={"error": {"code": -32004, "message": "preflight queue full; retry later"}}),
                 httpx.Response(429), httpx.Response(503), httpx.Response(200, json={"result": {"sequence": 7}})]

        def answer(request):
            turns.append(1)
            return kinds[min(len(turns), len(kinds)) - 1]
        chain = Chain("C", "x", "http://rpc", httpx.AsyncClient(transport=httpx.MockTransport(answer)))
        assert await chain.call("getLatestLedger", {}) == {"sequence": 7} and len(turns) == 4
        kinds[:] = [httpx.Response(429)]
        with pytest.raises(Exception, match="too busy"):
            await chain.call("getLatestLedger", {})
        kinds[:] = [httpx.Response(200, json={"error": {"code": -32602, "message": "bad"}})]
        turns.clear()
        with pytest.raises(Exception, match="problem"):
            await chain.call("getLatestLedger", {})
        assert len(turns) == 1
    go(story())
