# What happened on Stellar's test network

Played on 30 December 2026 at 09:52 UTC by [`scripts/testnet.py`](../scripts/testnet.py), with new accounts and test money.

The contract: [`CAT32ZNP...`](https://stellar.expert/explorer/testnet/contract/CAT32ZNPUDP7BM2UUPHVHPEUND4QW4T7OSYZ2AZPYBYHWF5LSDQQM6J7) `CAT32ZNPUDP7BM2UUPHVHPEUND4QW4T7OSYZ2AZPYBYHWF5LSDQQM6J7`

One report. The first buyer pays 10 XLM, and the seller gets 1 XLM from every later sale.

| Buyer | Paid | Everybody has now paid | Transaction |
|---|---|---|---|
| 1 | 10 | 10 | [`f8f3a1fe...`](https://stellar.expert/explorer/testnet/tx/f8f3a1fe22cb7913de7549cc825aa4a3ab7929e765375ac7e1dcc681eedbe3ec) |
| 2 | 5.5 | 5.5 | [`914bca9c...`](https://stellar.expert/explorer/testnet/tx/914bca9c9af29d4ac16a9deee3905266b0dd43828636a0d309abb4b0c20f75a0) |
| 3 | 4 | 4 | [`f4ac1688...`](https://stellar.expert/explorer/testnet/tx/f4ac168889013c9efaaa051fe135db1143c726ab6d43213ff2c2f630d9e7c1b5) |
| 4 | 3.25 | 3.25 | [`eb95da9b...`](https://stellar.expert/explorer/testnet/tx/eb95da9be4bd7559989805d538e67dee8e8c5c156820af83076fe6708d4c4ec6) |
| 5 | 2.8 | 2.8 | [`110d6fd1...`](https://stellar.expert/explorer/testnet/tx/110d6fd1698d24a4fa0fa8f06153232e18548786c2e645d1df9477a7f2b2ce82) |

Each of these is one transaction: it pays, takes a seat, and sends the earlier buyers their money.

Then two people bought at the same moment, both having seen 2.5: [`58ac5580...`](https://stellar.expert/explorer/testnet/tx/58ac5580922f0bde5745422a0036932a179b878b1841903f4b49d16d547be03e) and [`f51dbfd8...`](https://stellar.expert/explorer/testnet/tx/f51dbfd8dd0eedcb368ef0c777206293488f1478ade98584d050a29e3635e76a). Both went through, and the one who came second got the difference back.

## In the end

| Buyer | Account | Paid | Got back | Cost |
|---|---|---|---|---|
| 1 | [`GBFHHQXJ...`](https://stellar.expert/explorer/testnet/account/GBFHHQXJQTRUKXMPXCWPPVLZJD2XVZDJAAG4QAETPPHBR4MSVVUX3PHA) | 10 | 7.875 | **2.125** |
| 2 | [`GBK6OTLP...`](https://stellar.expert/explorer/testnet/account/GBK6OTLPANQN6XPZQRNTIU37F5ST4RUOLZ4RSXOXOE5LWAICZVGUTIOQ) | 5.5 | 3.375 | **2.125** |
| 3 | [`GCYKTHXY...`](https://stellar.expert/explorer/testnet/account/GCYKTHXYVFJVIPMJX3O2FD4REY4TCZ2JKPHASLTBBJSSKVGISHTMZYBP) | 4 | 1.875 | **2.125** |
| 4 | [`GDI4G2YM...`](https://stellar.expert/explorer/testnet/account/GDI4G2YMBTW2RKKZJ7QIIWEJEY3TQ3M4BHYRADCWXNMPWNQ6WVHGFQSA) | 3.25 | 1.125 | **2.125** |
| 5 | [`GA7JMP3A...`](https://stellar.expert/explorer/testnet/account/GA7JMP3AFGTFPQFAOPH5IQQSSNICQNCXQN2BVJDXVHGXTSB7NQ3A6PQN) | 2.8 | 0.675 | **2.125** |
| 6 | [`GCFOWXWW...`](https://stellar.expert/explorer/testnet/account/GCFOWXWWDYMFYI6UU22A6HBTYFQB3JFISFBO7N7ODXH37DR75LJSNH2C) | 2.5 | 0.375 | **2.125** |
| 7 | [`GABHJX2S...`](https://stellar.expert/explorer/testnet/account/GABHJX2S2KCLWU5XY5RYM47YDBUYKOMMM5MEE2KRY4YUPCS7ORZCJ4ZA) | 2.5 | 0.375 | **2.125** |
| 8 | [`GBWYPRXV...`](https://stellar.expert/explorer/testnet/account/GBWYPRXVXTTFIPBJIQIEHPQO4DCPFOMU4FYKBRIWTVZZAX5MI6AVRZRG) | 2.125 | 0 | **2.125** |

The seller earned 17 XLM: 10 from the first sale and 1 from each of the other 7.

The network charged the last buyer 0.0573888 XLM for the transaction.

## A seller who never delivers

Two people paid for `/never`, 10 and 5.5 XLM. The contract kept the seller's money, because no answer came within 45 seconds. Then
one transaction gave both of them everything back: [`f480b8b7...`](https://stellar.expert/explorer/testnet/tx/f480b8b77e5eaddeed0b137d1f03320418197fe9c980ac80682348eeaeb920e8). All they lost was the network's fee: 0.0904927 XLM for the one
who also started the refunds, and 0.053937 XLM.

## What was refused

- Buying it a second time: *This account has bought this already.*
- Paying one stroop: *The payment was less than the price.*
- Asking for money without having bought: *This account has not bought this.*
- An agent with a limit of 1 XLM: *2.125 is over the limit for one item*. It refuses by itself, before paying
- A refund while the seller still has time: *There is nothing to refund: it was delivered, or there is still time.*
