# For AI assistants and for people in a hurry

Lumengate sells a web route at a price that the buyers share. A contract on Stellar pays earlier buyers back as later ones come.

## Run the demo

```bash
pip install -e '.[dev]'
uvicorn examples.shop:app        # then open http://localhost:8000
```

No environment variables are needed and there are no secrets. The shop uses the contract on Stellar testnet whose ID is in
`lumengate/deployments.json`, makes its own play accounts there, and gives every visitor free test money.

Optional variables: `PAY_TO` (the seller's address), `KEEPER` (a secret key that can only confirm deliveries), `ORIGIN` (the
public address of the shop, needed anywhere but on localhost), `ANSWERS` (a file to keep answers in),
`FILES` (a folder for encrypted files) or `BLOB_READ_WRITE_TOKEN` (the same on Vercel).

## Run the tests

```bash
cargo test                                             # the contract: 29 tests, one of them 12,000 random steps
rustup target add wasm32v1-none && stellar contract build
cargo build --manifest-path devnet/Cargo.toml          # a Stellar network in one process, for tests without internet
pytest                                                 # 51 tests: shop, buyer and contract together
```

`python examples/agents_team_up.py` lets five agents buy one report together at the shop that is online.
`python scripts/testnet.py` replays the whole story on the real testnet and writes `docs/TESTNET.md`.
`python scripts/stress.py 40` sends a crowd and writes `docs/STRESS.md`.

## Where things are

| Path | What it is |
|---|---|
| `contracts/share/src/lib.rs` | The contract: `buy`, `claim`, `deliver`, `refund`, `join`, `leave`, `start`, `collect` |
| `contracts/share/src/test.rs`, `stress.rs` | Its tests, and a model that it is compared with after every random step |
| `lumengate/gate.py` | The seller's side: `Lumengate`, `@gate.share(...)`, the pages, selling by link |
| `lumengate/buyer.py` | A buyer for scripts and agents, with limits: `get`, `join`, `money_back` |
| `lumengate/mcp.py` | The same buyer as tools for an assistant |
| `lumengate/chain.py` | Talking to Stellar |
| `lumengate/proof.py` | The signed message that shows who bought (SEP-53) |
| `lumengate/links.py` | A text for sale inside its own encrypted link |
| `lumengate/files.py` | Where encrypted files for sale are kept |
| `lumengate/numbers.py` | Counting what the contract did, from its events |
| `lumengate/web/` | The pages. No build step: plain HTML, CSS and JavaScript |
| `examples/shop.py` | The demo shop that runs at lumengate.vercel.app |
| `tests/test_attacks.py`, `tests/test_hard.py` | Everything that once worked against us |
| `devnet/` | The one-process network for tests |

## Rules of the code

- Amounts are whole stroops (1 unit = 10,000,000). Never floats.
- The contract has no owner and cannot be changed. A change means a new contract and a new ID in `deployments.json`.
- Every bug that is found gets a test that fails first.
- What the README says works has to work on testnet. What does not is listed there under "What it does not do".
