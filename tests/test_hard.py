"""The second round of attacks on ourselves: an agent's money, strange requests, lost memory."""
import asyncio
import base64
import hashlib
import json
import random
import time
import zlib

import httpx
import pytest
from fastapi import FastAPI
from stellar_sdk import Keypair

from lumengate import proof
from lumengate.buyer import BadOffer, Buyer, TooFew
from lumengate.errors import ChainDown, Refused
from lumengate.money import STROOPS, to_stroops
from test_shop import Shop, go, shop  # noqa: F401


def test_three_thousand_strange_requests(shop):
    """Nothing a stranger sends may crash the shop, and nothing may come out unpaid."""
    async def story():
        owner = shop.buyer()
        await owner.get("http://shop/report")
        card = proof.make(owner.keypair, "shop")
        body = json.loads(base64.b64decode(card))
        pack = lambda d: base64.b64encode(json.dumps(d).encode()).decode()  # noqa: E731
        rng = random.Random(7)
        cards = [None, None, card, proof.make(owner.keypair, "other.example"), card[:-7], card[5:], "A" * 50_000, "{}", "e30=", "bnVsbA==",
                 pack({**body, "signature": "AAAA"}), pack({**body, "signature": base64.b64encode(b"x" * 64).decode()}),
                 pack({**body, "until": 10 ** 400}), pack({**body, "until": -1}), pack({**body, "until": 1.5}),
                 pack({**body, "address": "M" + body["address"][1:]}), pack({**body, "address": ""}), pack([body]), pack({"address": []}),
                 pack({**body, "address": Keypair.random().public_key}), proof.make(Keypair.random(), "shop")]
        paths = ["/report", "/report/", "//report", "/REPORT", "/fixed/7", "/fixed/07", "/fixed/x", "/fixed/" + "9" * 300, "/fixed/-1",
                 "/plain", "/quick", "/news", "/hour", "/s/abc", "/s/" + "A" * 4000, "/s/%F0%9F%98%80", "/lumengate", "/lumengate/",
                 "/lumengate/live", "/lumengate/cheat", "/lumengate/routes", "/lumengate/sell", "/lumengate/health",
                 "/lumengate/web/style.css", "/lumengate/web/%2e%2e%2fgate.py", "/lumengate/web/", "/nothing", "/report%00", "/rep%6Frt"]
        keys = ["q", "edition", "resource", "utm_source", "n", "", "q[]", "Q", "text"]
        values = ["a", "", "0", "-1", "1e9", "\u0663", "\x00", "%", "%zz", "\ud83d\ude00", "x" * 2000, "/report", "/news?edition=1",
                  "/news?edition=\u0663", "/s/x", "/hour?edition=5&edition=6", "//evil.example", "?", "#", "a&b=c", "../../etc/passwd",
                  str(int(time.time()) // 60), str(int(time.time()) // 60 - 1), "99999999999999999999"]
        seen: dict[int, int] = {}
        for i in range(3000):
            path = rng.choice(paths)
            query = [(rng.choice(keys), rng.choice(values)) for _ in range(rng.choice([0, 0, 1, 1, 2, 4]))]
            raw = rng.choice(["", "", "", "&%", "&q=%ff%fe", "&=&&", "&edition=1&edition=2", "&q=1&q=2"]).lstrip("&" if not query else "")
            headers = {"Accept": rng.choice(["text/html", "application/json", "*/*", ""])}
            sent = rng.choice(cards)
            if sent is not None:
                headers["PAYMENT-SIGNATURE"] = sent
            try:
                url = httpx.URL("http://shop" + path, params=query)
                if raw:
                    url = httpx.URL(str(url) + ("&" if query else "?") + raw.lstrip("&"))
                if rng.random() < 0.06:
                    r = await shop.http.post("http://shop/lumengate/sell", content=rng.choice(
                        [b"", b"{}", b"[1]", b'{"title":1}', json.dumps({"title": "t", "text": "x", "price": rng.choice(values),
                                                                         "floor": rng.choice(values), "pay_to": rng.choice(values)}).encode()]))
                else:
                    r = await shop.http.get(url, headers=headers)
            except (httpx.InvalidURL, UnicodeError):
                continue
            seen[r.status_code] = seen.get(r.status_code, 0) + 1
            assert r.status_code < 500, (r.status_code, str(url)[:300], (sent or "")[:60], r.text[:300])
            if sent != card:
                for secret in ('"run"', "number ", '"plain":true', '"quick":true'):
                    assert secret not in r.text, (str(url), sent)
        assert seen[200] > 300 and seen[402] > 100 and seen[401] > 100, seen
    go(story())


def test_a_payment_that_was_refused_does_not_use_up_the_budget(shop):
    async def story():
        b = shop.buyer(budget="10")
        real, b.chain.buy = b.chain.buy, None

        async def no(*a):
            raise Refused("The network did not take the transaction. Nothing was paid.")
        b.chain.buy = no
        with pytest.raises(Refused):
            await b.get("http://shop/report")
        assert b.spent == 0
        b.chain.buy = real
        assert (await b.get("http://shop/report")).status_code == 200  # the budget of 10 is still whole

        async def lost(*a):
            raise ChainDown("No word yet about the transaction. It may still go through.")
        c = shop.buyer(budget="10")
        c.chain.buy = lost
        with pytest.raises(ChainDown):
            await c.get("http://shop/report")
        assert c.spent == to_stroops("5.5")  # this one may have been paid, so it counts
    go(story())


def test_money_locked_for_a_group_is_never_forgotten(shop):
    """The program is stopped in the middle of waiting. The money is still found afterwards."""
    async def story():
        b = shop.buyer()
        waiting = asyncio.create_task(b.join("http://shop/report", "3", patience=600, every=0.2))
        while not b.waiting:
            await asyncio.sleep(0.1)
        await asyncio.sleep(0.5)
        waiting.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiting
        assert b.spent == 3 * STROOPS
        assert await b.money_back() == 3 * STROOPS and b.spent == 0 and not b.waiting
        assert 10_000 * STROOPS - await shop.balance(b.keypair.public_key) < STROOPS

        # Or the whole program starts again and knows nothing. Asking again finds the old place.
        from lumengate.buyer import StillWaiting
        with pytest.raises(StillWaiting) as said:
            await b.join("http://shop/report", "3", patience=0.5, every=0.2, stay=True)
        assert (said.value.here, said.value.needed) == (1, 5)
        again = Buyer(b.keypair.secret, max_per_item="10", budget="10", contract=shop.net["contract"], rpc=shop.net["rpc"], http=shop.http)
        with pytest.raises(StillWaiting):
            await again.join("http://shop/report", "3", patience=0.5, every=0.2, stay=True)
        assert again.spent == 3 * STROOPS
        others = [shop.buyer() for _ in range(4)]
        await asyncio.gather(*(o.join("http://shop/report", "3", patience=60, every=0.2) for o in others))
        assert (await again.join("http://shop/report", "3", patience=5, stay=True)).status_code == 200
        assert not again.waiting and await again.really_spent() == to_stroops("2.8")
    go(story())


def test_a_limit_that_no_group_could_ever_reach_is_refused(shop):
    async def story():
        b = shop.buyer()
        with pytest.raises(BadOffer, match="20"):
            await b.join("http://shop/report", "1.4", patience=1)  # that takes 23 people
        assert b.spent == 0 and await shop.chain.waiting(shop.gate.terms("/report", to_stroops("10"), to_stroops("1"))) == []
        with pytest.raises(TooFew):
            await b.join("http://shop/report", "1.45", patience=0.3, every=0.1)  # exactly 20: possible
    go(story())


def test_two_copies_of_the_shop_deliver_different_things_at_the_same_moment(shop):
    async def story():
        twin = FastAPI()
        shop.new_gate(twin, name=shop.name)
        client = httpx.AsyncClient(transport=httpx.ASGITransport(twin, raise_app_exceptions=False), base_url="http://shop")
        b = shop.buyer(budget="100")
        for q in "123456":
            await b._pay((await shop.http.get(f"http://shop/report?q={q}")).json())
        card = {"PAYMENT-SIGNATURE": proof.make(b.keypair, "shop")}
        r = await asyncio.gather(*((shop.http if i % 2 else client).get(f"http://shop/report?q={q}", headers=card)
                                   for i, q in enumerate("123456")))
        assert [x.status_code for x in r] == [200] * 6, [x.text[:200] for x in r]
    go(story())


def test_the_shop_page_opens_while_stellar_is_away(shop):
    async def story():
        assert (await shop.http.get("http://shop/lumengate")).status_code == 200
        shop.chain.rpc = "http://127.0.0.1:1"
        await asyncio.sleep(2.1)
        page = await shop.http.get("http://shop/lumengate")
        assert page.status_code == 200 and "A report" in page.text
        fresh = FastAPI()
        gate = shop.new_gate(fresh, name=shop.name)
        gate.chain.rpc = "http://127.0.0.1:1"
        page = await httpx.AsyncClient(transport=httpx.ASGITransport(fresh), base_url="http://shop").get("/lumengate")
        assert page.status_code == 200 and '"down": true' in page.text
    go(story())


def test_one_thing_has_one_name(shop):
    async def story():
        await shop.buyer().get("http://shop/report?q=a")
        for same in ("?q=x&q=a", "?q=a&utm=1", "?utm=1&q=a&fbclid=2"):
            offer = (await shop.http.get("http://shop/report" + same)).json()["accepts"][0]
            assert (offer["extra"]["buyers"], offer["extra"]["resource"]) == (1, "/report?q=a"), same
        now = int(time.time()) // 60
        r = await shop.buyer().get(f"http://shop/hour?edition={now}&edition={now}")
        assert r.json() == {"edition": now}
        offer = (await shop.http.get(f"http://shop/hour?edition={now}")).json()["accepts"][0]["extra"]
        assert (offer["buyers"], offer["resource"]) == (1, f"/hour?edition={now}")
    go(story())


def test_the_longest_text_still_fits_everywhere(shop):
    async def story():
        author = shop.person().public_key
        rng = random.Random(3)
        noise = "".join(rng.choice("abcdefghijklmnopqrstuvwxyz0123456789 ") for _ in range(4000))
        form = {"title": "T" * 80, "price": "4", "floor": "1", "pay_to": author}
        assert (await shop.http.post("http://shop/lumengate/sell", json={**form, "text": noise})).status_code == 400
        size = 4000
        while (await shop.http.post("http://shop/lumengate/sell", json={**form, "text": noise[:size]})).status_code == 400:
            size -= 100
        made = (await shop.http.post("http://shop/lumengate/sell", json={**form, "text": noise[:size]})).json()
        assert size >= 1500 and len(made["url"]) < 3100
        r = await shop.http.get(made["url"])
        assert r.status_code == 402 and sum(len(k) + len(v) for k, v in r.headers.items()) < 7000
        assert (await shop.buyer().get(made["url"])).text == noise[:size]
        text = "The quick brown fox jumps over the lazy dog. " * 88  # ordinary writing packs well: 4,000 characters fit
        assert (await shop.http.post("http://shop/lumengate/sell", json={**form, "text": text[:4000]})).status_code == 200
    go(story())


def test_an_assistant_waits_for_a_group_without_hanging(shop):
    from lumengate.mcp import build

    async def story():
        b = shop.buyer()
        server = build(b)

        async def use(tool, **args):
            return json.loads((await server.call_tool(tool, args)).content[0].text)
        b_join = b.join

        async def quick(url, at_most, **kw):
            return await b_join(url, at_most, **{**kw, "patience": 0.3, "every": 0.1})
        b.join = quick
        said = await use("join", url="http://shop/report", at_most="3")
        assert said["waiting"] is True and (said["people_in"], said["people_needed"]) == (1, 5)
        assert (await use("spent"))["locked_for_groups"] == "3"
        assert (await use("money_back")) == {"came_back": "3"}
        assert (await use("spent")) == {"paid": "0", "cost_by_now": "0", "budget": "50", "locked_for_groups": "0"}
    go(story())


def test_a_seller_with_a_goal_and_a_free_sample(shop):
    """30 in total from ten classmates. The page offers the group first, and says what is inside."""
    async def story():
        author = shop.person()
        before = await shop.balance(author.public_key)
        form = {"title": "Notes", "text": "The whole text", "price": "30", "floor": "0", "pay_to": author.public_key,
                "preview": "Five chapters", "goal": "10"}

        async def make(**change):
            return await shop.http.post("http://shop/lumengate/sell", json={**form, **change})
        made = (await make()).json()
        offer = (await shop.http.get(made["url"])).json()["accepts"][0]["extra"]
        assert (offer["goal"], offer["preview"]) == (10, "Five chapters")
        page = await shop.http.get(made["url"], headers={"Accept": "text/html"})
        assert "Five chapters" in page.text and "The whole text" not in page.text
        ten = [shop.buyer() for _ in range(10)]
        got = await asyncio.gather(*(b.join(made["url"], "3", patience=60, every=0.3) for b in ten))
        assert {g.text for g in got} == {"The whole text"}
        assert await shop.balance(author.public_key) == before + 30 * STROOPS
        assert {await b.really_spent() for b in ten} == {3 * STROOPS}
        for change in ({"goal": "1"}, {"goal": "21"}, {"goal": "x"}, {"goal": -3}, {"goal": 2.5}, {"goal": "10", "floor": "30"},
                       {"goal": None}, {"preview": "x" * 301}, {"preview": 7}, {"goal": "\u0663"}):
            assert (await make(**change)).status_code == 400, change
        old = (await make(goal=0, preview="")).json()  # and a link without either still works
        assert (await shop.http.get(old["url"])).json()["accepts"][0]["extra"]["goal"] == 0
    go(story())


PDF = b"%PDF-1.7\n" + bytes(range(256)) * 400


def test_a_pdf_is_sold_and_the_store_never_sees_it(shop):
    async def story():
        up = await shop.http.post("http://shop/lumengate/file", content=PDF)
        kept = [f.read_bytes() for f in shop.gate.files._path.iterdir()]
        assert len(kept) == 1 and b"PDF" not in kept[0] and PDF[50:80] not in kept[0]
        author = shop.person().public_key
        form = {"title": "Notes", "text": "", "price": "4", "floor": "1", "pay_to": author, "file": up.json()["file"]}
        made = (await shop.http.post("http://shop/lumengate/sell", json=form)).json()
        page = await shop.http.get(made["url"], headers={"Accept": "text/html"})
        assert page.status_code == 402 and len(made["url"]) < 400
        a = shop.buyer()
        got = await a.get(made["url"])
        assert got.content == PDF and got.headers["content-type"] == "application/pdf"
        shop.gate.shelf._db.execute("DELETE FROM answers")  # a shop that lost its memory makes the same copy again
        assert (await shop.buyer().get(made["url"])).content == PDF
        for body in (b"", b"<html><script>alert(1)</script>", b"MZ\x90", b"PK\x03\x04", b"%PDF-" + b"x" * 4_000_000):
            assert (await shop.http.post("http://shop/lumengate/file", content=body)).status_code == 400
        for file in ("x", "../../etc/passwd", made["resource"][3:], 7, ["a"], form["file"][:-4] + "AAAA"):
            assert (await shop.http.post("http://shop/lumengate/sell", json={**form, "file": file})).status_code == 400, file
        codes = [(await shop.http.post("http://shop/lumengate/file", content=b"%PDF-1")).status_code for _ in range(42)]
        assert codes[0] == 200 and codes[-1] == 429
    go(story())


def test_a_file_is_fixed_before_anybody_pays(shop):
    """The offer names the file's type, size and fingerprint, and the link that names the item holds them."""
    async def story():
        up = (await shop.http.post("http://shop/lumengate/file", content=PDF)).json()["file"]
        author = shop.person().public_key
        form = {"title": "Notes", "text": "", "price": "4", "floor": "1", "pay_to": author, "file": up}
        made = (await shop.http.post("http://shop/lumengate/sell", json=form)).json()
        offer = (await shop.http.get(made["url"])).json()["accepts"][0]["extra"]
        promised = {"sha256": hashlib.sha256(PDF).hexdigest(), "bytes": len(PDF), "type": "application/pdf"}
        assert offer["file"] == promised and offer["sha256"] is None
        got = await shop.buyer().get(made["url"])
        assert hashlib.sha256(got.content).hexdigest() == promised["sha256"]
        # A text can be short enough to guess from its fingerprint, so a text never shows one.
        text = (await shop.http.post("http://shop/lumengate/sell", json={**form, "file": "", "text": "yes"})).json()
        assert (await shop.http.get(text["url"])).json()["accepts"][0]["extra"]["file"] is None
        # Links from before this still open.
        old = shop.gate.links
        body = json.dumps(["Old", "", 4 * STROOPS, 0, author, "", 0, "somewhere"]).encode()
        sealed = base64.urlsafe_b64encode(old._box.encrypt(zlib.compress(body))).decode().rstrip("=")
        assert (old.open(sealed).file, old.open(sealed).sha256) == ("somewhere", "")
    go(story())


def test_a_file_that_was_swapped_in_the_store_is_never_delivered(shop):
    """The seller is not paid for it, and the buyer takes everything back."""
    async def story():
        up = (await shop.http.post("http://shop/lumengate/file", content=PDF)).json()["file"]
        author = shop.person().public_key
        form = {"title": "Notes", "text": "", "price": "4", "floor": "1", "pay_to": author, "file": up}
        made = (await shop.http.post("http://shop/lumengate/sell", json=form)).json()
        for f in shop.gate.files._path.iterdir():
            f.write_bytes(shop.gate.links.lock(b"%PDF-1.7 something else"))
        before = await shop.balance(author)
        b = shop.buyer()
        answer = await b.get(made["url"])
        assert answer.status_code == 410 and b"something else" not in answer.content
        terms = b.bought[0]
        quote = await shop.chain.quote(terms)
        assert quote["print"] is None and quote["until"] and await shop.balance(author) == before
    go(story())


def test_the_numbers_are_counted_once_from_the_ledger():
    from stellar_sdk import scval

    from lumengate.numbers import Numbers

    who = [Keypair.random().public_key for _ in range(2)]

    def event(i, kind, buyer, **data):
        topic = [scval.to_symbol(kind), scval.to_bytes(b"i" * 32)] + ([scval.to_address(buyer)] if buyer else [])
        value = scval.to_map({scval.to_symbol(k): v for k, v in data.items()})
        return {"id": f"{i}", "topic": [t.to_xdr() for t in topic], "value": value.to_xdr(), "ledgerClosedAt": "2026-12-30T10:00:00Z", "txHash": f"tx{i // 4}"}
    first = [event(1, "bought", who[0], number=scval.to_uint32(1), each=scval.to_int128(100)), event(2, "joined", who[1], most=scval.to_int128(50))]
    second = [first[1], event(3, "bought", who[1], number=scval.to_uint32(2), each=scval.to_int128(50)),
              event(4, "paid_back", who[0], amount=scval.to_int128(50)), event(5, "delivered", None, paid=scval.to_int128(1))]

    class Fake:
        contract = "C"
        asked: list = []

        async def call(self, method, params):
            self.asked.append(params)
            if method == "getHealth":
                return {"oldestLedger": 1}
            here = {"latestLedger": 9, "oldestLedgerCloseTime": "1798600000"}
            if "startLedger" in params:
                return {**here, "events": first, "cursor": f"{5 << 32}-1"}
            if params["pagination"]["cursor"] == f"{5 << 32}-1":
                return {**here, "events": second, "cursor": f"{9 << 32}-1"}
            return {**here, "events": [], "cursor": f"{9 << 32}-1"}

    async def story():
        n = Numbers(Fake())
        for _ in range(2):
            said = await n.now()
            n._read = -99
            assert (said["purchases"], said["buyers"], said["items"], said["joined"], said["paid_back"], said["refunded"]) == (2, 2, 1, 1, 1, 0)
        assert [(e["what"], e["amount"], e["people"], e["paid_back"]) for e in said["latest"]] == [("paid_back", "50", 1, 1), ("bought", "100", 2, 0)]
        assert said["since"] == "2026-12-30T10:00:00Z"
    asyncio.run(story())
