# Stress test on Stellar's test network

Run on 30 December 2026 at 10:20 UTC by [`scripts/stress.py`](../scripts/stress.py) against the contract `CAT32ZNPUDP7BM2UUPHVHPEUND4QW4T7OSYZ2AZPYBYHWF5LSDQQM6J7`.

| What | Result |
|---|---|
| 40 people buy the same thing at the same moment | 40 of 40 got it, in 13 s for all together |
| Payments that had to be tried again because the item changed in that second | 0 |
| What each of them paid in the end | 1.225 XLM, exactly the same for everybody |
| What the seller earned | 49 XLM, exactly 10 + 39 x 1 |
| Buyers still owed money afterwards, all collecting at once | 39, no failures |
| 20 buyers of something that never came | all refunded, in 3 transactions |
| 2,000 requests to the server at once: owners, strangers, nonsense, pages | 3.5 s, no crash, nobody got in without paying |
| Time for one purchase on the network | 3.0 s, slowest 4.1 s |

