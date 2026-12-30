# What happened on Stellar's test network

Played on 30 December 2026 at 11:07 UTC by [`scripts/testnet.py`](../scripts/testnet.py), with new accounts and test money.

The contract: [`CDN6FDDC...`](https://stellar.expert/explorer/testnet/contract/CDN6FDDCHSIVXYH2OTIVS4RPKNE47JM4LRHNEQHTXJB5OYMVEBA53LQU) `CDN6FDDCHSIVXYH2OTIVS4RPKNE47JM4LRHNEQHTXJB5OYMVEBA53LQU`

One report. The first buyer pays 10 XLM, and the seller gets 1 XLM from every later sale.

| Buyer | Paid | Everybody has now paid | Transaction |
|---|---|---|---|
| 1 | 10 | 10 | [`e376f66a...`](https://stellar.expert/explorer/testnet/tx/e376f66aa657f59b194c539e9cb7bcd247280c3f42f634106fd4e4b34dbb8977) |
| 2 | 5.5 | 5.5 | [`c5e0a3c2...`](https://stellar.expert/explorer/testnet/tx/c5e0a3c2c1df50d1de135cf1faca8ae1723c355c9c1bce9bcd65343bdad31e73) |
| 3 | 4 | 4 | [`87a23dd3...`](https://stellar.expert/explorer/testnet/tx/87a23dd322335f3ce22a3c876f1aae967b36dd58ecf74015254fa1288fbf34c2) |
| 4 | 3.25 | 3.25 | [`5d935406...`](https://stellar.expert/explorer/testnet/tx/5d935406a7ba2d61889541da0a33fc785d31f845c712d1f868d878a08e819a9e) |
| 5 | 2.8 | 2.8 | [`0f8bdb90...`](https://stellar.expert/explorer/testnet/tx/0f8bdb90e907f14731d6dcd7fc1b85ba45b30ca7890829cc8aa6bb1557a9d0f7) |

Each of these is one transaction: it pays, takes a seat, and sends the earlier buyers their money.

Then two people bought at the same moment, both having seen 2.5: [`34fb5fbd...`](https://stellar.expert/explorer/testnet/tx/34fb5fbd4ad8de0c92836044469d7c972b44f0cb217c3890d8c93f135d4c5aa9) and [`cb5507e7...`](https://stellar.expert/explorer/testnet/tx/cb5507e736abacfeacea263896f8dc71ce55454e9cf891e73e4418d466a76159). Both went through, and the one who came second got the difference back.

## In the end

| Buyer | Account | Paid | Got back | Cost |
|---|---|---|---|---|
| 1 | [`GBMXNWBZ...`](https://stellar.expert/explorer/testnet/account/GBMXNWBZ3WZKXOMAWHCS5DCMV4EWUV2U4YQ37KPZMND7SKTILLP4JPUN) | 10 | 7.875 | **2.125** |
| 2 | [`GDD7VEHY...`](https://stellar.expert/explorer/testnet/account/GDD7VEHYGZIXE5UI4EZMFTJH5M44RUCAINHOS6BAQNCD7ZGT35I5P7Q3) | 5.5 | 3.375 | **2.125** |
| 3 | [`GCSAM2KU...`](https://stellar.expert/explorer/testnet/account/GCSAM2KUJ666JAE25HVV73VINL73HGZUJQFJYJUBLHJ775HBU7CCA4HY) | 4 | 1.875 | **2.125** |
| 4 | [`GBXKXHHQ...`](https://stellar.expert/explorer/testnet/account/GBXKXHHQIZH4VVNMLJ6JDTNKFDQMIVTSZDS6IR7OREZ2MG5MZ4A6NWLD) | 3.25 | 1.125 | **2.125** |
| 5 | [`GCCIGDVY...`](https://stellar.expert/explorer/testnet/account/GCCIGDVYSSNYD7S2AGKPBA7WDKWRFCV4FEI45MQBS5NZ33SSKNFYWLQ7) | 2.8 | 0.675 | **2.125** |
| 6 | [`GAP3LYU5...`](https://stellar.expert/explorer/testnet/account/GAP3LYU5DTNSIW275JRZCALM2OE3YIH5ATCWVXVHRFLLUORBDVNPU4EI) | 2.5 | 0.375 | **2.125** |
| 7 | [`GDMVOYBT...`](https://stellar.expert/explorer/testnet/account/GDMVOYBTSFYB7GILUWL6XYYTYUTZTRAN42H62IZKMTHRMNYITVYRANWC) | 2.5 | 0.375 | **2.125** |
| 8 | [`GAMQPDI2...`](https://stellar.expert/explorer/testnet/account/GAMQPDI2BEZK4J2PIBJWS3NJUCIRYBDLEJBKM74EBCHSU5YNREB7L22N) | 2.125 | 0 | **2.125** |

The seller earned 17 XLM: 10 from the first sale and 1 from each of the other 7.

The network charged the last buyer 0.0570042 XLM for the transaction.

## A seller who never delivers

Two people paid for `/never`, 10 and 5.5 XLM. The contract kept the seller's money, because no answer came within 45 seconds. Then
one transaction gave both of them everything back: [`91752590...`](https://stellar.expert/explorer/testnet/tx/91752590e0ce36f39277c5167768771025e613ebc30829b8ded47780d152a11c). All they lost was the network's fee: 0.0901165 XLM for the one
who also started the refunds, and 0.0536071 XLM.

## What was refused

- Buying it a second time: *This account has bought this already.*
- Paying one stroop: *The payment was less than the price.*
- Asking for money without having bought: *This account has not bought this.*
- An agent with a limit of 1 XLM: *2.125 is over the limit for one item*. It refuses by itself, before paying
- A refund while the seller still has time: *There is nothing to refund: it was delivered, or there is still time.*
