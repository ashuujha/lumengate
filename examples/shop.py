"""A shop with two things in it.

    PAY_TO=G... uvicorn examples.shop:app
"""
import hashlib
import json
import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import RedirectResponse

from lumengate import Lumengate

gate = Lumengate(
    pay_to=os.environ["PAY_TO"],
    name=os.environ.get("SHOP_NAME", "Lumengate demo shop"),
    answers=os.environ.get("ANSWERS", ":memory:"),
    origin=os.environ.get("ORIGIN"),
    # Only for a local network. Without them it is Stellar testnet.
    contract=os.environ.get("CONTRACT"),
    rpc=os.environ.get("RPC_URL"),
    friendbot=os.environ.get("FRIENDBOT_URL"),
)
app = FastAPI(title="Lumengate demo shop")
gate.init_app(app)


@app.get("/report/paid-apis-on-stellar")
@gate.share("10", floor="1", title="Who charges for what on Stellar")
async def report():
    """What nine projects around paid APIs and group purchases do."""
    return json.loads((Path(__file__).parent / "report.json").read_text("utf-8"))


@app.get("/checksum")
@gate.share("0.5", floor="0.5", title="A checksum, at a fixed price")
def checksum(text: str = "hello"):
    return {"text": text, "sha256": hashlib.sha256(text.encode()).hexdigest()}


@app.get("/", include_in_schema=False)
def home():
    return RedirectResponse("/lumengate")
