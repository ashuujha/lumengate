from __future__ import annotations

import asyncio
import base64
import hashlib
import inspect
import json
import time
from functools import wraps
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qsl, urlencode

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from stellar_sdk import Keypair, StrKey

from . import proof
from .chain import NETWORKS, Chain, Terms, deployed
from .errors import BadProof, ChainDown, LumengateError, NotDelivered, NotPaid, Refused
from .money import XLM, Asset, from_stroops, to_stroops
from .shelf import Shelf

WEB = Path(__file__).parent / "web"
FILES = {
    "stellar-base.min.js": "text/javascript", "freighter-api.min.js": "text/javascript",
    "lumengate.js": "text/javascript", "page.js": "text/javascript", "qr.js": "text/javascript",
    "style.css": "text/css",
    **{f"{size}-{part}.webp": "image/webp" for size in ("wide", "tall") for part in ("back", "front")},
    **{f"{font}.woff2": "font/woff2" for font in ("rozha", "mukta-400", "mukta-600")},
}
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
        origin   the public address, such as https://shop.example. Set it behind a proxy
                 that changes the Host header.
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
            "/lumengate/web/{name}": self._file,
        }.items():
            app.add_api_route(path, view, methods=["GET"], include_in_schema=False)
        return app

    def share(self, price: str, *, floor: str = "0", title: str | None = None,
              deliver_within: int | None = None) -> Callable:
        """Sell a GET route. Everyone who buys the same URL ends up paying the same.

        price  what the first buyer pays, and what the seller gets for it.
        floor  what the seller gets from every later sale. After n buyers each has paid
               floor + (price - floor) / n. With floor = price it is an ordinary fixed price.

        The route runs once per URL and its answer is kept. Path and query together are
        the URL, so /weather?city=Kolkata and /weather?city=Delhi are two things to buy.
        """
        wait = self.deliver_within if deliver_within is None else deliver_within
        if wait and not self.keeper:
            raise ValueError("deliver_within needs a keeper: see Lumengate(keeper=...)")
        top, low = to_stroops(price), to_stroops(floor, zero_ok=True)
        if low > top:
            raise ValueError("the floor cannot be higher than the price")

        def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
            try:
                signature = inspect.signature(func, eval_str=True)
            except NameError:
                signature = inspect.signature(func)

            @wraps(func)
            async def paid(*args: Any, _lg_request: Request, **kwargs: Any) -> Any:
                async def run() -> Any:
                    if inspect.iscoroutinefunction(func):
                        return await func(*args, **kwargs)
                    return await run_in_threadpool(func, *args, **kwargs)

                return await self._serve(_lg_request, top, low, wait, run)

            # FastAPI reads the signature to decide what to inject.
            params = list(signature.parameters.values())
            extra = inspect.Parameter("_lg_request", inspect.Parameter.KEYWORD_ONLY, annotation=Request)
            tail = [p for p in params if p.kind is inspect.Parameter.VAR_KEYWORD]
            head = [p for p in params if p.kind is not inspect.Parameter.VAR_KEYWORD]
            paid.__signature__ = signature.replace(parameters=[*head, extra, *tail])  # type: ignore[attr-defined]
            paid.__lumengate__ = {  # type: ignore[attr-defined]
                "price": from_stroops(top), "floor": from_stroops(low), "asset": self.asset.code, "wait": wait,
                "title": title or (inspect.getdoc(func) or func.__name__.replace("_", " ")).split("\n")[0],
            }
            return paid

        return decorator

    def terms(self, resource: str, price: int, floor: int, wait: int | None = None) -> Terms:
        return Terms(self.pay_to, self.token, price, floor, Terms.name(self.name, resource),
                     self.keeper.public_key if self.keeper else self.pay_to,
                     self.deliver_within if wait is None else wait)

    def _terms_of(self, name: str, info: dict) -> Terms:
        return self.terms(name, to_stroops(info["price"]), to_stroops(info["floor"], zero_ok=True), info["wait"])

    # Serving a request

    async def _serve(self, request: Request, price: int, floor: int, wait: int, run: Callable) -> Response:
        if request.method not in ("GET", "HEAD"):
            raise RuntimeError("@gate.share() is for GET routes: everyone gets the same answer")
        resource = _resource(request.url.path, request.url.query)
        terms = self.terms(resource, price, floor, wait)
        header = request.headers.get(PROOF)
        if not header:
            raise NotPaid(await self._offer(request, resource, terms), "This has to be bought first.")
        buyer = proof.check(header, self._host(request))
        known = (terms.resource, buyer) in self._seated
        if not known and await self.chain.seat(terms, buyer) is None:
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
            RECEIPT: _b64(receipt), "Cache-Control": "private, no-store",
            "ETag": f'"{hashlib.sha256(body).hexdigest()}"'})

    async def _deliver(self, terms: Terms, print_: bytes) -> None:
        """Confirms the answer on the ledger, once. That is what pays the seller."""
        async with self._keeping:  # one at a time: one account has one sequence number
            await self.wake_play_accounts()
            for attempt in range(3):
                quote = await self.chain.quote(terms)
                if quote["print"] is not None:
                    return
                if quote["until"] and quote["until"] < time.time():
                    raise NotDelivered("This came too late. The buyers can have all their money back.")
                try:
                    await self.chain.deliver(self.keeper, terms, print_)
                    self._quotes.pop(terms, None)
                    return
                except Refused:  # perhaps another copy of this server was faster
                    if attempt == 2:
                        raise

    async def _answer(self, resource: str, run: Callable) -> tuple[tuple | None, Response | None]:
        kept = await run_in_threadpool(self.shelf.get, resource)
        if kept is None:
            lock = self._making.setdefault(resource, asyncio.Lock())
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
            self._making.pop(resource, None)
        return kept, None

    async def _offer(self, request: Request, resource: str, terms: Terms) -> dict:
        now = time.monotonic()
        held = self._quotes.get(terms)
        if held is None or now - held[0] > 2:  # so that a flood of visitors is not a flood of calls
            if len(self._quotes) > 5_000:
                self._quotes.clear()
            held = (now, await self.chain.quote(terms))
            self._quotes[terms] = held
        quote = held[1]
        kept = await run_in_threadpool(self.shelf.get, resource)
        return {
            "x402Version": 2,
            "error": "Payment required",
            "resource": {"url": self._origin(request) + resource, "description": self._title(request.app, resource),
                         "mimeType": (kept[0] if kept else None) or "application/json"},
            "accepts": [{
                "scheme": "equal-share",
                "network": self.net["id"],
                "amount": str(quote["next"]),
                "asset": self.token,
                "payTo": self.chain.contract,
                "maxTimeoutSeconds": 120,
                "extra": {
                    "terms": terms.as_json(), "resource": resource, "site": self.name,
                    "assetCode": self.asset.code, "decimals": 7,
                    "buyers": quote["buyers"], "each": str(quote["each"]),
                    # The fingerprint of the answer. From the ledger when it was delivered there.
                    "sha256": quote["print"].hex() if quote["print"] else
                    hashlib.sha256(kept[1]).hexdigest() if kept else None,
                    "until": quote["until"],
                    "bytes": len(kept[1]) if kept else None,
                },
            }],
        }

    def _title(self, app: FastAPI, resource: str) -> str:
        found = self._find(app, resource)
        return found[1]["title"] if found else self.name

    def _origin(self, request: Request) -> str:
        return self.origin or f"{request.url.scheme}://{request.headers.get('host', '')}"

    def _host(self, request: Request) -> str:
        return self._origin(request).split("://", 1)[1]

    # Pages and small endpoints

    async def _on_error(self, request: Request, exc: LumengateError) -> Response:
        headers = {"Cache-Control": "no-store", "Vary": f"Accept, {PROOF}"}
        if isinstance(exc, NotPaid):
            headers[OFFER] = _b64(exc.offer)
            if "text/html" in request.headers.get("accept", ""):
                return HTMLResponse(self._page("buy.html", request, exc.offer), 402, headers)
            return JSONResponse({**exc.offer, "error": str(exc)}, 402, headers)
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
                .replace("__WEB__", f"{root}/lumengate/web").replace("__DATA__", blob))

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
        return HTMLResponse(self._page(page, request, await self._offer(request, name, terms),
                                       title=info["title"]))

    async def _home(self, request: Request) -> Response:
        """What this shop sells, and how each thing is doing."""
        return HTMLResponse(self._page("shop.html", request, None, items=await self._routes(request), welcome=self.welcome))

    async def _routes(self, request: Request) -> list[dict]:
        names = [r.path for r in _priced(request.app) if "{" not in r.path and not _needs_query(r)]
        names += [n for n in await run_in_threadpool(self.shelf.names) if n not in names]
        items = []
        for name in names:
            found = self._find(request.app, name)
            if found:
                info = found[1]
                terms = self._terms_of(name, info)
                offer = await self._offer(request, name, terms)
                items.append({"resource": name, **info, "offer": offer["accepts"][0]})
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

    @staticmethod
    def _find(app: FastAPI, resource: str) -> tuple[str, dict] | None:
        path, _, query = resource.partition("?")
        for route in _priced(app):
            if route.path_regex.match(path):
                return _resource(path, query), route.endpoint.__lumengate__
        return None


def _priced(app: FastAPI) -> list:
    return [r for r in app.routes if hasattr(getattr(r, "endpoint", None), "__lumengate__")]


def _needs_query(route: Any) -> bool:
    return any(p.field_info.is_required() for p in route.dependant.query_params)


def _resource(path: str, query: str) -> str:
    """One name for one thing: ?a=1&b=2 and ?b=2&a=1 are the same."""
    pairs = urlencode(sorted(parse_qsl(query, keep_blank_values=True)))
    return f"{path}?{pairs}" if pairs else path


def _b64(value: dict) -> str:
    return base64.b64encode(json.dumps(value, separators=(",", ":")).encode()).decode()
