"""Lets Claude, or any assistant that speaks MCP, buy with a limit.

    LUMENGATE_SECRET=S... LUMENGATE_BUDGET=20 python -m lumengate.mcp

The assistant can look at prices, buy, and see what everything has cost by now. The
limits come from the environment, so nothing the assistant reads can raise them.
"""
from __future__ import annotations

import os

from mcp.server.mcpserver import MCPServer

from .buyer import Buyer, StillWaiting
from .errors import LumengateError
from .money import from_stroops


def build(buyer: Buyer) -> MCPServer:
    server = MCPServer("lumengate")

    @server.tool()
    async def look(url: str) -> dict:
        """See what a page costs right now, how many people have bought it, and how many
        are waiting to buy it together. Buys nothing."""
        try:
            return await buyer.look(url)
        except LumengateError as exc:
            return {"error": str(exc)}

    @server.tool()
    async def buy(url: str) -> dict:
        """Buy a page and return it. Pages bought before are returned for nothing.
        The price falls for every buyer each time somebody else buys the same page."""
        return await pay(buyer.get(url))

    @server.tool()
    async def join(url: str, at_most: str, seconds: int = 30) -> dict:
        """Buy a page together with others, for `at_most` or less. The money is locked until
        enough people are in. If that takes longer than `seconds`, this says that it is still
        waiting: call it again later to see, or money_back to give up and unlock the money."""
        return await pay(buyer.join(url, at_most, patience=min(max(seconds, 1), 50), stay=True))

    async def pay(purchase) -> dict:
        before = buyer.spent
        try:
            response = await purchase
        except StillWaiting as exc:
            return {"waiting": True, "people_in": exc.here, "people_needed": exc.needed,
                    "locked": from_stroops(sum(buyer.waiting.values())),
                    "note": "Not bought yet. Call join again later, or money_back to give up."}
        except LumengateError as exc:
            return {"error": str(exc), "paid": from_stroops(buyer.spent - before)}
        said = {"status": response.status_code, "paid": from_stroops(buyer.spent - before), "content": response.text}
        if not response.is_success and buyer.spent > before:
            said["note"] = "Paid, but the seller has not delivered. Ask again later, or use money_back after the time is over."
        return said

    @server.tool()
    async def money_back() -> dict:
        """Collect refunds from sellers who did not deliver, what later buyers paid back, and
        the money that is locked for groups which have not come together."""
        return {"came_back": from_stroops(await buyer.money_back())}

    @server.tool()
    async def spent() -> dict:
        """What was paid in total, and what it has really cost after the money that came back."""
        locked = sum(buyer.waiting.values())
        return {"paid": from_stroops(buyer.spent - locked), "cost_by_now": from_stroops(await buyer.really_spent()),
                "budget": from_stroops(buyer.budget),
                "locked_for_groups": from_stroops(sum(buyer.waiting.values()))}

    return server


if __name__ == "__main__":
    build(Buyer(
        os.environ["LUMENGATE_SECRET"],
        max_per_item=os.environ.get("LUMENGATE_MAX", "10"),
        budget=os.environ.get("LUMENGATE_BUDGET", "20"),
        network=os.environ.get("LUMENGATE_NETWORK", "testnet"),
        local=os.environ.get("LUMENGATE_LOCAL") == "1",
    )).run()
