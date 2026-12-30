"""The demo shop.

    uvicorn examples.shop:app

Set PAY_TO and KEEPER to use accounts of your own.
"""
import hashlib
import json
import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import RedirectResponse
from stellar_sdk import Keypair

from lumengate import Lumengate


def play_key(what: str) -> Keypair:
    """A key for play money, the same after every restart on the same host. A real shop
    makes real keys and keeps them secret. This one can at worst confirm a delivery."""
    here = os.environ.get("VERCEL_PROJECT_ID", "my own computer")
    return Keypair.from_raw_ed25519_seed(hashlib.sha256(f"lumengate demo {what} {here}".encode()).digest())


gate = Lumengate(
    pay_to=os.environ.get("PAY_TO") or play_key("seller").public_key,
    keeper=os.environ.get("KEEPER") or play_key("keeper").secret,
    name=os.environ.get("SHOP_NAME", "Lumengate"),
    answers=os.environ.get("ANSWERS", ":memory:"),
    origin=os.environ.get("ORIGIN") or
    ("https://" + os.environ["VERCEL_PROJECT_PRODUCTION_URL"] if os.environ.get("VERCEL_PROJECT_PRODUCTION_URL") else None),
    links=True,
    welcome=("Try the live demo", "/new"),
    # Only for a local network. Without them it is Stellar testnet.
    contract=os.environ.get("CONTRACT"),
    rpc=os.environ.get("RPC_URL"),
    friendbot=os.environ.get("FRIENDBOT_URL"),
)


@asynccontextmanager
async def start(app: FastAPI):
    await gate.wake_play_accounts()
    yield


app = FastAPI(title="Lumengate demo shop", lifespan=start)
gate.init_app(app)


@app.get("/report/paid-apis-on-stellar")
@gate.share("10", floor="1", title="Paid APIs on Stellar: who does what")
async def report(room: str = ""):
    """What nine projects around paid APIs and group purchases do."""
    return json.loads((Path(__file__).parent / "report.json").read_text("utf-8"))


@app.get("/checksum")
@gate.share("0.5", floor="0.5", title="A checksum, at a fixed price")
def checksum(text: str = "hello"):
    return {"text": text, "sha256": hashlib.sha256(text.encode()).hexdigest()}


@app.get("/network-fees")
@gate.share("1", floor="0.1", title="Stellar network fees, this hour", every=3600)
async def network_fees():
    """Live data: what transactions really pay now. A new edition every hour."""
    fees = await gate.chain.call("getFeeStats", {})
    return {"at_ledger": fees["latestLedger"], "contract_calls": fees["sorobanInclusionFee"], "payments": fees["inclusionFee"]}


@app.get("/never")
@gate.share("10", floor="1", title="A seller who never delivers", deliver_within=45)
async def never():
    raise HTTPException(500, "This seller takes your money and has nothing for you.")


@app.get("/new", include_in_schema=False)
def new_room():
    """The same report as a new item, so that you can be the first buyer."""
    return RedirectResponse(f"/lumengate/live?resource=/report/paid-apis-on-stellar%3Froom%3D{secrets.token_hex(3)}")


@app.get("/", include_in_schema=False)
def home():
    return RedirectResponse("/lumengate")
