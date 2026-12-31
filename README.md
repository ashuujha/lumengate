# Lumengate

**The more people buy it, the less everyone paid.**

Put a price on a web route. The first buyer pays it in full. Everyone who comes later pays less, and most of what they pay goes
back to the people before them, in the same transaction. After ten buyers, all ten have paid the same.

**[Open the live demo](https://lumengate.vercel.app)** · no wallet, free test money

**Who it is for.** People who sell something that a whole group wants: a student with good exam notes and a class of sixty, a
researcher with a report, a developer with a costly API answer. And the group that wants it: they share one price instead of each
paying all of it, or one paying and the rest copying. Nobody outside has used it yet. Everything here runs on test money.

Contract on Stellar testnet: [`CDN6FDDCHSIVXYH2OTIVS4RPKNE47JM4LRHNEQHTXJB5OYMVEBA53LQU`](https://stellar.expert/explorer/testnet/contract/CDN6FDDCHSIVXYH2OTIVS4RPKNE47JM4LRHNEQHTXJB5OYMVEBA53LQU) ·
[What happened on testnet, with every transaction](docs/TESTNET.md)

Three of them: [the first buyer pays 10](https://stellar.expert/explorer/testnet/tx/e376f66aa657f59b194c539e9cb7bcd247280c3f42f634106fd4e4b34dbb8977) ·
[the second pays 5.5, and 4.5 goes back to the first](https://stellar.expert/explorer/testnet/tx/c5e0a3c2c1df50d1de135cf1faca8ae1723c355c9c1bce9bcd65343bdad31e73) ·
[a seller did not deliver, and one transaction refunded both buyers](https://stellar.expert/explorer/testnet/tx/91752590e0ce36f39277c5167768771025e613ebc30829b8ded47780d152a11c)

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

[Watch the demo](docs/demo.mp4) (2:55, the voice is a computer's). Every payment in it is a real one on testnet.

## How this is judged

| Criterion | Where the proof is |
|---|---|
| **Working product** | A [live site](https://lumengate.vercel.app) where anyone buys with free test money, and [every contract event counted from the ledger](https://lumengate.vercel.app/lumengate#numbers), each line linking to its transaction. `pytest` runs 53 tests of the shop, the buyer and the contract together on a real one-process Stellar network. |
| **Innovation** | A web route that opens for the first buyer and gets cheaper for everyone who already paid, with no deadline and a contract that has no owner. The nearest prior work is in [Is this new?](#is-this-new) below; we found no working project with the same combination. |
| **Market fit** | One shared price for a report, dataset or notes a whole class or team wants, priced in XLM or USDC. Honest about demand: no outside users yet, and [What it does not do](#what-it-does-not-do) lists where it fits and where it does not. |
| **Code quality** | 29 contract tests incl. a 12,000-step model check to the last stroop and 170 injected faults (156 caught); every past attack kept as a [test](tests/test_attacks.py); [SECURITY.md](SECURITY.md); and GitHub [checks the deployed contract is built from this code](.github/workflows/verify.yml). |

## Why

A good report can cost thousands, and [people who cannot justify that alone go looking for a way
around it](https://www.searchfunder.com/post/access-to-industry-reports-other-than-ibisworld). Making it costs the seller once.
Copying it costs nothing. Yet every buyer pays the full price again, and whoever buys first pays the most.

Lumengate removes both problems:

- **Going first costs nothing extra if others follow.** The first and the tenth buyer end up with the same bill.
- **Nobody has to go first.** Join a group: lock the most you would pay. The contract buys for everybody as soon as enough people
  are in for nobody to pay more than their limit. Leave whenever you like.

It is for things that several people want and that are worth a few dollars or more: research, datasets, study notes, expensive AI
reports. It is not for calls that cost a fraction of a cent. There a shared price saves less than the network fee.

## Judge it in one minute

Everything below is a real transaction on testnet.

| Open | You see |
|---|---|
| [A fresh report](https://lumengate.vercel.app/new), then **Play the demo** | Seven people buy it, two of them at the same moment. The first one falls from 10 to 2.29 |
| Scan the code there with your phone and buy it | Then let somebody else buy, and your phone tells you what came back |
| [A seller who never delivers](https://lumengate.vercel.app/never) | You pay 10. Nothing comes. After 45 seconds you take everything back |
| [The same report as a group](https://lumengate.vercel.app/report/paid-apis-on-stellar?room=group), then type 3 and **Join a group** | It waits for five people. Send in test people, and all five get it for 2.80 at once |
| [Exam notes with a goal](https://lumengate.vercel.app/notes), then **Join** and send in test people | The seller wants 30 from ten classmates. Nobody pays until ten are in. Then all get it for 3 |
| [A report priced in dollars](https://lumengate.vercel.app/report/in-dollars) | 2 USDC, Circle's test USDC. Your test wallet buys its test dollars with test XLM by itself, then pays |
| [Sell something](https://lumengate.vercel.app/lumengate/sell) | Choose a PDF or paste a text, get a payment link. No code |
| Any item, then **Pay with fingerprint or face** | A Stellar account from a passkey. No wallet, no seed phrase |
| [Count it yourself](https://lumengate.vercel.app/lumengate#numbers) | What the contract has done, read from its events, with a link to each of the latest transactions |
| [Security test](https://lumengate.vercel.app/lumengate/cheat?resource=/report/paid-apis-on-stellar) | Ten attacks on the contract, and what stopped each one |

## How to run

Python 3.11 or later. No keys, no accounts and no environment variables are needed: the demo shop makes play accounts on testnet.

```bash
pip install -e '.[dev]'
uvicorn examples.shop:app
```

[AGENTS.md](AGENTS.md) has the same for an AI assistant, with the layout of the code. To sell to accounts of your own, set
`PAY_TO` (an address) and `KEEPER` (a secret key that can only confirm deliveries). Neither is in this repository.

Open http://localhost:8000 and buy something **with free test money**: no wallet is needed. Then press **Send in 3 test buyers** and
watch your own cost fall. **Live view** shows the same thing with a code for other people's phones.

To replay the whole story on testnet: `python scripts/testnet.py`

A script or an AI agent buys within limits that the seller cannot move:

```python
buyer = Buyer(secret, max_per_item="10", budget="50")     # from lumengate.buyer
answer = await buyer.get("https://shop.example/report")
answer = await buyer.get_when(url, at_most="3", patience=3600)   # waits until the price has fallen
answer = await buyer.join(url, at_most="3", patience=3600)       # buys together with others, or not at all
await buyer.money_back()                                         # refunds, and what later buyers paid back
```

**Agents that team up.** Five agents want the same report and none may pay more than 3. Each locks its 3, the contract buys for
all five when the fifth is in, and each has paid 2.80. With fewer than five, everyone takes the money back.

```bash
python examples/agents_team_up.py      # five agents, the demo shop that is online, test money
```

It refuses sellers who promise no refund, and it compares what it got with the fingerprint that the seller put on the ledger.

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

**A seller with a goal.** `@gate.share("300", goal=10)` says "30 each, once 10 are in", and the page offers the group first.
The seller gets the 300 when the tenth joins, and nobody pays before that. `preview="..."` shows a free sample to everybody.

**Prices in dollars.** `@gate.share("2", asset=USDC_TESTNET)` prices one item in USDC, or `Lumengate(asset=...)` the whole shop.
The contract takes any Stellar asset. The seller's account has to accept the asset first.

**Answers that get old.** `@gate.share("1", every=3600)` sells a new edition every hour, each with its own buyers.

**Selling without code.** `Lumengate(..., links=True)` adds a page where anybody can sell a text. The link holds the text, encrypted
with a key of the shop, so the shop stores nothing. The money goes to the author's account.

**Paying with a fingerprint.** A passkey gives the same secret each time a finger, a face or a PIN opens it (WebAuthn PRF). The
page makes an ordinary Stellar key from it, in memory only. No new contract and no fee service are needed, and devices that share
passkeys share the account. A passkey belongs to one site, so each shop gives a buyer another account.

**Selling a PDF.** `Lumengate(links=True, files=Folder("sold"))` or `files=VercelBlob(token)`. The file is encrypted before it is
stored, and only the sale link leads to it. PDF, PNG and JPG, up to 4 MB. The page shows the file's type, size and SHA-256 before
anybody pays. They are part of the link, and so of the item's name in the contract: another file would be another item. The shop
does not deliver a file that no longer matches, and the buyer's browser compares it again.

**Filling a group.** Whoever waits in a group sees how many people are missing and can send them the link from there.

**Numbers from the ledger.** `/lumengate/numbers` counts the contract's events. The shop keeps no count of its own.

**There is no owner, no admin and no upgrade.** An item is the hash of its terms. A new price is a new item, so nobody can change
the deal for people who already paid.

What the tests check:

- After each of 12,000 random steps through every function, the contract holds exactly what it owes, to the last stroop.
  We also ran 120,000 once: `LUMENGATE_SEEDS=400 cargo test --release twelve`
- A group never buys while anybody in it would pay more than their limit, and small pledges cannot block it
- A seller who invents early buyers earns less, and a buyer who buys twice pays more
- Two people who buy at the same moment both succeed, at the right prices
- A closed account blocks nobody, and its money waits for it
- A route that crashes costs the buyer nothing more, and one that never answers costs nothing at all
- Refunds and claims in any order never pay out more than came in
- A signature for one site is useless on another
- An agent never pays more than the contract asks, whatever the seller says

### What we found when we attacked it ourselves

All of these worked once. Each is now a [test](tests/test_attacks.py).

| The attack | Now |
|---|---|
| Pay the contract, never open the answer, take the refund. The item was closed to everybody else, for free | The next visitor's request delivers it, or refunds it and sells it again |
| Get a signature on another site, then send it here with a false `Host` header | A shop has to know its own address |
| Change the answer after the first sale | Buyers compare it with the ledger. The page asks the contract, not the seller |
| Read in the shop's list what other people had looked up | The list shows only what the seller put there |
| Send an AI assistant to an address inside the home network | Public addresses only |
| Put the payment page inside another site | Blocked by the page's security policy |

A second round, against the parts around the contract:

| What went wrong | Now |
|---|---|
| A route that asks FastAPI for the request crashed after the buyer had paid | It works, and there is a test with such a route |
| An agent that was stopped while waiting for a group forgot the money it had locked | It finds its place again, and `money_back()` unlocks it |
| A payment that the network refused still used up the agent's budget | Only payments that may have happened count |
| A group limit that 20 waiting people could never reach locked money for nothing | Refused, on the page and in the agent |
| Two copies of the shop used the keeper's account in the same second, and one delivery failed | They look again and try again |
| A shop that had restarted made a new copy of live data, and buyers were told it was not the copy others got | The demo sells an hour that is over, which cannot change. See the limits below |
| A link with a very long text broke the code to scan and made headers too big for some proxies | Links have a longest size, and long ones are shared as text |

Then 3,000 requests made at random, with broken signatures, strange addresses and 50,000 characters of nonsense: no crash, and
nothing came out unpaid.

We also found that `?utm_source=x` made a new item at the full price. Parameters that the route does not know no longer count,
and of a parameter given twice only the last one does, as for the route itself.

## Is this new?

Group buying is old, and so is paying early buyers back: [US patent 6131085](https://patents.google.com/patent/US6131085) from 2000 and a 2014 paper,
[Merchant Sharing Theory](https://arxiv.org/pdf/1405.2051), both describe it for digital goods. Others already sell files to a group with refunds, at a
fixed price with a deadline. Lumengate puts the two together: a group buys at once, the price keeps falling afterwards for everyone who
already paid, nothing closes, and the contract has no owner. We looked on 30 December 2026 and found no other working version of that
combination.

| | Sells | The price falls | It closes |
|---|---|---|---|
| [OnlyIf](https://github.com/bardhojorgo22-beep/onlyif) | A shared bill, such as a lift repair | While people join. More people, and some pay less | When it is settled, or at a deadline |
| [Nestra](https://github.com/jfacundoayala/nestra) | Physical boards | When a full sheet reaches a price step | Yes |
| [SorobanPool](https://github.com/stellar-setts/stellar-setts-sorobanpool-contracts) | Physical goods | In tiers | At a deadline |
| [quorum402](https://github.com/lxfoundry/quorum402) (Hedera) | A web resource | Never, and nothing opens until enough people paid | At a deadline |
| x402 payments on Stellar | API calls | No group price that we found | |
| **Lumengate** | **Any web route** | **With every buyer, also for those who already paid** | **Never** |

The libraries it uses are in [THIRD_PARTY.md](THIRD_PARTY.md).

## What it does not do

- **The contract knows that something was delivered, not that it is good.** A seller can deliver rubbish on time and be paid. The
  fingerprint on the ledger is the same for everybody, so it can be proved what was sold.
- **A shop that holds its own keeper key can confirm a delivery without delivering.** The contract releases the seller's money on the
  keeper's confirmation, not on the buyer receiving anything, and after the first confirmation there are no refunds for that item. On
  the hosted shop the shop, not the seller, holds the key and the file, so the buyer trusts whoever runs the shop. Refunds protect a
  buyer only up to that first confirmation.
- **A buyer can get back part of what they paid, never more.** Nobody profits by joining early; the most anyone gains is the same low
  price as everybody else. Every payment buys the thing, and the cost of each buyer is always above zero.
- **A buyer can still copy the answer to a friend**, as with anything digital.
- If nobody else comes, somebody who bought alone has paid the full price. A group simply does not buy.
- The price falls slowly after the first few buyers. Ten thousand buyers never bring it below the floor.
- One person can pose as several buyers. That never pays for them, but the number of buyers is not a number of people.
- Answers are kept by the shop's server: `Lumengate(answers="answers.db")`. A shop without a disk, like our demo, makes them again
  after a restart. If a route gives another answer the second time, buyers are told that it is not the copy others got, so
  such a shop should sell only what comes out the same each time.
- A shop with `links=True` pays the network fee for confirming each stranger's sale. Somebody can make it pay many small fees.
- An assistant is kept away from private addresses by looking up the name first. A name that changes its address between the
  look and the visit gets through.
- An agent's budget counts from when the program starts, not across restarts.
- Ordinary x402 clients cannot pay the `equal-share` scheme. Use `lumengate.buyer` or the page.
- Money that waits in the contract could be taken by an issuer who can claw back its own asset. XLM has no issuer.
- Free test dollars depend on somebody selling test USDC on testnet's exchange. When nobody does, the page says so.
- Selling by link is in XLM only.
- Fingerprint accounts were tested with Chrome's virtual device, not yet on many phones. Where the device cannot do it, the page says
  so. On mainnet somebody would still have to send the account its first XLM. A lost passkey is a lost account.
- The numbers reach back only as far as the network's server remembers, about a week, and include our own tests.
- Files are not scanned. A buyer sees who sells and a free sample, not whether the file is good.
- Varial, the wallet that was called Freighter, is built in with its new SDK. Only the test wallet was tried in a real browser.
- No real users yet. The numbers in this README come from our own tests on testnet.
- Testnet only. Nobody outside has checked this code.

## Run the tests

`devnet/` is a Stellar network in one process. It runs the compiled contract on Stellar's own engine, so the tests need no internet.

```bash
cargo test                                            # 29 contract tests
rustup target add wasm32v1-none && stellar contract build
cargo build --manifest-path devnet/Cargo.toml
pytest                                                # 53 tests of the shop, the buyer and the contract together
```

We also broke the contract on purpose in 170 ways with `cargo mutants`. The tests caught 156 and 9 did not compile. Of the 5 that got
through, 3 change nothing that matters (such as sending a payment of zero) and 2 change how long entries stay awake.

[SECURITY.md](SECURITY.md) has what we assume, what we tried, and what an auditor should look at first.

GitHub also [checks](.github/workflows/verify.yml) that the contract on testnet is built from this code.

[docs/STRESS.md](docs/STRESS.md) has the numbers of a crowd on the real test network: everybody buying in the same second, a group of
20, mass refunds and a flood of requests.

The local network does not measure computing cost. That gap let one bug through, which the run on testnet found.
Testnet found another later: its public server turns requests away when it is busy, and we gave up instead of asking again.
