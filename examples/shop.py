"""The demo shop.

    uvicorn examples.shop:app

Set PAY_TO and KEEPER to use accounts of your own.
"""
import asyncio
import hashlib
import json
import logging
import os
import secrets
import tempfile
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import RedirectResponse, Response
from stellar_sdk import Keypair

from lumengate import USDC_TESTNET, Lumengate
from lumengate.files import Folder, VercelBlob


def play_key(what: str) -> Keypair:
    """A key for play money, the same after every restart on the same host. A real shop
    makes real keys and keeps them secret. This one can at worst confirm a delivery."""
    here = os.environ.get("VERCEL_PROJECT_ID", "my own computer")
    return Keypair.from_raw_ed25519_seed(hashlib.sha256(f"lumengate demo {what} {here}".encode()).digest())


FILES = os.environ.get("FILES") or tempfile.mkdtemp(prefix="lumengate-")

gate = Lumengate(
    pay_to=os.environ.get("PAY_TO") or play_key("seller").public_key,
    keeper=os.environ.get("KEEPER") or play_key("keeper").secret,
    name=os.environ.get("SHOP_NAME", "Lumengate"),
    answers=os.environ.get("ANSWERS", ":memory:"),
    origin=os.environ.get("ORIGIN") or
    ("https://" + os.environ["VERCEL_PROJECT_PRODUCTION_URL"] if os.environ.get("VERCEL_PROJECT_PRODUCTION_URL") else None),
    links=True,
    files=VercelBlob(os.environ["BLOB_READ_WRITE_TOKEN"]) if os.environ.get("BLOB_READ_WRITE_TOKEN") else Folder(FILES),
    welcome=("Buy notes with nine classmates", "/notes"),
    # Only for a local network. Without them it is Stellar testnet.
    contract=os.environ.get("CONTRACT"),
    rpc=os.environ.get("RPC_URL"),
    friendbot=os.environ.get("FRIENDBOT_URL"),
)


@asynccontextmanager
async def start(app: FastAPI):
    await gate.wake_play_accounts()
    await accept_dollars()
    yield


async def accept_dollars() -> None:
    """The play seller says once that it accepts USDC. A real seller does this in a wallet."""
    if os.environ.get("PAY_TO"):
        return
    try:
        await gate.chain.trust(play_key("seller"), USDC_TESTNET)
    except Exception:  # a network without ordinary assets, such as the one for tests
        logging.getLogger("lumengate").warning("the play seller could not accept USDC here")


app = FastAPI(title="Lumengate demo shop", lifespan=start)
gate.init_app(app)


NOTES = (Path(__file__).parent / "notes.txt").read_text()


@app.get("/notes/computer-networks")
@gate.share("30", title="Exam notes: computer networks in one page", goal=10,
            preview="The five layers. TCP against UDP. Subnets with a worked example. What happens when you open a web page. "
                    "The numbers that exams ask for.")
async def notes(room: str = ""):
    """Sold with a goal: 30 in total, from ten classmates. Nobody pays before ten are in."""
    return Response(NOTES, media_type="text/plain; charset=utf-8")


@app.get("/report/paid-apis-on-stellar")
@gate.share("10", floor="1", title="Paid APIs on Stellar: who does what")
async def report(room: str = ""):
    """What nine projects around paid APIs and group purchases do."""
    return json.loads((Path(__file__).parent / "report.json").read_text("utf-8"))


@app.get("/checksum")
@gate.share("0.5", floor="0.5", title="A checksum, at a fixed price", shop=False)
def checksum(text: str = "hello"):
    return {"text": text, "sha256": hashlib.sha256(text.encode()).hexdigest()}


@app.get("/report/in-dollars")
@gate.share("2", floor="0.2", title="The same report, priced in dollars (test USDC)", asset=USDC_TESTNET)
async def report_in_dollars():
    """Priced in Circle's USDC on testnet. A test wallet buys its test dollars with test XLM first."""
    await accept_dollars()
    return json.loads((Path(__file__).parent / "report.json").read_text("utf-8"))


@app.get("/xlm-price")
@gate.share("1", floor="0.1", title="XLM price, last full hour", every=3600, shop=False)
async def xlm_price(edition: int = 0):
    """Live data, a new edition every hour. A route that takes `edition` is told which one it makes.

    The numbers of a finished hour never change. So a shop that has lost its memory makes
    the same copy again, and every buyer can still check it against the ledger."""
    end = edition * 3600
    await asyncio.sleep(max(0.0, min(end + 20 - time.time(), 25)))  # the last trades take a moment to be counted
    try:
        async with httpx.AsyncClient(timeout=10) as net:
            found = (await net.get("https://horizon.stellar.org/trade_aggregations", params={
                "base_asset_type": "native", "counter_asset_type": "credit_alphanum4", "counter_asset_code": "USDC",
                "counter_asset_issuer": "GA5ZSEJYB37JRC5AVCIA5MOP4RHTM335X2KGX3IHOJAPP5RE34K4KZVN",
                "resolution": 3_600_000, "start_time": (end - 3600) * 1000, "end_time": end * 1000})).raise_for_status().json()
        hour = found["_embedded"]["records"][0]
    except (httpx.HTTPError, LookupError, ValueError) as exc:
        raise HTTPException(503, "The price source did not answer. You have not lost anything: ask again.") from exc
    return {
        "hour_from": datetime.fromtimestamp(end - 3600, timezone.utc).strftime("%d %B %Y, %H:%M UTC"),
        "market": "XLM in USDC, on Stellar's own exchange",
        "prices": {k: hour[k] for k in ("open", "high", "low", "close")},
        "trades": int(hour["trade_count"]), "xlm_traded": hour["base_volume"],
    }


@app.get("/never")
@gate.share("10", floor="1", title="A seller who never delivers", deliver_within=45)
async def never():
    raise HTTPException(500, "This seller takes your money and has nothing for you.")


@app.get("/new", include_in_schema=False)
def new_room():
    """The same report as a new item, so that you can be the first buyer."""
    return RedirectResponse(f"/lumengate/live?resource=/report/paid-apis-on-stellar%3Froom%3D{secrets.token_hex(3)}")


@app.get("/notes", include_in_schema=False)
def new_class():
    """The same notes as a new item, so that you can be the first of the ten."""
    return RedirectResponse(f"/notes/computer-networks?room={secrets.token_hex(3)}")


@app.get("/", include_in_schema=False)
def home():
    return RedirectResponse("/lumengate")
