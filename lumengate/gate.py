from __future__ import annotations

import asyncio
import base64
import hashlib
import inspect
import ipaddress
import json
import logging
import random
import time
from functools import wraps
from pathlib import Path
from typing import Any, Callable, get_args, get_origin
from urllib.parse import parse_qsl, urlencode, urlsplit

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel
from stellar_sdk import Keypair, StrKey

from . import proof
from .chain import NETWORKS, Chain, Terms, deployed
from .errors import BadProof, ChainDown, LumengateError, NotDelivered, NotPaid, Refused
from .files import LONGEST_FILE, Files
from .links import LONGEST_SAMPLE, BadLink, Item, Links, check_goal, kind_of
from .money import XLM, Asset, from_stroops, to_stroops
from .numbers import Numbers
from .shelf import Shelf

WEB = Path(__file__).parent / "web"
FILES = {
    "stellar-base.min.js": "text/javascript", "varial-sdk.min.js": "text/javascript",
    "lumengate.js": "text/javascript", "page.js": "text/javascript", "qr.js": "text/javascript", "sell.js": "text/javascript",
    "style.css": "text/css",
    "gate-wide.webp": "image/webp", "gate-tall.webp": "image/webp", "icon.svg": "image/svg+xml", "geist.woff2": "font/woff2",
}
log = logging.getLogger("lumengate")
EDITION = "edition"
SEVERAL = (list, set, frozenset, tuple)
# x402 version 2 names for the three headers.
OFFER, PROOF, RECEIPT = "PAYMENT-REQUIRED", "PAYMENT-SIGNATURE", "PAYMENT-RESPONSE"


class Lumengate:
    """
    gate = Lumengate(pay_to="G...")
    gate.init_app(app)

    @app.get("/report")
    @gate.share("10", floor="1")
    async def report(): ...

    The first buyer pays 10. Later buyers pay less and less, most of it goes back to
    the buyers before them, and the seller gets 1 more each time.
    """

    def __init__(
        self,
        pay_to: str,
        *,
        name: str = "Lumengate",
        asset: Asset = XLM,
        network: str = "testnet",
        contract: str | None = None,
        rpc: str | None = None,
        friendbot: str | None = None,
        keeper: str | None = None,
        deliver_within: int = 600,
        answers: str = ":memory:",
        origin: str | None = None,
        links: bool = False,
        files: Files | None = None,
        welcome: tuple[str, str] | None = None,
        http: httpx.AsyncClient | None = None,
    ) -> None:
        """
        name     part of what the contract calls each item. Changing it starts every
                 item again from zero buyers.
        keeper   the secret key of an account that confirms deliveries. With it, the contract
                 holds your money until the answer exists, and refunds everybody when it
                 does not come within `deliver_within` seconds of the first sale. This key
                 can do nothing else and never gets money. It needs a little XLM for fees.
                 Without it you are paid at once and the page tells buyers so.
        answers  a file for finished answers, so that a restart does not run them again.
        origin   the public address, such as https://shop.example. Needed everywhere but on
                 your own computer: buyers sign it, and a Host header can be a lie.
        links    also gives anybody a page, /lumengate/sell, to sell a text of their own.
                 With files=Folder("sold") or files=VercelBlob(token) they can sell a PDF too.
                 The money goes to them. Your keeper confirms the delivery and pays that fee.
        welcome  a button at the top of the shop page: (text, path).
        """
        if network not in NETWORKS:
            raise ValueError("network must be 'testnet' or 'mainnet'")
        contract = contract or deployed(network)
        if not contract or not StrKey.is_valid_contract(contract):
            raise ValueError(f"no Lumengate contract is known for {network}. Pass contract='C...'")
        if not StrKey.is_valid_ed25519_public_key(pay_to):
            raise ValueError(f"not a Stellar account (G...): {pay_to!r}")
        self.net = {**NETWORKS[network]}
        self.net["rpc"] = rpc or self.net["rpc"]
        if network == "testnet" and friendbot:
            self.net["friendbot"] = friendbot
        self.pay_to, self.name, self.asset, self.network = pay_to, name, asset, network
        self.origin = origin.rstrip("/") if origin else None
        self.token = asset.contract(self.net["passphrase"])
        self.chain = Chain(contract, self.net["passphrase"], self.net["rpc"], http)
        self.keeper = Keypair.from_secret(keeper) if keeper else None
        self.deliver_within = deliver_within if keeper else 0
        if keeper and not 30 <= deliver_within <= 30 * 86400:
            raise ValueError("deliver_within must be between 30 seconds and 30 days")
        self._keeping = asyncio.Lock()
        self._awake = False
        self.welcome = welcome
        if links and not keeper:
            raise ValueError("links needs a keeper: see Lumengate(keeper=...)")
        self.links = Links(keeper) if links and keeper else None
        self.files, self._uploads = files, []
        self.numbers = Numbers(self.chain)
        self._tried: dict[Terms, float] = {}
        self.shelf = Shelf(answers)
        self._making: dict[str, asyncio.Lock] = {}
        self._quotes: dict[Terms, tuple[float, dict]] = {}
        self._seated: set[tuple[bytes, str]] = set()

    # Setting up

    def init_app(self, app: FastAPI) -> FastAPI:
        app.add_exception_handler(LumengateError, self._on_error)
        for path, view in {
            "/lumengate": self._home, "/lumengate/live": self._live, "/lumengate/cheat": self._cheat,
            "/lumengate/routes": self._routes, "/lumengate/health": self._health,
            "/lumengate/numbers": self.numbers.now,
            "/lumengate/web/{name}": self._file,
        }.items():
            app.add_api_route(path, view, methods=["GET"], include_in_schema=False)
        if self.links:
            app.add_api_route("/lumengate/sell", self._sell, methods=["GET"], include_in_schema=False)
            app.add_api_route("/lumengate/sell", self._make_link, methods=["POST"], include_in_schema=False)
            if self.files:
                app.add_api_route("/lumengate/file", self._take_file, methods=["POST"], include_in_schema=False)
            app.add_api_route("/s/{sealed}", self._serve_link, methods=["GET"], include_in_schema=False)
        return app

    def share(self, price: str, *, floor: str = "0", title: str | None = None,
              deliver_within: int | None = None, every: int | None = None,
              goal: int = 0, preview: str = "", asset: Asset | None = None, shop: bool = True) -> Callable:
        """Sell a GET route. Everyone who buys the same URL ends up paying the same.

        price  what the first buyer pays, and what the seller gets for it.
        floor  what the seller gets from every later sale. After n buyers each has paid
               floor + (price - floor) / n. With floor = price it is an ordinary fixed price.

        goal     how many buyers you hope for, 2 to 20. With price="300" and goal=10 the page
                 says "30 each, once 10 are in" and offers a group first. Nobody pays before
                 the group is complete, and you get the whole price when it is.
        preview  a free sample that everybody sees before buying.
        asset    what this one item costs, when that is not the shop's asset: lumengate.USDC_TESTNET.
                 Your account has to accept the asset first (a trustline), or the sale is refused.

        every  for answers that get old: a new edition every so many seconds. Each edition
               is an item of its own with its own buyers, and stays open to them.
        shop   whether this route appears in the shop's own list (/lumengate and its home page).
               The route still works and can still be bought; set it False to keep a demo or a
               helper route out of the shelf.

        The route runs once per URL and its answer is kept. Path and query together are
        the URL, so /weather?city=Kolkata and /weather?city=Delhi are two things to buy.
        Query parameters that the route does not know, such as utm_source, do not count.
        """
        if every is not None and every < 60:
            raise ValueError("an edition has to last at least 60 seconds")
        if len(preview) > LONGEST_SAMPLE:
            raise ValueError(f"a preview has at most {LONGEST_SAMPLE} characters")
        try:
            check_goal(goal, to_stroops(price), to_stroops(floor, zero_ok=True))
        except BadLink as exc:
            raise ValueError(str(exc)) from exc
        wait = self.deliver_within if deliver_within is None else deliver_within
        if wait and not self.keeper:
            raise ValueError("deliver_within needs a keeper: see Lumengate(keeper=...)")
        top, low = to_stroops(price), to_stroops(floor, zero_ok=True)
        if low > top:
            raise ValueError("the floor cannot be higher than the price")
        sold_in = asset or self.asset
        token = sold_in.contract(self.net["passphrase"])

        def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
            try:
                signature = inspect.signature(func, eval_str=True)
            except NameError:
                signature = inspect.signature(func)

            # FastAPI hands over the request once. If the route asks for it, we read it there.
            own = next((p.name for p in signature.parameters.values() if p.annotation is Request), None)

            @wraps(func)
            async def paid(*args: Any, **kwargs: Any) -> Any:
                _lg_request = kwargs[own] if own else kwargs.pop("_lg_request")

                async def run() -> Any:
                    if inspect.iscoroutinefunction(func):
                        return await func(*args, **kwargs)
                    return await run_in_threadpool(func, *args, **kwargs)

                return await self._serve_route(_lg_request, top, low, wait, every, run, token)

            # FastAPI reads the signature to decide what to inject.
            params = list(signature.parameters.values())
            extra = inspect.Parameter("_lg_request", inspect.Parameter.KEYWORD_ONLY, annotation=Request)
            tail = [p for p in params if p.kind is inspect.Parameter.VAR_KEYWORD]
            head = [p for p in params if p.kind is not inspect.Parameter.VAR_KEYWORD]
            paid.__signature__ = signature.replace(parameters=[*head, *([] if own else [extra]), *tail])  # type: ignore[attr-defined]
            paid.__lumengate__ = {  # type: ignore[attr-defined]
                "price": from_stroops(top), "floor": from_stroops(low), "asset": sold_in.code, "wait": wait, "every": every,
                "goal": goal, "preview": preview, "issuer": sold_in.issuer, "token": token, "shop": shop,
                "title": title or (inspect.getdoc(func) or func.__name__.replace("_", " ")).split("\n")[0],
            }
            return paid

        return decorator

    def terms(self, resource: str, price: int, floor: int, wait: int | None = None, pay_to: str | None = None,
              token: str | None = None) -> Terms:
        return Terms(pay_to or self.pay_to, token or self.token, price, floor, Terms.name(self.name, resource),
                     self.keeper.public_key if self.keeper else self.pay_to,
                     self.deliver_within if wait is None else wait)

    def _terms_of(self, name: str, info: dict) -> Terms:
        return self.terms(name, to_stroops(info["price"]), to_stroops(info["floor"], zero_ok=True), info["wait"],
                          info.get("pay_to"), info.get("token"))

    # Serving a request

    async def _serve_route(self, request: Request, price: int, floor: int, wait: int, every: int | None, run: Callable,
                           token: str | None = None) -> Response:
        if request.method not in ("GET", "HEAD"):
            raise RuntimeError("@gate.share() is for GET routes: everyone gets the same answer")
        resource = _resource(request.url.path, request.url.query, _asks_for(request.scope["route"]), every)
        terms = self.terms(resource, price, floor, wait, token=token)
        if every:
            now, asked = int(time.time()) // every, request.query_params.get(EDITION)
            if asked is None:
                root = request.scope.get("root_path", "")
                return RedirectResponse(root + _edition(resource, now), headers={"Cache-Control": "no-store"})
            if not (asked.isascii() and asked.isdigit() and len(asked) < 12 and str(int(asked)) == asked):
                raise NoSuchEdition("There is no such edition.")
            resource = _edition(resource, int(asked))
            terms = self.terms(resource, price, floor, wait, token=token)
            if int(asked) != now and await run_in_threadpool(self.shelf.get, resource) is None:
                # Somebody can buy in the last second of an edition and open it in the next one.
                if int(asked) != now - 1 or not (await self.chain.quote(terms))["buyers"]:
                    raise NoSuchEdition("This edition is not for sale. Leave out the edition to get the newest one.")
        return await self._serve(request, resource, terms, run)

    async def _serve_link(self, request: Request, sealed: str) -> Response:
        item = self.links.open(sealed)
        if item is None:
            return Response("There is nothing at this link.", 404, media_type="text/plain")
        resource = "/s/" + sealed

        async def run() -> Response:
            if item.file:
                if not self.files:
                    raise RuntimeError("this link needs Lumengate(files=...)")
                body = self.links.unlock(await self.files.get(item.file))
                if item.sha256 and hashlib.sha256(body).hexdigest() != item.sha256:
                    # Not confirming it leaves the first buyers their refund.
                    raise NotDelivered("The stored file is not the one that was promised, so it was not delivered.")
                return Response(body, media_type=kind_of(body))
            return Response(item.text, media_type="text/plain; charset=utf-8")
        return await self._serve(request, resource, self._terms_of(resource, self._link_info(item)), run)

    def _link_info(self, item: Item) -> dict:
        return {**Links.info(item, self.deliver_within), "asset": self.asset.code, "every": None, "pay_to": item.pay_to}

    async def _serve(self, request: Request, resource: str, terms: Terms, run: Callable) -> Response:
        wait = terms.wait
        header = request.headers.get(PROOF)
        if not header:
            if wait:
                await self._tidy(resource, terms, run)
            raise NotPaid(await self._offer(request, resource, terms), "This has to be bought first.")
        buyer = proof.check(header, self._host(request))
        known = (terms.resource, buyer) in self._seated
        if not known and await self.chain.seat(terms, buyer) is None:
            if wait:
                await self._tidy(resource, terms, run)
            offer = await self._offer(request, resource, terms)
            raise NotPaid(offer, "This account has not bought this yet.")

        kept, failed = await self._answer(resource, run)
        if failed is not None:
            return failed  # the buyer keeps their seat and can ask again for nothing
        if not known:
            if wait:
                await self._deliver(terms, hashlib.sha256(kept[1]).digest())
            if len(self._seated) > 50_000:
                self._seated.clear()
            self._seated.add((terms.resource, buyer))  # after delivery a seat is never taken away
        media_type, body = kept
        receipt = {"success": True, "network": self.net["id"], "payer": buyer, "contract": self.chain.contract}
        return Response(body, media_type=media_type, headers={
            RECEIPT: _b64(receipt), "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
            "ETag": f'"{hashlib.sha256(body).hexdigest()}"'})

    async def _tidy(self, resource: str, terms: Terms, run: Callable) -> None:
        """Keeps the shop open. Somebody can pay the contract and never come to open the
        answer. Without this the time would run out and nobody else could buy.

        So the next visitor's request delivers it. When it is too late for that, it sends
        everybody their money back, and the item can be sold again."""
        quote = await self._quote(terms)
        if not quote["until"] or time.monotonic() - self._tried.get(terms, -1e9) < 20:
            return
        if len(self._tried) > 5_000:
            self._tried.clear()
        self._tried[terms] = time.monotonic()
        try:
            if quote["until"] < time.time():
                async with self._keeping:
                    await self.chain.refund(self.keeper, terms)
                self._quotes.pop(terms, None)
                self._tried.pop(terms, None)
            else:
                kept, _ = await self._answer(resource, run)
                if kept:
                    await self._deliver(terms, hashlib.sha256(kept[1]).digest())
        except Exception:  # whatever went wrong here, this visitor only asked for the price
            log.exception("could not tidy up %s", resource)

    async def _deliver(self, terms: Terms, print_: bytes) -> None:
        """Confirms the answer on the ledger, once. That is what pays the seller."""
        async with self._keeping:  # one at a time: one account has one sequence number
            await self.wake_play_accounts()
            for attempt in range(6):
                quote = await self.chain.quote(terms)
                if quote["print"] is not None:
                    return
                if quote["until"] and quote["until"] < time.time():
                    raise NotDelivered("This came too late. The buyers can have all their money back.")
                try:
                    await self.chain.deliver(self.keeper, terms, print_)
                    self._quotes.pop(terms, None)
                    return
                except Refused:
                    # Another copy of this server delivered it, or used the keeper's account
                    # for something else in the same second. Look again, a little later.
                    if attempt == 5:
                        raise
                    await asyncio.sleep(random.random() * (attempt + 1))

    async def _answer(self, resource: str, run: Callable) -> tuple[tuple | None, Response | None]:
        kept = await run_in_threadpool(self.shelf.get, resource)
        if kept is None:
            lock = self._making.setdefault(resource, asyncio.Lock())
            try:
                async with lock:
                    kept = await run_in_threadpool(self.shelf.get, resource)
                    if kept is None:
                        result = await run()
                        if not isinstance(result, Response):
                            result = JSONResponse(jsonable_encoder(result))
                        if result.status_code >= 400:
                            return None, result
                        body = getattr(result, "body", None)
                        if body is None:
                            raise RuntimeError("@gate.share() cannot keep a streaming response")
                        kept = (result.headers.get("content-type"), bytes(body))
                        await run_in_threadpool(self.shelf.put, resource, *kept)
            finally:
                if not lock.locked():  # nobody else is waiting for it
                    self._making.pop(resource, None)
        return kept, None

    async def _quote(self, terms: Terms) -> dict:
        now = time.monotonic()
        held = self._quotes.get(terms)
        if held is None or now - held[0] > 2:  # so that a flood of visitors is not a flood of calls
            try:
                fresh = await self.chain.quote(terms)
            except ChainDown:
                if held is None:
                    raise
                return held[1]  # what we knew a moment ago is better than an error page
            if len(self._quotes) > 5_000:
                self._quotes.clear()
            held = (now, fresh)
            self._quotes[terms] = held
        return held[1]

    async def _offer(self, request: Request, resource: str, terms: Terms) -> dict:
        quote = await self._quote(terms)
        kept = await run_in_threadpool(self.shelf.get, resource)
        found = self._find(request.app, resource)
        info = found[1] if found else {}
        return {
            "x402Version": 2,
            "error": "Payment required",
            "resource": {"url": self._origin(request) + resource, "description": info.get("title") or self.name,
                         "mimeType": (kept[0] if kept else None) or "application/json"},
            "accepts": [{
                "scheme": "equal-share",
                "network": self.net["id"],
                "amount": str(quote["next"]),
                "asset": terms.token,
                "payTo": self.chain.contract,
                "maxTimeoutSeconds": 120,
                "extra": {
                    "terms": terms.as_json(), "resource": resource, "site": self.name,
                    "assetCode": info.get("asset") or self.asset.code, "decimals": 7,
                    "issuer": info["issuer"] if "issuer" in info else self.asset.issuer,
                    "buyers": quote["buyers"], "each": str(quote["each"]),
                    "goal": info.get("goal") or 0, "preview": info.get("preview") or "",
                    # For a file sold by link: its type, size and SHA-256, fixed when the link was made.
                    "file": info.get("file"),
                    # The fingerprint of the answer, and its size. Only once it is on the ledger,
                    # which is after delivery. Before that, showing them would give a non-buyer the
                    # hash and exact length of a paid answer, and a short one could be guessed from it.
                    "sha256": quote["print"].hex() if quote["print"] else None,
                    "until": quote["until"],
                    "bytes": len(kept[1]) if quote["print"] and kept else None,
                },
            }],
        }

    def _title(self, app: FastAPI, resource: str) -> str:
        found = self._find(app, resource)
        return found[1]["title"] if found else self.name

    def _origin(self, request: Request) -> str:
        if self.origin:
            return self.origin
        # Whoever sends the request chooses this header. A signature that was meant for
        # another site must not count here, so it is believed only for private addresses.
        host = request.headers.get("host", "")
        if not _at_home(host):
            raise NoOrigin("This shop does not know its own address. Its owner has to set origin=... first.")
        return f"{request.url.scheme}://{host}"

    def _host(self, request: Request) -> str:
        return self._origin(request).split("://", 1)[1]

    # Pages and small endpoints

    async def _on_error(self, request: Request, exc: LumengateError) -> Response:
        headers = {"Cache-Control": "no-store", "Vary": f"Accept, {PROOF}"}
        if isinstance(exc, NotPaid):
            if len(packed := _b64(exc.offer)) < 6_000:  # longer ones break proxies. The body says the same
                headers[OFFER] = packed
            if "text/html" in request.headers.get("accept", ""):
                return self._html("buy.html", request, exc.offer, 402, headers)
            return JSONResponse({**exc.offer, "error": str(exc)}, 402, {**headers, "X-Content-Type-Options": "nosniff"})
        if isinstance(exc, ChainDown):
            headers["Retry-After"] = "3"
        if isinstance(exc, BadProof):
            headers["WWW-Authenticate"] = "Payment"
        return JSONResponse({"error": str(exc)}, exc.status, headers)

    def _page(self, name: str, request: Request, offer: dict | None, **more: Any) -> str:
        root = request.scope.get("root_path", "").rstrip("/")
        data = {"offer": offer, "root": root, "host": self._host(request), "rpc": self.net["rpc"],
                "passphrase": self.net["passphrase"], "friendbot": self.net["friendbot"],
                "explorer": self.net["explorer"], "issuer": self.asset.issuer, "shop": self.name, **more}
        # "<" is escaped so that no value can close the script tag.
        blob = json.dumps(data).replace("<", "\\u003c")
        return ((WEB / name).read_text("utf-8")
                .replace("__WEB__", f"{root}/lumengate/web").replace("__ROOT__", root).replace("__DATA__", blob))

    def _html(self, name: str, request: Request, offer: dict | None, status: int = 200,
              headers: dict | None = None, **more: Any) -> HTMLResponse:
        services = " ".join(sorted({"{0.scheme}://{0.netloc}".format(urlsplit(u))
                                    for u in (self.net["rpc"], self.net["friendbot"]) if u}))
        return HTMLResponse(self._page(name, request, offer, **more), status, {
            "Content-Security-Policy":
                "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; "
                f"connect-src 'self' {services}; frame-src 'self'; frame-ancestors 'self'; base-uri 'none'; form-action 'none'",
            "X-Content-Type-Options": "nosniff", "Referrer-Policy": "strict-origin-when-cross-origin", **(headers or {})})

    async def _sell(self, request: Request) -> Response:
        return self._html("sell.html", request, None, contract=self.chain.contract, files=bool(self.files))

    async def _take_file(self, request: Request) -> Response:
        now = time.monotonic()
        self._uploads = [t for t in self._uploads if now - t < 3600]
        if len(self._uploads) >= 40:
            raise TooMany("Many files came in during the last hour. Try again later, or sell a link.")
        parts, size = [], 0
        async for piece in request.stream():
            size += len(piece)
            if size > LONGEST_FILE:
                raise BadLink("The file is too big. It can have 4 MB.")
            parts.append(piece)
        body = b"".join(parts)
        kind_of(body)
        self._uploads.append(now)
        return JSONResponse({"file": self.links.seal_file(await self.files.put(self.links.lock(body)), body)})

    async def _make_link(self, request: Request) -> Response:
        body = b""
        async for piece in request.stream():
            body += piece
            if len(body) > 40_000:
                raise BadLink("That is too long.")
        try:
            form = json.loads(body)
            fields = [form.get(k) for k in ("title", "text", "price", "floor", "pay_to")]
            fields += [form.get("preview", ""), form.get("goal", 0), form.get("file", "")]
        except (ValueError, AttributeError) as exc:
            raise BadLink("Fill in every field.") from exc
        sealed = self.links.make(*fields)
        pay_to = self.links.open(sealed).pay_to
        if not await self.chain.exists(pay_to):
            # Money that cannot arrive would mean a delivery that fails, and refunds for everybody.
            raise BadLink("That Stellar account does not exist on this network yet.")
        return JSONResponse({"resource": f"/s/{sealed}", "url": f"{self._origin(request)}/s/{sealed}"})

    async def _cheat(self, request: Request, resource: str) -> Response:
        """Attacks on one item, sent to the real contract."""
        return await self._show("cheat.html", request, resource)

    async def _live(self, request: Request, resource: str) -> Response:
        """One item on a big screen: a code to scan, and the money going back."""
        return await self._show("live.html", request, resource)

    async def _show(self, page: str, request: Request, resource: str) -> Response:
        found = self._find(request.app, resource)
        if found is None:
            return RedirectResponse(request.scope.get("root_path", "") + "/lumengate")
        name, info = found
        terms = self._terms_of(name, info)
        return self._html(page, request, await self._offer(request, name, terms), title=info["title"])

    async def _home(self, request: Request) -> Response:
        """What this shop sells, and how each thing is doing."""
        items = await self._routes(request, patient=True)
        return self._html("shop.html", request, None, items=[i for i in items if i["offer"]], welcome=self.welcome,
                          sell=bool(self.links), down=any(i["offer"] is None for i in items))

    async def _routes(self, request: Request, patient: bool = False) -> list[dict]:
        # Only what the seller wrote down. What people looked up is nobody else's business.
        names = [r.path for r in _priced(request.app)
                 if "{" not in r.path and not _needs_query(r) and r.endpoint.__lumengate__.get("shop", True)]
        items = []
        for name in names:
            found = self._find(request.app, name)
            if found:
                name, info = found
                terms = self._terms_of(name, info)
                try:
                    offer = (await self._offer(request, name, terms))["accepts"][0]
                except ChainDown:
                    if not patient:
                        raise
                    offer = None
                items.append({"resource": name, **info, "offer": offer})
        return items

    async def wake_play_accounts(self) -> None:
        """Test network only: gives the keeper and the seller test money if they have no account."""
        if self._awake or not self.net["friendbot"]:
            return
        for address in {self.pay_to, self.keeper.public_key if self.keeper else self.pay_to}:
            if not await self.chain.exists(address):
                await self.chain.http.get(self.net["friendbot"], params={"addr": address})
        self._awake = True

    async def _health(self) -> dict:
        ledger = (await self.chain.call("getLatestLedger", {}))["sequence"]
        return {"status": "ok", "guarantee_seconds": self.deliver_within, "network": self.net["id"], "contract": self.chain.contract,
                "pay_to": self.pay_to, "ledger": ledger}

    async def _file(self, name: str) -> Response:
        if name not in FILES:
            return Response(status_code=404)
        return FileResponse(WEB / name, media_type=FILES[name], headers={
            "Cache-Control": "public, max-age=86400" if name.endswith(("webp", "woff2")) else "no-cache"})

    def _find(self, app: FastAPI, resource: str) -> tuple[str, dict] | None:
        path, _, query = resource.partition("?")
        if self.links and path.startswith("/s/"):
            item = self.links.open(path[3:])
            return (path, self._link_info(item)) if item else None
        for route in _priced(app):
            if route.path_regex.match(path):
                info = route.endpoint.__lumengate__
                name = _resource(path, query, _asks_for(route), info["every"])
                if info["every"]:
                    asked = dict(parse_qsl(query)).get(EDITION, "")
                    now = int(time.time()) // info["every"]
                    name = _edition(name, int(asked) if asked.isascii() and asked.isdigit() and len(asked) < 12 else now)
                return name, info
        return None


class NoSuchEdition(LumengateError):
    status = 404


class TooMany(LumengateError):
    status = 429


class NoOrigin(LumengateError):
    status = 500


def _priced(app: FastAPI) -> list:
    return [r for r in app.routes if hasattr(getattr(r, "endpoint", None), "__lumengate__")]


def _needs_query(route: Any) -> bool:
    return any(p.field_info.is_required() for p in route.dependant.query_params)


def _asks_for(route: Any) -> dict[str, bool] | None:
    """The query parameters that the route reads, and whether each takes several values.
    None when that cannot be known."""
    if any(p.annotation is Request for p in inspect.signature(route.endpoint.__wrapped__).parameters.values()):
        return None
    names, todo = {}, [route.dependant]
    while todo:
        part = todo.pop()
        if part is not route.dependant and part.request_param_name:
            return None
        todo += part.dependencies
        for p in part.query_params:
            kind = p.field_info.annotation
            if inspect.isclass(kind) and issubclass(kind, BaseModel):
                return None
            names[p.alias] = any(get_origin(k) in SEVERAL or k in SEVERAL for k in (kind, *get_args(kind)))
    return names


def _resource(path: str, query: str, known: dict[str, bool] | None = None, editions: Any = None) -> str:
    """One name for one thing: ?a=1&b=2 and ?b=2&a=1&utm_source=x are the same, and so
    are ?a=0&a=1 and ?a=1, because the route only sees the last one."""
    pairs = [p for p in parse_qsl(query, keep_blank_values=True)
             if (known is None or p[0] in known) and not (editions and p[0] == EDITION)]
    last = dict(pairs)
    several = known or {}
    pairs = sorted(p for p in pairs if several.get(p[0])) + sorted(i for i in last.items() if not several.get(i[0]))
    pairs.sort()
    return f"{path}?{urlencode(pairs)}" if pairs else path


def _edition(resource: str, number: int) -> str:
    return f"{resource}{'&' if '?' in resource else '?'}{EDITION}={number}"


def _at_home(host: str) -> bool:
    name = urlsplit(f"//{host}").hostname or ""
    if name == "localhost" or name.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(name).is_private
    except ValueError:
        return False


def _b64(value: dict) -> str:
    return base64.b64encode(json.dumps(value, separators=(",", ":")).encode()).decode()
