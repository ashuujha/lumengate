"""Checks the shop that is online, as a stranger would use it: sells a PDF, buys it, compares it.

    python scripts/live.py [https://lumengate.vercel.app]
"""
import asyncio
import secrets
import sys

import httpx
from stellar_sdk import Keypair

from lumengate.buyer import Buyer
from lumengate.chain import NETWORKS

SHOP = sys.argv[1] if len(sys.argv) > 1 else "https://lumengate.vercel.app"


async def main() -> None:
    async with httpx.AsyncClient(timeout=60) as net:
        async def person() -> Keypair:
            pair = Keypair.random()
            for _ in range(6):
                if (await net.get(NETWORKS["testnet"]["friendbot"], params={"addr": pair.public_key})).is_success:
                    return pair
                await asyncio.sleep(3)
            raise SystemExit("no test money today")

        author, reader = await person(), await person()
        for size in (2_000, 3_900_000):
            pdf = b"%PDF-1.7\n" + secrets.token_bytes(size)
            up = await net.post(SHOP + "/lumengate/file", content=pdf)
            assert up.status_code == 200, (up.status_code, up.text[:300])
            made = await net.post(SHOP + "/lumengate/sell", json={
                "title": "A PDF for a test", "text": "", "price": "2", "floor": "1", "pay_to": author.public_key, "file": up.json()["file"]})
            assert made.status_code == 200, made.text[:300]
            got = await Buyer(reader.secret, max_per_item="2", budget="2").get(made.json()["url"])
            assert got.status_code == 200 and got.content == pdf, (got.status_code, len(got.content))
            print(f"sold and bought a PDF of {len(pdf):,} bytes, every byte the same")
        n = (await net.get(SHOP + "/lumengate/numbers")).json()
        print({k: n[k] for k in ("since", "purchases", "buyers", "joined", "paid_back", "refunded")})
        assert n["purchases"] > 0


asyncio.run(main())
