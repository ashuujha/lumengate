# Security

**Nobody outside has audited this.** What follows is our own review. Use it with test money.

## Who is trusted with what

| Who | Can | Cannot |
|---|---|---|
| The contract | Hold money and split it by fixed rules | Be changed, paused or emptied. It has no owner |
| The seller | Set the terms before the first sale. Deliver something bad | Change the terms later, or be paid without confirming a delivery, when the terms have a time limit |
| The shop's keeper key | Confirm deliveries, which releases the seller's money | Take money, or send it anywhere but to the seller of the terms |
| The shop's server | Read what it sells, links and files included | Spend a buyer's money, or invent a purchase |
| The page in the browser | See the key of a test wallet or a fingerprint account while it signs | See the key of a wallet such as Varial |
| The file store | Lose a file | Read it. It gets encrypted bytes only |

A buyer trusts the seller for the quality of the thing. The contract proves that something was delivered, and that everybody got the
same, not that it is good.

**The keeper is trusted.** The contract releases the seller's money on the keeper's confirmation (any 32-byte hash), not on the buyer
receiving an answer, and once an item is confirmed there are no more refunds for it. A seller who runs their own keeper could confirm
without delivering; a buyer is protected by refunds only up to that first confirmation. On the hosted shop the shop holds the keeper
key and the file, so for anything sold by link the buyer trusts whoever runs the shop, not the seller alone.

## What we tried

- 29 contract tests, one of which compares 12,000 random steps with a model, to the last stroop (120,000 in a longer run)
- 170 faults put into the contract on purpose. 156 were caught, 9 did not compile, and the README says what the other 5 are
- [tests/test_attacks.py](tests/test_attacks.py) and [tests/test_hard.py](tests/test_hard.py): every attack that once worked, and 3,000 random hostile requests
- [Ten attacks on the real contract](https://lumengate.vercel.app/lumengate/cheat?resource=/report/paid-apis-on-stellar) that anybody can run

## Dependencies, checked on 30 December 2026

- `pip-audit`: nothing known.
- `cargo audit`: one, RUSTSEC-2026-0387 (timing in `crypto-bigint` 0.5.5). It comes with Stellar's own host library, which we use for
  tests and the local network. `cargo tree --target wasm32v1-none` shows that it is not in the contract. Also two notices that
  `chrono` and `paste` are no longer maintained, from the same place or used only while building.

## Where an auditor should look first

1. `start` in `contracts/share/src/lib.rs`: it buys for up to 20 people in one step.
2. Rounding: each share is rounded up, so that the contract can always pay what it owes. Look for a way to make it owe more.
3. `refund` and `deliver` at the exact second when the time runs out.
4. Tokens that are not ordinary Stellar assets. One that takes a fee on transfers would leave the contract short in that token.
5. Entries that fall asleep after about two months without use, and what happens when they are woken.

## Before real money

An outside audit, a keeper key in a proper secret store, a limit on uploads that holds across servers, and a check of files for malware.

## Reporting

Open an issue, or for something serious use "Report a vulnerability" on the repository's Security tab.
