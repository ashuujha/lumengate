# Lumengate

**The more people buy it, the less everyone paid.**

Put a price on a web route. The first buyer pays it in full. Everyone who comes later pays less, and most of what they pay goes
back to the people before them, in the same transaction. After ten buyers, all ten have paid the same.

**[Open the live demo](https://lumengate.vercel.app)** · no wallet, free test money

Contract on Stellar testnet: [`CAT32ZNPUDP7BM2UUPHVHPEUND4QW4T7OSYZ2AZPYBYHWF5LSDQQM6J7`](https://stellar.expert/explorer/testnet/contract/CAT32ZNPUDP7BM2UUPHVHPEUND4QW4T7OSYZ2AZPYBYHWF5LSDQQM6J7) ·
[What happened on testnet, with every transaction](docs/TESTNET.md)

![The live view: what each buyer paid, how much of it came back, and a code to scan](docs/live.png)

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

## Judge it in one minute

Everything below is a real transaction on testnet.

| Open | You see |
|---|---|
| [A fresh report](https://lumengate.vercel.app/new), then **Play the demo** | Seven people buy it, two of them at the same moment. The first one falls from 10 to 2.29 |
| Scan the code there with your phone and buy it | Then let somebody else buy, and your phone tells you what came back |
| [A seller who never delivers](https://lumengate.vercel.app/never) | You pay 10. Nothing comes. After 45 seconds you take everything back |
| [Security test](https://lumengate.vercel.app/lumengate/cheat?resource=/report/paid-apis-on-stellar) | Eight attacks on the contract, and what stopped each one |

## Try it on your computer

```bash
pip install -e '.[dev]'
uvicorn examples.shop:app
```

Open http://localhost:8000. Press **Buy it with free test money**: no wallet is needed. Then press **Send in 3 test buyers** and
watch your own cost fall. **Big screen** shows the same thing with a code for other people's phones.

To replay the whole story on testnet: `python scripts/testnet.py`

A script or an AI agent buys within limits that the seller cannot move:

```python
buyer = Buyer(secret, max_per_item="10", budget="50")     # from lumengate.buyer
answer = await buyer.get("https://shop.example/report")
answer = await buyer.get_when(url, at_most="3", patience=3600)   # waits until the price has fallen
```

Claude and other assistants can do the same through MCP: `LUMENGATE_SECRET=S... python -m lumengate.mcp`

## How it works

1. An unpaid request gets `402 Payment Required` in the format of x402 version 2, with a scheme of our own, `equal-share`.
2. The buyer calls `buy` on the contract. That one transaction pays the seller, takes a seat, and pays up to eight earlier buyers
   what they are owed. Whatever is left waits in the contract, and anybody can send it to its owner with `claim`.
3. The buyer signs one sentence with the same account. The server asks the contract whether that account has a seat.

**No answer, no money.** Give the shop a `keeper` key and the contract holds the seller's money until the shop has put the SHA-256 of
the answer on the ledger. If that does not happen in time, anybody can start the refunds and every buyer gets back everything they
are down. The keeper key can confirm a delivery and nothing else.

**The contract is the database.** The server keeps no list of payments and no key. Lose its disk and every buyer still has what
they bought.

**There is no owner, no admin and no upgrade.** An item is the hash of its terms. A new price is a new item, so nobody can change
the deal for people who already paid.

What the tests check:

- The contract can always pay everyone it owes, over 60 random histories
- A seller who invents early buyers earns less, and a buyer who buys twice pays more
- Two people who buy at the same moment both succeed, at the right prices
- A closed account blocks nobody, and its money waits for it
- A route that crashes costs the buyer nothing more, and one that never answers costs nothing at all
- Refunds and claims in any order never pay out more than came in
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

- **The contract knows that something was delivered, not that it is good.** A seller can deliver rubbish on time and be paid. The
  fingerprint on the ledger is the same for everybody, so it can be proved what was sold.
- **A buyer can still copy the answer to a friend**, as with anything digital.
- If nobody else comes, the first buyer has paid the full price.
- Ordinary x402 clients cannot pay the `equal-share` scheme. Use `lumengate.buyer` or the page.
- Money that waits in the contract could be taken by an issuer who can claw back its own asset. XLM has no issuer.
- Freighter is built in, but only the test wallet was tried in a real browser.
- Testnet only. Nobody outside has checked this code.

## Run the tests

`devnet/` is a Stellar network in one process. It runs the compiled contract on Stellar's own engine, so the tests need no internet.

```bash
cargo test                                            # 19 contract tests
rustup target add wasm32v1-none && stellar contract build
cargo build --manifest-path devnet/Cargo.toml
pytest                                                # 17 tests of the shop, the buyer and the contract together
```

We also broke the contract on purpose in 125 ways with `cargo mutants`. The tests caught 115 and 6 did not compile. Of the 4 that got
through, 3 change nothing that matters (such as sending a payment of zero) and 1 changes how long entries stay awake.

GitHub also [checks](.github/workflows/verify.yml) that the contract on testnet is built from this code.

The local network does not measure computing cost. That gap let one bug through, which the run on testnet found.

## Where it came from

The idea of a price decorator for FastAPI comes from [AlgoGate](https://github.com/notlevi911/algogate-sdk) (MIT), made for Algorand.
The code here was written new in December 2026 for Stellar Hacks: Full Orbit, with the help of AI. [Third-party work](THIRD_PARTY.md).
