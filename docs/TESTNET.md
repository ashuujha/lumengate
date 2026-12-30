# What happened on Stellar's test network

Played on 30 December 2026 at 09:21 UTC by [`scripts/testnet.py`](../scripts/testnet.py), with new accounts and test money.

The contract: [`CCXBHNNC...`](https://stellar.expert/explorer/testnet/contract/CCXBHNNCBLMAPT474XSWTUCW5THRHYJDJNDKOTFAQVB6A4OJYSQRW64W) `CCXBHNNCBLMAPT474XSWTUCW5THRHYJDJNDKOTFAQVB6A4OJYSQRW64W`

One report. The first buyer pays 10 XLM, and the seller gets 1 XLM from every later sale.

| Buyer | Paid | Everybody has now paid | Transaction |
|---|---|---|---|
| 1 | 10 | 10 | [`dee71c69...`](https://stellar.expert/explorer/testnet/tx/dee71c69ba4ff6f5309d6601d5952a938784af5d162009ecb25ea6dd742995df) |
| 2 | 5.5 | 5.5 | [`10787c5a...`](https://stellar.expert/explorer/testnet/tx/10787c5a6dd57fc2a5e183a806d3573615f7db53eb78d6e66ea8a9e5fcb672d6) |
| 3 | 4 | 4 | [`e94487be...`](https://stellar.expert/explorer/testnet/tx/e94487be007726bdbc623ec6260855ba975a74c7eed1345af892260ebea70b21) |
| 4 | 3.25 | 3.25 | [`6b0d7ac1...`](https://stellar.expert/explorer/testnet/tx/6b0d7ac19ba49ac1aed731e67175424ef3220a064c82f4e20af407255c2169af) |
| 5 | 2.8 | 2.8 | [`9d3aa2f9...`](https://stellar.expert/explorer/testnet/tx/9d3aa2f92543bbce08efe7500f5f956770fe58ce4d0c288c7742d3c423235692) |

Each of these is one transaction: it pays, takes a seat, and sends the earlier buyers their money.

Then two people bought at the same moment, both having seen 2.5: [`8036a126...`](https://stellar.expert/explorer/testnet/tx/8036a126cfeb5e183b2919c8f97f71f4c968d6871f6ac5f3750091da140abff3) and [`43c05758...`](https://stellar.expert/explorer/testnet/tx/43c05758eada792273443887666ec5be1dc544b1877e5a21a9ed685fcec7b055). Both went through, and the one who came second got the difference back.

## In the end

| Buyer | Account | Paid | Got back | Cost |
|---|---|---|---|---|
| 1 | [`GD42C2TZ...`](https://stellar.expert/explorer/testnet/account/GD42C2TZTK7UDVYXYFTH7ZILEYBRMMSBBRYGYR6WAMHYC22IE2SFR2MP) | 10 | 7.7142857 | **2.2857143** |
| 2 | [`GBIEXI2J...`](https://stellar.expert/explorer/testnet/account/GBIEXI2JIBELXO4G6QK5WEAQI2GPWEIDB4SXJ6QJKEBZFYKA4AYKM2LI) | 5.5 | 3.2142857 | **2.2857143** |
| 3 | [`GCP326KJ...`](https://stellar.expert/explorer/testnet/account/GCP326KJALMC2Q3OFFAR56Q45VDUSF3TPNPVVTYDL5C7LA7CPK6MKDIK) | 4 | 1.7142857 | **2.2857143** |
| 4 | [`GDZWVHX3...`](https://stellar.expert/explorer/testnet/account/GDZWVHX3M7JH44MDE2MYJNFGQQA62OTX4L4KRCMUSY3MC4NJ363EGNNX) | 3.25 | 0.9642857 | **2.2857143** |
| 5 | [`GC6PE3KL...`](https://stellar.expert/explorer/testnet/account/GC6PE3KLRMPT2YX2IV5GQLRN36IPHFGFA3KJRO2Z2YOHQKPIBHI5M4GB) | 2.8 | 0.5142857 | **2.2857143** |
| 6 | [`GDQQO3P7...`](https://stellar.expert/explorer/testnet/account/GDQQO3P7WPMVODGX4CVOHQ4P26ZMGGNQ7HTXYC6WIYL4YFYKQQEUCVDT) | 2.5 | 0.2142857 | **2.2857143** |
| 7 | [`GDIIYNQP...`](https://stellar.expert/explorer/testnet/account/GDIIYNQP7FFWDU4SIF4ZBYLIL47WMYJ5FKOXFSTIVILYYPQEMYHICYXX) | 2.5 | 0.2142857 | **2.2857143** |

The seller earned 16 XLM: 10 from the first sale and 1 from each of the other 6.

## What was refused

- Buying it a second time: *This account has bought this already.*
- Paying one stroop: *The payment was less than the price.*
- Asking for money without having bought: *This account has not bought this.*
- An agent with a limit of 1 XLM: *2.125 is over the limit for one item*. It refuses by itself, before paying
