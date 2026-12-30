# Stress test on Stellar's test network

Run on 30 December 2026 at 11:20 UTC by [`scripts/stress.py`](../scripts/stress.py) against the contract `CDN6FDDCHSIVXYH2OTIVS4RPKNE47JM4LRHNEQHTXJB5OYMVEBA53LQU`.

| What | Result |
|---|---|
| 40 people buy the same thing at the same moment | 40 of 40 got it, in 10 s for all together |
| Transactions that had to be sent again because the item changed in that second | 15 |
| What each of them paid in the end | 1.225 XLM, exactly the same for everybody |
| What the seller earned | 49 XLM, exactly 10 + 39 x 1 |
| Buyers still owed money afterwards, all collecting at once | 39, no failures |
| 20 people who would each pay 1.50 at most join a group at the same moment | all bought together, for 1.45 each, in 16 s |
| 20 buyers of something that never came | all refunded, in 3 transactions |
| 2,000 requests to the server at once: owners, strangers, nonsense, pages | 6.6 s, no crash, nobody got in without paying |
| Time for one purchase on the network | 3.8 s, slowest 4.3 s |

