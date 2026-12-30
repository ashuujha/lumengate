"""Talks to the contract through Stellar's RPC."""
from __future__ import annotations

import asyncio
import hashlib
import json
import random
from dataclasses import dataclass
from importlib import resources

import httpx
from stellar_sdk import Account, Address, Keypair, Network, TransactionBuilder, scval, xdr
from stellar_sdk import Asset as StellarAsset

from .errors import ChainDown, LedgerFailure, Refused
from .money import Asset, from_stroops

NETWORKS = {
    "testnet": {
        "id": "stellar:testnet",
        "passphrase": Network.TESTNET_NETWORK_PASSPHRASE,
        "rpc": "https://soroban-testnet.stellar.org",
        "friendbot": "https://friendbot.stellar.org",
        "explorer": "https://stellar.expert/explorer/testnet",
    },
    "mainnet": {
        "id": "stellar:pubnet",
        "passphrase": Network.PUBLIC_NETWORK_PASSPHRASE,
        "rpc": "https://mainnet.sorobanrpc.com",
        "friendbot": None,
        "explorer": "https://stellar.expert/explorer/public",
    },
}

REASONS = {
    1: "The price or the floor makes no sense.",
    2: "This account has bought this already.",
    3: "The payment was less than the price.",
    4: "This account has not bought this.",
    5: "The seller did not deliver in time. Now there are only refunds.",
    6: "There is nothing to refund: it was delivered, or there is still time.",
    7: "There is nothing to deliver: it was delivered already, or nobody has bought it.",
    8: "This account is waiting for this already.",
    9: "This account is not waiting for this.",
    10: "There are not enough people yet.",
    11: "The group is full. Offer more to take a place.",
}


def deployed(network: str) -> str | None:
    """The contract that this version of the package knows about."""
    text = resources.files(__package__).joinpath("deployments.json").read_text("utf-8")
    return json.loads(text).get(network)


@dataclass(frozen=True)
class Terms:
    """What is sold, by whom, for how much. The contract names an item by the hash of this."""
    seller: str
    token: str
    price: int
    floor: int
    resource: bytes
    keeper: str   # the key that confirms delivery
    wait: int     # seconds the seller has to deliver. 0: paid at once, nothing promised

    @staticmethod
    def name(site: str, resource: str) -> bytes:
        return hashlib.sha256(f"{site}\n{resource}".encode()).digest()

    def scval(self) -> xdr.SCVal:
        return scval.to_struct({
            "seller": scval.to_address(self.seller),
            "token": scval.to_address(self.token),
            "price": scval.to_int128(self.price),
            "floor": scval.to_int128(self.floor),
            "resource": scval.to_bytes(self.resource),
            "keeper": scval.to_address(self.keeper),
            "wait": scval.to_uint32(self.wait),
        })

    def as_json(self) -> dict:
        return {"seller": self.seller, "token": self.token, "price": str(self.price),
                "floor": str(self.floor), "resource": self.resource.hex(),
                "keeper": self.keeper, "wait": self.wait}

    @classmethod
    def from_json(cls, d: dict) -> "Terms":
        return cls(str(d["seller"]), str(d["token"]), int(d["price"]), int(d["floor"]),
                   bytes.fromhex(d["resource"]), str(d["keeper"]), int(d["wait"]))


GROUP = 20  # how many can wait for one item at a time, as in the contract


def each(price: int, floor: int, n: int) -> int:
    """What each of n buyers has paid in the end. The same sum as in the contract."""
    return floor + -(-(price - floor) // n)


def people_needed(price: int, floor: int, most: int) -> int:
    """How many have to buy it before nobody pays more than `most`."""
    if most >= price:
        return 1
    if most <= floor:
        raise ValueError("it never gets that cheap")
    return -(-(price - floor) // (most - floor))


def _plain(value):
    if isinstance(value, Address):
        return value.address
    if isinstance(value, list):
        return [_plain(v) for v in value]
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    return value


class Chain:
    def __init__(self, contract: str, passphrase: str, rpc: str, http: httpx.AsyncClient | None = None) -> None:
        self.contract = contract
        self.passphrase = passphrase
        self.rpc = rpc
        self._http = http

    @property
    def http(self) -> httpx.AsyncClient:
        if self._http is None:
            self._http = httpx.AsyncClient(timeout=20)
        return self._http

    # Questions. They cost nothing and need no key.

    async def quote(self, terms: Terms) -> dict:
        return await self._ask("quote", [terms.scval()])

    async def seat(self, terms: Terms, buyer: str) -> dict | None:
        return await self._ask("seat", [terms.scval(), scval.to_address(buyer)])

    async def waiting(self, terms: Terms) -> list[dict]:
        """Everybody who waits for a group, with the most they would pay."""
        return await self._ask("waiting", [terms.scval()])

    async def buyers(self, terms: Terms, most: int = 120) -> list[dict]:
        """Everybody who bought it, newest first."""
        found: list[dict] = []
        while len(found) < most:
            before = scval.to_address(found[-1]["buyer"]) if found else scval.to_void()
            page = await self._ask("buyers", [terms.scval(), before, scval.to_uint32(40)])
            found += page
            if len(page) < 40:
                break
        return found[:most]

    # Payments.

    async def buy(self, who: Keypair, terms: Terms, pay: int, pay_back: list[str]) -> str:
        """Buys, and pays the named earlier buyers in the same transaction. Returns its hash."""
        names = scval.to_vec([scval.to_address(a) for a in pay_back])
        args = [scval.to_address(who.public_key), terms.scval(), scval.to_int128(pay), names]
        for attempt in range(3):
            try:
                return await self._send(who, "buy", args)
            except LedgerFailure:
                # The item changed between simulation and payment, for example because
                # it was delivered in that second. Nothing was paid, so look again.
                if attempt == 2:
                    raise
        raise AssertionError

    async def join(self, who: Keypair, terms: Terms, most: int) -> str:
        """Locks `most` until enough people have joined for nobody to pay more than their limit."""
        return await self._send(who, "join", [scval.to_address(who.public_key), terms.scval(), scval.to_int128(most)])

    async def leave(self, who: Keypair, terms: Terms) -> str:
        """Stops waiting and takes the locked money back."""
        return await self._send(who, "leave", [scval.to_address(who.public_key), terms.scval()])

    async def start(self, payer: Keypair, terms: Terms) -> str:
        """Buys for the whole group once there are enough of them. Anybody can do this."""
        return await self._send(payer, "start", [terms.scval()])

    async def deliver(self, keeper: Keypair, terms: Terms, print_: bytes) -> str:
        """Puts the fingerprint of the answer on the ledger, which releases the seller's money."""
        return await self._send(keeper, "deliver", [terms.scval(), scval.to_bytes(print_)])

    async def refund(self, payer: Keypair, terms: Terms, most: int = 8) -> str:
        """When the seller was too late: everybody gets everything back. Anybody can start it."""
        return await self._send(payer, "refund", [terms.scval(), scval.to_uint32(most)])

    async def claim(self, payer: Keypair, terms: Terms, buyer: str) -> str:
        """Sends a buyer what they are owed. Anybody can do this for anybody."""
        return await self._send(payer, "claim", [terms.scval(), scval.to_address(buyer)])

    # Plumbing.

    async def call(self, method: str, params: dict) -> dict:
        body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        # Public servers turn requests away when they are busy. Asking again is safe for every
        # method we use: a signed transaction can only happen once.
        for attempt in range(5):
            try:
                response = await self.http.post(self.rpc, json=body)
                busy = response.status_code in (429, 502, 503, 504)
                if not busy:
                    response.raise_for_status()
                    answer = response.json()
                    if "result" in answer:
                        return answer["result"]
                    busy = "retry later" in str(answer.get("error"))
            except (httpx.HTTPError, ValueError) as exc:
                raise ChainDown("Stellar could not be reached. Try again in a moment.") from exc
            if not busy:
                raise ChainDown(f"Stellar's server had a problem: {answer.get('error')}")
            await asyncio.sleep((0.4 + random.random()) * 2 ** attempt / 2)
        raise ChainDown("Stellar's server is too busy. Try again in a moment.")

    def _build(self, source: Account, function: str, args: list, fee: int = 100) -> TransactionBuilder:
        return (TransactionBuilder(source, self.passphrase, base_fee=fee)
                .append_invoke_contract_function_op(self.contract, function, args)
                .set_timeout(120))

    async def _simulate(self, source: Account, function: str, args: list) -> dict:
        envelope = self._build(source, function, args).build()
        result = await self.call("simulateTransaction", {"transaction": envelope.to_xdr()})
        if "error" in result:
            raise Refused(_reason(result["error"]))
        return result

    async def _ask(self, function: str, args: list):
        # A question needs some account as its source. It does not have to exist.
        nobody = Account("GAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAWHF", 0)
        result = await self._simulate(nobody, function, args)
        return _plain(scval.to_native(result["results"][0]["xdr"]))

    async def exists(self, address: str) -> bool:
        try:
            return bool(await self._sequence(address))
        except Refused:
            return False

    async def _sequence(self, address: str) -> int:
        key = xdr.LedgerKey(
            xdr.LedgerEntryType.ACCOUNT,
            account=xdr.LedgerKeyAccount(Keypair.from_public_key(address).xdr_account_id()))
        found = (await self.call("getLedgerEntries", {"keys": [key.to_xdr()]})).get("entries") or []
        if not found:
            raise Refused("The paying account does not exist on this network yet.")
        return xdr.LedgerEntryData.from_xdr(found[0]["xdr"]).account.seq_num.sequence_number.int64

    async def _send(self, who: Keypair, function: str, args: list) -> str:
        sequence = await self._sequence(who.public_key)
        simulated = await self._simulate(Account(who.public_key, sequence), function, args)
        data = _with_room(simulated["transactionData"])
        builder = self._build(Account(who.public_key, sequence), function, args,
                              fee=data.resource_fee.int64 + 10_000)
        operation = builder.operations[0]
        operation.auth = [xdr.SorobanAuthorizationEntry.from_xdr(a)
                          for a in simulated["results"][0].get("auth") or []]
        builder.set_soroban_data(data)
        envelope = builder.build()
        envelope.sign(who)
        return await self._submit(envelope)

    async def _submit(self, envelope) -> str:
        name = envelope.hash_hex()
        # Sending the same signed transaction twice is safe: it can only happen once.
        for attempt in range(5):
            sent = await self.call("sendTransaction", {"transaction": envelope.to_xdr()})
            if sent["status"] in ("PENDING", "DUPLICATE"):
                break
            if sent["status"] != "TRY_AGAIN_LATER":
                raise Refused("The network did not take the transaction. Nothing was paid.")
            await asyncio.sleep(1 + attempt)
        for attempt in range(60):
            done = await self.call("getTransaction", {"hash": name})
            if done["status"] == "SUCCESS":
                return name
            if done["status"] == "FAILED":
                raise LedgerFailure("The transaction failed on the ledger. Nothing was paid except the network fee."
                              + (f" ({done['why']})" if "why" in done else ""))
            await asyncio.sleep(min(0.2 * (attempt + 1), 1))
        raise ChainDown(f"No word yet about transaction {name}. It may still go through.")

    # Assets other than XLM. An ordinary account has to say that it accepts one before it can hold it.

    async def trusts(self, address: str, asset: Asset) -> bool:
        line = StellarAsset(asset.code, asset.issuer).to_trust_line_asset_xdr_object()
        key = xdr.LedgerKey(xdr.LedgerEntryType.TRUSTLINE, trust_line=xdr.LedgerKeyTrustLine(
            Keypair.from_public_key(address).xdr_account_id(), line))
        return bool((await self.call("getLedgerEntries", {"keys": [key.to_xdr()]})).get("entries"))

    async def trust(self, who: Keypair, asset: Asset) -> str | None:
        """Lets an account be paid in an asset such as USDC. Does nothing when it already can."""
        if not asset.issuer or await self.trusts(who.public_key, asset):
            return None
        source = Account(who.public_key, await self._sequence(who.public_key))
        envelope = (TransactionBuilder(source, self.passphrase, base_fee=1_000)
                    .append_change_trust_op(StellarAsset(asset.code, asset.issuer)).set_timeout(120).build())
        envelope.sign(who)
        return await self._submit(envelope)

    async def test_dollars(self, who: Keypair, asset: Asset, stroops: int) -> str:
        """Test network only: buys an asset with test XLM on the network's own exchange.
        That is how a test account gets Circle's test USDC without a faucet."""
        source = Account(who.public_key, await self._sequence(who.public_key))
        wanted = StellarAsset(asset.code, asset.issuer)
        envelope = (TransactionBuilder(source, self.passphrase, base_fee=1_000)
                    .append_change_trust_op(wanted)
                    .append_path_payment_strict_receive_op(who.public_key, StellarAsset.native(), from_stroops(stroops * 30),
                                                           wanted, from_stroops(stroops), [])
                    .set_timeout(120).build())
        envelope.sign(who)
        return await self._submit(envelope)


def _with_room(text: str) -> xdr.SorobanTransactionData:
    """Somebody can buy between our simulation and our payment. Then the contract also
    has to send us change, which the simulation did not count. This leaves room for it,
    and for more people in a group."""
    data = xdr.SorobanTransactionData.from_xdr(text)
    r = data.resources
    r.instructions = xdr.Uint32(r.instructions.uint32 * 5 // 4 + 5_000_000)
    r.disk_read_bytes = xdr.Uint32(r.disk_read_bytes.uint32 + 1_000)
    r.write_bytes = xdr.Uint32(r.write_bytes.uint32 + 4_000)
    data.resource_fee = xdr.Int64(data.resource_fee.int64 * 5 // 4 + 150_000)
    return data


def _reason(error: str) -> str:
    for number, text in REASONS.items():
        if f"Error(Contract, #{number})" in error.split("\n")[0]:
            return text
    return "The contract refused: " + error.split("\n")[0][:200]
