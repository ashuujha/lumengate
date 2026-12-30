"""Five AI agents want the same report. None of them may pay more than 3. So they buy it together.

    python examples/agents_team_up.py                       # against the demo shop at lumengate.vercel.app
    python examples/agents_team_up.py http://localhost:8000/report/paid-apis-on-stellar

Each agent is a `lumengate.buyer.Buyer` with a limit that the seller cannot move. Each locks
its 3 in the contract. When the fifth is in, the contract buys for all of them in one step,
and each ends up paying 2.80. If fewer than five had come, every one would have taken its money back.

This runs on Stellar's test network with free test money.
"""
import asyncio
import os
import secrets
import sys

import httpx
from stellar_sdk import Keypair

from lumengate.buyer import Buyer
from lumengate.chain import NETWORKS
from lumengate.money import from_stroops

SHOP = "https://lumengate.vercel.app/report/paid-apis-on-stellar"
FRIENDBOT = os.environ.get("FRIENDBOT_URL") or NETWORKS["testnet"]["friendbot"]  # set these three for a network of your own


async def agent(name: str, url: str, net: httpx.AsyncClient) -> None:
    pair = Keypair.random()
    for _ in range(5):
        if (await net.get(FRIENDBOT, params={"addr": pair.public_key})).is_success:
            break
        await asyncio.sleep(3)
    me = Buyer(pair.secret, max_per_item="3", budget="3", contract=os.environ.get("CONTRACT"), rpc=os.environ.get("RPC_URL"))
    print(f"{name}: I may spend 3 XLM. The price for one buyer is {(await me.look(url))['price_now']}. I join a group.")
    answer = await me.join(url, at_most="3", patience=300)
    back = await me.money_back()
    print(f"{name}: got it ({len(answer.content)} bytes). Locked 3, {from_stroops(back)} came back, "
          f"so it cost me {from_stroops(await me.really_spent())}.")


async def main() -> None:
    # A room of its own, so that every run starts with nobody having bought it.
    url = (sys.argv[1] if len(sys.argv) > 1 else SHOP) + "?room=agents-" + secrets.token_hex(3)
    print("They want", url)
    async with httpx.AsyncClient(timeout=30) as net:
        await asyncio.gather(*(agent(f"Agent {i}", url, net) for i in range(1, 6)))


if __name__ == "__main__":
    asyncio.run(main())
