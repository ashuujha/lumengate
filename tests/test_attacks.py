"""Things that a dishonest visitor, buyer or seller would try. Each one worked once."""
import asyncio
import json
import time

import httpx
import pytest
from fastapi import FastAPI

from lumengate import Lumengate, proof
from lumengate.buyer import BadOffer, Buyer
from lumengate.money import STROOPS, to_stroops
from test_shop import Shop, go, shop  # noqa: F401


def test_a_link_with_extra_words_is_the_same_item(shop):
    """?utm_source=x used to be a new item, where the visitor paid the full price again."""
    async def story():
        await shop.buyer().get("http://shop/report?q=a&utm_source=friend")
        offer = (await shop.http.get("http://shop/report?q=a&fbclid=123")).json()["accepts"][0]
        assert offer["extra"]["buyers"] == 1 and offer["extra"]["resource"] == "/report?q=a"
    go(story())


def test_a_signature_for_another_site_with_a_false_host_header(shop):
    """evil.example gets a visitor to sign in there, then shows that signature here."""
    async def story():
        app = FastAPI()
        gate = Lumengate(shop.seller.public_key, name=shop.name, keeper=shop.keeper.secret,
                         contract=shop.net["contract"], rpc=shop.net["rpc"], http=shop.http)
        gate.init_app(app)

        @app.get("/report")
        @gate.share("10", floor="1")
        async def report(q: str = "a"):
            return {"secret": True}
        b = shop.buyer()
        await b.get("http://shop/report")
        stolen = proof.make(b.keypair, "evil.example")
        client = httpx.AsyncClient(transport=httpx.ASGITransport(app, raise_app_exceptions=False), base_url="http://localhost")
        r = await client.get("/report", headers={"Host": "evil.example", "PAYMENT-SIGNATURE": stolen})
        assert r.status_code != 200 and "secret" not in r.text
    go(story())


def test_nobody_can_see_what_others_looked_up(shop):
    async def story():
        await shop.buyer().get("http://shop/report?q=my+illness")
        for page in ("/lumengate/routes", "/lumengate"):
            assert "illness" not in (await shop.http.get("http://shop" + page)).text
    go(story())


def test_a_buyer_who_never_opens_it_cannot_close_the_shop(shop):
    """They paid the contract directly, stayed silent until the time was over, and nobody else could buy."""
    async def story():
        terms = shop.gate.terms("/quick", to_stroops("10"), 0, 1)
        await shop.chain.buy(shop.person(), terms, 10 * STROOPS, [])
        await asyncio.sleep(2.2)
        shop.gate._quotes.clear()
        assert (await shop.buyer().get("http://shop/quick")).status_code == 200
    go(story())


def test_a_seller_who_changes_the_answer_is_caught(shop):
    async def story():
        await shop.buyer().get("http://shop/report")
        shop.gate.shelf._db.execute("UPDATE answers SET body=?", (b'"rubbish"',))
        from lumengate.buyer import WrongCopy
        with pytest.raises(WrongCopy):
            await shop.buyer().get("http://shop/report")
    go(story())


def test_an_agent_does_not_pay_a_seller_who_promises_nothing(shop):
    async def story():
        with pytest.raises(BadOffer, match="refund"):
            await shop.buyer().get("http://shop/plain")
        assert (await shop.buyer(trust_seller=True).get("http://shop/plain")).status_code == 200
    go(story())


@pytest.mark.parametrize("url", ["http://169.254.169.254/latest/meta-data", "http://localhost:8893/", "http://10.0.0.1/",
                                 "http://[::1]:8893/", "file:///etc/passwd", "http://2130706433:8893/"])
def test_an_assistant_cannot_be_sent_into_the_home_network(shop, url):
    from lumengate.mcp import build

    async def story():
        b = Buyer(shop.person().secret, max_per_item="1", budget="1", contract=shop.net["contract"], rpc=shop.net["rpc"], local=False)
        for tool in ("buy", "look"):
            result = await build(b).call_tool(tool, {"url": url})
            assert "public address" in json.loads(result.content[0].text)["error"]
    go(story())


def test_pages_cannot_be_put_inside_another_site(shop):
    async def story():
        for path in ("/report", "/lumengate", "/lumengate/live?resource=/report"):
            r = await shop.http.get("http://shop" + path, headers={"Accept": "text/html"})
            policy = r.headers["content-security-policy"]
            assert "frame-ancestors 'self'" in policy and "script-src 'self'" in policy
    go(story())


def test_agents_get_their_money_back_by_themselves(shop):
    async def story():
        a, b = shop.buyer(), shop.buyer()
        await a.get("http://shop/slow")
        await b.get("http://shop/report")
        await shop.chain.buy(shop.person(), b.bought[0], 6 * STROOPS, [])
        await asyncio.sleep(2.2)
        assert await a.money_back() == 10 * STROOPS and await b.money_back() == to_stroops("4.5")
        assert await a.money_back() == 0 and a.bought == []
        assert time.time() > 0
    go(story())


def test_the_answers_hash_is_not_shown_before_it_is_delivered(shop):
    """A non-buyer must not learn the SHA-256 or the exact length of a paid answer: a short
    answer could be guessed from its hash. They appear only once the hash is on the ledger."""
    async def story():
        # A held item with its answer cached but not yet confirmed on the ledger.
        shop.gate.shelf.put("/report?q=z", "text/plain", b"a short secret")
        offer = (await shop.http.get("http://shop/report?q=z")).json()["accepts"][0]["extra"]
        assert offer["sha256"] is None and offer["bytes"] is None
        # After a real buy and delivery, the hash (now public on the ledger) is shown and matches.
        answer = await shop.buyer().get("http://shop/report?q=z")
        import hashlib as _h
        offer2 = (await shop.http.get("http://shop/report?q=z")).json()["accepts"][0]["extra"]
        assert offer2["sha256"] == _h.sha256(answer.content).hexdigest()
    go(story())


def test_a_route_with_shop_false_is_hidden_from_the_shelf_but_still_sells(shop):
    """shop=False keeps a demo or helper route out of the shop list, yet it still works."""
    async def story():
        routes = (await shop.http.get("http://shop/lumengate/routes")).json()
        paths = [r["resource"] for r in routes]
        assert "/report" in paths and "/hidden" not in paths
        home = (await shop.http.get("http://shop/lumengate", headers={"Accept": "text/html"})).text
        assert "Hidden from the shelf" not in home
        # It is still reachable and sellable.
        assert (await shop.http.get("http://shop/hidden")).status_code == 402
        assert (await shop.buyer().get("http://shop/hidden")).json() == {"hidden": True}
    go(story())


def test_a_shop_with_its_own_keeper_can_confirm_without_delivering(shop):
    """The contract trusts the keeper's confirmation, not the answer itself. A seller who runs
    their own keeper can confirm with any hash, be paid, and leave buyers with no refund. This
    is the documented trust model; the test pins it so the README limit stays true."""
    from lumengate.errors import Refused
    from lumengate.money import STROOPS

    async def story():
        terms = shop.gate.terms("/held-thing", 10 * STROOPS, 1 * STROOPS, 600)
        before = await shop.balance(shop.seller.public_key)
        await shop.chain.buy(shop.person(), terms, 10 * STROOPS, [])
        # Held: the seller is not paid yet, and a refund is still possible.
        assert await shop.balance(shop.seller.public_key) == before
        # The keeper confirms a hash that matches nothing the buyer received.
        import hashlib
        await shop.chain.deliver(shop.keeper, terms, hashlib.sha256(b"not delivered").digest())
        assert await shop.balance(shop.seller.public_key) - before == 10 * STROOPS
        # After the confirmation, no refund is possible for this item.
        with pytest.raises(Refused):
            await shop.chain.refund(shop.person(), terms)
    go(story())
