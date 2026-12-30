# Lumengate

**The more people buy it, the less everyone paid.**

Put a price on a web route. The first buyer pays it in full. Everyone who comes later pays less, and most of what they pay goes
back to the people before them, in the same transaction. After ten buyers, all ten have paid the same.

Contract on Stellar testnet: [`CCXBHNNCBLMAPT474XSWTUCW5THRHYJDJNDKOTFAQVB6A4OJYSQRW64W`](https://stellar.expert/explorer/testnet/contract/CCXBHNNCBLMAPT474XSWTUCW5THRHYJDJNDKOTFAQVB6A4OJYSQRW64W) ·
[What happened on testnet, with every transaction](docs/TESTNET.md)

![The big screen: a code to scan, and a coin on its way back to the first buyer](docs/big-screen.png)

```python
from fastapi import FastAPI
from lumengate import Lumengate

app = FastAPI()
gate = Lumengate(pay_to="G...")
gate.init_app(app)

@app.get("/report")
@gate.share("10", floor="1")
async def report():
    return expensive_ai_report()   # runs once, however many people buy it
```

| | Pays | To the seller | Back to earlier buyers | Everyone has now paid |
|---|---|---|---|---|
| Buyer 1 | 10 | 10 | | 10 |
| Buyer 2 | 5.50 | 1 | 4.50 | 5.50 each |
| Buyer 3 | 4 | 1 | 3 | 4 each |
| Buyer 10 | 1.90 | 1 | 0.90 | 1.90 each |

After *n* buyers each has paid `floor + (price - floor) / n`.

## Why

An AI report or a dataset costs a lot to make once and nothing to copy. Today every buyer pays the full price again, and whoever
buys first is a fool for not waiting. Here, waiting saves nothing if others come: the first and the tenth end up with the same
bill. The seller is paid in full by the first sale and earns a little on each later one.

## Try it

```bash
pip install -e '.[dev]'
PAY_TO=G... uvicorn examples.shop:app     # any testnet account
```

Open http://localhost:8000. Press **Buy it with free test money**: no wallet is needed. Then press **Send in 3 test buyers** and
watch your own cost fall. **Big screen** shows the same thing with a code for other people's phones.

To replay the whole story on testnet: `python scripts/testnet.py`

A script or an AI agent buys within limits that the seller cannot move:

```python
buyer = Buyer(secret, max_per_item="10", budget="50")     # from lumengate.buyer
answer = await buyer.get("https://shop.example/report")
```

## How it works

1. An unpaid request gets `402 Payment Required` in the format of x402 version 2, with a scheme of our own, `equal-share`.
2. The buyer calls `buy` on the contract. That one transaction pays the seller, takes a seat, and pays up to eight earlier buyers
   what they are owed. Whatever is left waits in the contract, and anybody can send it to its owner with `claim`.
3. The buyer signs one sentence with the same account. The server asks the contract whether that account has a seat.

**The contract is the database.** The server keeps no list of payments and no key. Lose its disk and every buyer still has what
they bought.

**There is no owner, no admin and no upgrade.** An item is the hash of its terms. A new price is a new item, so nobody can change
the deal for people who already paid.

What the tests check:

- The contract can always pay everyone it owes, over 60 random histories
- A seller who invents early buyers earns less, and a buyer who buys twice pays more
- Two people who buy at the same moment both succeed, at the right prices
- A closed account blocks nobody, and its money waits for it
- A route that crashes costs the buyer nothing more
- A signature for one site is useless on another
- An agent never pays more than the contract asks, whatever the seller says

## Is this new?

We looked on 30 December 2026. Paying early buyers back is an old idea: US patent 6131085 describes a form of it.

| | Sells | The price falls | It closes |
|---|---|---|---|
| [Nestra](https://github.com/jfacundoayala/nestra) | Physical boards | When a full sheet reaches a price step | Yes |
| [SorobanPool](https://github.com/stellar-setts/stellar-setts-sorobanpool-contracts) | Physical goods | In tiers | At a deadline |
| [quorum402](https://github.com/lxfoundry/quorum402) (Hedera) | A web resource | Never, and nothing opens until enough people paid | At a deadline |
| x402 payments on Stellar | API calls | No group price that we found | |
| **Lumengate** | **Any web route** | **With every buyer, also for those who already paid** | **Never** |

## What it does not do

- **You pay before you see it.** The contract splits the money honestly, but it cannot make a seller deliver. After the first sale the
  offer shows the fingerprint of the answer, so later buyers can check that they get the same copy.
- **A buyer can still copy the answer to a friend**, as with anything digital.
- If nobody else comes, the first buyer has paid the full price.
- Ordinary x402 clients cannot pay the `equal-share` scheme. Use `lumengate.buyer` or the page.
- Money that waits in the contract could be taken by an issuer who can claw back its own asset. XLM has no issuer.
- Freighter is built in, but only the test wallet was tried in a real browser.
- Testnet only. Nobody outside has checked this code.

## Run the tests

`devnet/` is a Stellar network in one process. It runs the compiled contract on Stellar's own engine, so the tests need no internet.

```bash
cargo test                                            # 11 contract tests
rustup target add wasm32v1-none && stellar contract build
cargo build --manifest-path devnet/Cargo.toml
pytest                                                # 12 tests of the shop, the buyer and the contract together
```

It does not measure computing cost. That gap let one bug through, which the run on testnet found.

## Where it came from

The idea of a price decorator for FastAPI comes from [AlgoGate](https://github.com/notlevi911/algogate-sdk) (MIT), made for Algorand.
The code here was written new in December 2026 for Stellar Hacks: Full Orbit, with the help of AI. [Third-party work](THIRD_PARTY.md).
