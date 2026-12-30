# Stress test on Stellar's test network

Run on 30 December 2026 at 15:39 UTC by [`scripts/stress.py`](../scripts/stress.py) against the contract `CDN6FDDCHSIVXYH2OTIVS4RPKNE47JM4LRHNEQHTXJB5OYMVEBA53LQU`.

| What | Result |
|---|---|
| 40 people buy the same thing at the same moment | 40 of 40 got it, in 12 s for all together |
| Transactions that had to be sent again because the item changed in that second | 0 |
| What each of them paid in the end | 1.225 XLM, exactly the same for everybody |
| What the seller earned | 49 XLM, exactly 10 + 39 x 1 |
| Buyers still owed money afterwards, all collecting at once | 39, no failures |
| Two people buy an item priced at 2 USDC (Circle's test USDC, bought with test XLM on testnet's exchange) | each paid 1.10 USDC, the seller got 2.20 |
| 20 people who would each pay 1.50 at most join a group at the same moment | all bought together, for 1.45 each, in 15 s |
| 20 buyers of something that never came | all refunded, in 3 transactions |
| 2,000 requests to the server at once: owners, strangers, nonsense, pages | 5.3 s, no crash, nobody got in without paying |
| Time for one purchase on the network | 2.1 s, slowest 4.9 s |

