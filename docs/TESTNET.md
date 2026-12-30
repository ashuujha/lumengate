# What happened on Stellar's test network

Played on 30 December 2026 at 09:40 UTC by [`scripts/testnet.py`](../scripts/testnet.py), with new accounts and test money.

The contract: [`CC3YYEZ3...`](https://stellar.expert/explorer/testnet/contract/CC3YYEZ3RWYB2RKFJEHFOD526FI52VR2GHH2XB6HUPXWRGVMWL3HTK6U) `CC3YYEZ3RWYB2RKFJEHFOD526FI52VR2GHH2XB6HUPXWRGVMWL3HTK6U`

One report. The first buyer pays 10 XLM, and the seller gets 1 XLM from every later sale.

| Buyer | Paid | Everybody has now paid | Transaction |
|---|---|---|---|
| 1 | 10 | 10 | [`404d3fae...`](https://stellar.expert/explorer/testnet/tx/404d3faed5a9e450dcaf6d13799be7910453131ae1a1854a6a42b9b3da478d87) |
| 2 | 5.5 | 5.5 | [`ea08ccad...`](https://stellar.expert/explorer/testnet/tx/ea08ccad24c0bb1e612ccd0e65f597157e2011f8c8101dc474244a3f3f99be3d) |
| 3 | 4 | 4 | [`003815a5...`](https://stellar.expert/explorer/testnet/tx/003815a5bd73a6e6c9ee26c0355a5df48d1801550818102d1ea6ff2c5dd07034) |
| 4 | 3.25 | 3.25 | [`302eb9c3...`](https://stellar.expert/explorer/testnet/tx/302eb9c30b71a2583406970057dd14f521e5ced35c408ebede24e022bf2ba4b8) |
| 5 | 2.8 | 2.8 | [`fc9085b0...`](https://stellar.expert/explorer/testnet/tx/fc9085b0694a3fc5e548df6462ac0927675e6aa6644fc693736826ebd6e083b6) |

Each of these is one transaction: it pays, takes a seat, and sends the earlier buyers their money.

Then two people bought at the same moment, both having seen 2.5: [`fc4822fd...`](https://stellar.expert/explorer/testnet/tx/fc4822fd212d975e6f7663a3e067dc814656723424d78b1c6f76f52671937a4b) and [`ef8afabe...`](https://stellar.expert/explorer/testnet/tx/ef8afabe6282e79e0757fbd54e18770298fa38d63c49c05810e5505fc976ef81). Both went through, and the one who came second got the difference back.

## In the end

| Buyer | Account | Paid | Got back | Cost |
|---|---|---|---|---|
| 1 | [`GA666EHP...`](https://stellar.expert/explorer/testnet/account/GA666EHPN2G3YUEJPCNIWDWBVYZYPBJPH2YPGCH2QBNEUHR463LC2L6L) | 10 | 7.875 | **2.125** |
| 2 | [`GBWWYEIT...`](https://stellar.expert/explorer/testnet/account/GBWWYEIT2CSJYE3O6IZNS4ONJOVOZS6OUBKPPX67ABNGOUGWFTRSIC5F) | 5.5 | 3.375 | **2.125** |
| 3 | [`GAUDVFKP...`](https://stellar.expert/explorer/testnet/account/GAUDVFKPDU3T6337T3TVCAW6GAEMTXKNPOUQF5VK2S6OV7CM4US7FPLM) | 4 | 1.875 | **2.125** |
| 4 | [`GAMPL5IU...`](https://stellar.expert/explorer/testnet/account/GAMPL5IUHAUAD5VB6NMUUI5EAXTKARQW6KNWKG66AAZR7LTEMPVLGXDU) | 3.25 | 1.125 | **2.125** |
| 5 | [`GCKJC66U...`](https://stellar.expert/explorer/testnet/account/GCKJC66UIQYYBHG6RHZIEQ4CYHGJNDCP57BWLQPJGWGM76PLZNVWOX3H) | 2.8 | 0.675 | **2.125** |
| 6 | [`GDNP3B3U...`](https://stellar.expert/explorer/testnet/account/GDNP3B3UE6MGVVNUGBFJQEFFLMQ3JEHWPFGPSJ4U3DVMTDQK6OYI55VH) | 2.5 | 0.375 | **2.125** |
| 7 | [`GACVRRUO...`](https://stellar.expert/explorer/testnet/account/GACVRRUOJRRRIXF26EI7CEYZWZOKEWYYAPZPAWINI3ZCX6EPDI5ATYHN) | 2.5 | 0.375 | **2.125** |
| 8 | [`GBODD75X...`](https://stellar.expert/explorer/testnet/account/GBODD75XED5B2NMLZAD52YGEGIY6IRB5ZWNQEQI4SVLLN5QL7BAZS32F) | 2.125 | 0 | **2.125** |

The seller earned 17 XLM: 10 from the first sale and 1 from each of the other 7.

The network charged the last buyer 0.0571995 XLM for the transaction.

## A seller who never delivers

Two people paid for `/never`, 10 and 5.5 XLM. The contract kept the seller's money, because no answer came within 45 seconds. Then
one transaction gave both of them everything back: [`286db678...`](https://stellar.expert/explorer/testnet/tx/286db67882a7d0d2b50115d14aab878b0c3692a4421d72b6040925dc48085427). All they lost was the network's fee: 0.0902661 XLM for the one
who also started the refunds, and 0.053802 XLM.

## What was refused

- Buying it a second time: *This account has bought this already.*
- Paying one stroop: *The payment was less than the price.*
- Asking for money without having bought: *This account has not bought this.*
- An agent with a limit of 1 XLM: *2.125 is over the limit for one item*. It refuses by itself, before paying
- A refund while the seller still has time: *There is nothing to refund: it was delivered, or there is still time.*
