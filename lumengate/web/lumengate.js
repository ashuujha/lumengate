// Talks to the Lumengate contract straight from the browser. The shop's server is not
// in between, so what this page shows about buyers and money does not depend on it.
window.Lumengate = (() => {
  "use strict";
  const S = window.StellarBase;
  const NOBODY = "GAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAWHF";
  const REASONS = {
    1: "The price of this item makes no sense.",
    2: "This account has bought this already.",
    3: "The payment was less than the price.",
    4: "This account has not bought this.",
    5: "The seller did not deliver in time. Now there are only refunds.",
    6: "There is nothing to refund: it was delivered, or there is still time.",
    7: "There is nothing to deliver.",
    8: "This account is waiting for this already.",
    9: "This account is not waiting for this.",
    10: "There are not enough people yet.",
    11: "The group is full. Offer more to take a place.",
  };
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const hex = (bytes) => [...new Uint8Array(bytes)].map((b) => b.toString(16).padStart(2, "0")).join("");
  const sha256 = async (bytes) => new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));

  function connect({ rpc, passphrase, contract, friendbot }) {
    const target = new S.Contract(contract);
    const address = (a) => S.Address.fromString(a).toScVal();
    const i128 = (n) => S.nativeToScVal(BigInt(n), { type: "i128" });
    const struct = (fields) => S.xdr.ScVal.scvMap(Object.keys(fields).sort().map((k) =>
      new S.xdr.ScMapEntry({ key: S.xdr.ScVal.scvSymbol(k), val: fields[k] })));
    const termsVal = (t) => struct({
      seller: address(t.seller), token: address(t.token), price: i128(t.price), floor: i128(t.floor),
      resource: S.xdr.ScVal.scvBytes(Uint8Array.from(t.resource.match(/../g), (x) => parseInt(x, 16))),
      keeper: address(t.keeper), wait: S.nativeToScVal(t.wait, { type: "u32" }),
    });

    async function call(method, params) {
      // Public servers turn requests away when they are busy. Asking again is safe.
      for (let i = 0; ; i++) {
        let answer, busy;
        try {
          const r = await fetch(rpc, { method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ jsonrpc: "2.0", id: 1, method, params }) });
          busy = [429, 502, 503, 504].includes(r.status);
          answer = busy ? {} : await r.json();
        } catch { throw new Error("Stellar could not be reached. Check your connection and try again."); }
        if (answer.result) return answer.result;
        busy ||= /retry later/.test(answer.error?.message);
        if (!busy || i === 4) throw new Error(busy ? "Stellar's server is too busy. Try again in a moment." : "Stellar's server had a problem. Try again in a moment.");
        await sleep((400 + Math.random() * 1000) * 2 ** i / 2);
      }
    }

    // Somebody can buy between our simulation and our payment. Then the contract also has
    // to send us change, which the simulation did not count. This leaves room for it,
    // and for more people in a group.
    function withRoom(text) {
      const b = new S.SorobanDataBuilder(text), r = b.build().resources();
      const fee = (BigInt(b.build().resourceFee().toString()) * 5n) / 4n + 150000n;
      return { fee, data: b.setResources(Math.floor(r.instructions() * 1.25) + 5000000, r.diskReadBytes() + 1000, r.writeBytes() + 4000)
        .setResourceFee(fee.toString()).build() };
    }

    function build(source, sequence, fn, args, sim) {
      const op = target.call(fn, ...args);
      if (sim) {
        op.body().invokeHostFunctionOp().auth((sim.results[0].auth || []).map((a) => S.xdr.SorobanAuthorizationEntry.fromXDR(a, "base64")));
      }
      const room = sim && withRoom(sim.transactionData);
      const b = new S.TransactionBuilder(new S.Account(source, sequence), {
        fee: sim ? String(room.fee + 10000n) : "100", networkPassphrase: passphrase });
      b.addOperation(op).setTimeout(120);
      if (sim) b.setSorobanData(room.data);
      return b.build();
    }

    async function simulate(source, sequence, fn, args) {
      const sim = await call("simulateTransaction", { transaction: build(source, sequence, fn, args).toXDR() });
      if (sim.error) {
        const first = String(sim.error).split("\n")[0];
        const known = Object.keys(REASONS).find((n) => first.includes(`Error(Contract, #${n})`));
        const poor = /balance is not sufficient|Error\(Contract, #10\)/.test(sim.error);
        throw Object.assign(new Error(known ? REASONS[known] : poor ? "This account does not have enough money." : "The contract refused this."), { contract: Boolean(known) });
      }
      return sim;
    }
    const ask = async (fn, args) =>
      S.scValToNative(S.xdr.ScVal.fromXDR((await simulate(NOBODY, "0", fn, args)).results[0].xdr, "base64"));

    async function sequenceOf(who) {
      const key = S.xdr.LedgerKey.account(new S.xdr.LedgerKeyAccount({ accountId: S.Keypair.fromPublicKey(who).xdrAccountId() }));
      const found = (await call("getLedgerEntries", { keys: [key.toXDR("base64")] })).entries || [];
      if (!found.length) throw new Error("This account does not exist on this network yet. Send it some XLM first.");
      return S.xdr.LedgerEntryData.fromXDR(found[0].xdr, "base64").account().seqNum().toString();
    }

    async function send(who, fn, args, sign) {
      const sequence = await sequenceOf(who);
      const sim = await simulate(who, sequence, fn, args);
      return submit(S.TransactionBuilder.fromXDR(await sign(build(who, sequence, fn, args, sim)), passphrase));
    }

    async function submit(signed) {
      const hash = hex(signed.hash());
      for (let i = 0; i < 5; i++) {
        const r = await call("sendTransaction", { transaction: signed.toXDR() });
        if (r.status === "PENDING" || r.status === "DUPLICATE") break;
        if (r.status !== "TRY_AGAIN_LATER" || i === 4) throw new Error("The network did not take the payment. Nothing was paid.");
        await sleep(1500);
      }
      for (let i = 0; i < 60; i++) {
        const r = await call("getTransaction", { hash });
        if (r.status === "SUCCESS") return hash;
        if (r.status === "FAILED") throw Object.assign(new Error("The transaction failed on the ledger. Nothing was paid except the network fee."), { failedOnLedger: true, hash });
        await sleep(Math.min(300 * (i + 1), 1200));
      }
      throw new Error("The payment is taking long. It may still go through: open this page again in a minute.");
    }

    const api = {
      exists: (who) => sequenceOf(who).then(() => true, (e) => { if (/does not exist/.test(e.message)) return false; throw e; }),
      quote: (t) => ask("quote", [termsVal(t)]),
      seat: (t, who) => ask("seat", [termsVal(t), address(who)]),
      buyers: (t, before) => ask("buyers", [termsVal(t), before ? address(before) : S.xdr.ScVal.scvVoid(), S.nativeToScVal(40, { type: "u32" })]),
      // Buys, and in the same transaction pays the earlier buyers who are owed most.
      async buy(t, who, sign) {
        const [quote, list] = await Promise.all([api.quote(t), api.buyers(t)]);
        const most = [...list].sort((a, b) => Number((b.paid - b.back) - (a.paid - a.back))).slice(0, 8).map((b) => address(b.buyer));
        const args = [address(who), termsVal(t), i128(quote.next), S.xdr.ScVal.scvVec(most)];
        try { return await send(who, "buy", args, sign); } catch (e) {
          // The item changed in that very second, for example because it was delivered.
          if (!e.failedOnLedger) throw e;
          return send(who, "buy", args, sign);
        }
      },
      // Buying together: lock the most you would pay, and the contract buys when enough have.
      waiting: (t) => ask("waiting", [termsVal(t)]),
      join: (t, who, most, sign) => send(who, "join", [address(who), termsVal(t), i128(most)], sign),
      leave: (t, who, sign) => send(who, "leave", [address(who), termsVal(t)], sign),
      start: (t, who, sign) => send(who, "start", [termsVal(t)], sign),
      refund: (t, who, sign) => send(who, "refund", [termsVal(t), S.nativeToScVal(8, { type: "u32" })], sign),
      // An attack. Returns what stopped it. If the simulation lets it through because it
      // does not check signatures, the attack is really sent, and the ledger decides.
      async attack(fn, args, who, sign) {
        const v = { terms: termsVal, address, i128, bytes: (h) => S.xdr.ScVal.scvBytes(Uint8Array.from(h.match(/../g), (x) => parseInt(x, 16))),
          none: () => S.xdr.ScVal.scvVec([]), u32: (n) => S.nativeToScVal(n, { type: "u32" }) };
        try {
          const hash = await send(who, fn, args(v), sign);
          return { stopped: false, hash };
        } catch (e) { return { stopped: true, why: e.failedOnLedger ? "The signature is missing. Stellar threw the transaction out." : e.message, hash: e.hash, sure: Boolean(e.failedOnLedger || e.contract) }; }
      },
      claim: (t, buyer, who, sign) => send(who, "claim", [termsVal(t), address(buyer)], sign),
      // What an account holds of a token. Nothing, if it cannot hold that token yet.
      async balance(token, who) {
        const op = new S.Contract(token).call("balance", address(who));
        const tx = new S.TransactionBuilder(new S.Account(NOBODY, "0"), { fee: "100", networkPassphrase: passphrase }).addOperation(op).setTimeout(120).build();
        const sim = await call("simulateTransaction", { transaction: tx.toXDR() });
        return sim.error ? 0n : BigInt(S.scValToNative(S.xdr.ScVal.fromXDR(sim.results[0].xdr, "base64")));
      },
      // Test dollars for a test account: it says that it accepts the asset, and buys some with
      // its test XLM on the network's own exchange. Test network only.
      async testDollars(pair, asset, stroops) {
        const who = pair.publicKey(), wanted = new S.Asset(asset.code, asset.issuer);
        const amount = (n) => `${n / 10000000n}.${String(n % 10000000n).padStart(7, "0")}`;
        const tx = new S.TransactionBuilder(new S.Account(who, await sequenceOf(who)), { fee: "1000", networkPassphrase: passphrase })
          .addOperation(S.Operation.changeTrust({ asset: wanted }))
          .addOperation(S.Operation.pathPaymentStrictReceive({ sendAsset: S.Asset.native(), sendMax: amount(BigInt(stroops) * 30n),
            destination: who, destAsset: wanted, destAmount: amount(BigInt(stroops)), path: [] }))
          .setTimeout(120).build();
        tx.sign(pair);
        try { return await submit(tx); } catch (e) {
          throw new Error(e.failedOnLedger ? `The test network's exchange has no test ${asset.code} to sell right now. Try an item in XLM.` : e.message);
        }
      },
      // A new account with free test money. Test network only.
      async testPerson(pair = S.Keypair.random()) {
        for (let i = 0; i < 4; i++) {
          const r = await fetch(`${friendbot}?addr=${pair.publicKey()}`).catch(() => null);
          if (r && r.ok) return pair;
          await sleep(1500 * (i + 1));
        }
        throw new Error("The free test money service is busy. Try again in a minute.");
      },
    };
    return api;
  }

  const signWith = (pair) => async (tx) => { tx.sign(pair); return tx.toXDR(); };

  // The sentence a buyer signs to show a shop which account they are. See proof.py.
  const sentence = (host, who, until) => `Open what I bought at ${host}\nAccount: ${who}\nValid until: ${until}`;
  async function proof(host, who, signMessage) {
    const until = Math.floor(Date.now() / 1000) + 7 * 24 * 3600;
    const signature = await signMessage(sentence(host, who, until));
    return btoa(JSON.stringify({ address: who, until, signature }));
  }
  // SEP-53, the same thing that wallets do in signMessage.
  const signMessageWith = (pair) => async (text) =>
    btoa(String.fromCharCode(...pair.sign(await sha256(new TextEncoder().encode("Stellar Signed Message:\n" + text)))));

  // An account that a fingerprint, a face or the phone's PIN opens. The passkey gives the same
  // secret every time (WebAuthn PRF), and the Stellar key is made from it. Nothing is stored:
  // no seed phrase, no wallet, and phones that share passkeys share the account.
  async function passkey(isNew) {
    const salt = await sha256(new TextEncoder().encode("lumengate account 1"));
    const random = (n) => crypto.getRandomValues(new Uint8Array(n));
    const prf = { eval: { first: salt } };
    const ask = async (allowCredentials) => (await navigator.credentials.get({ publicKey: { challenge: random(32), rpId: location.hostname,
      userVerification: "required", allowCredentials, extensions: { prf } } })).getClientExtensionResults().prf?.results?.first;
    let secret;
    try {
      if (isNew) {
        const made = await navigator.credentials.create({ publicKey: { challenge: random(32), rp: { id: location.hostname, name: "Lumengate" },
          user: { id: random(16), name: "Lumengate account", displayName: "Lumengate account" },
          pubKeyCredParams: [{ type: "public-key", alg: -7 }, { type: "public-key", alg: -257 }],
          authenticatorSelection: { residentKey: "required", userVerification: "required" }, extensions: { prf } } });
        const got = made.getClientExtensionResults().prf;
        secret = got?.results?.first || (got?.enabled && await ask([{ type: "public-key", id: made.rawId }]));
      } else secret = await ask([]);
    } catch (e) {
      throw new Error(e.name === "NotAllowedError" ? "That was cancelled. Nothing was paid." : "This device could not make a passkey here.");
    }
    if (!secret) throw new Error("This device's passkeys cannot hold an account yet. Use another way to pay.");
    const name = new TextEncoder().encode("lumengate passkey account"), all = new Uint8Array(name.length + 32);
    all.set(name); all.set(new Uint8Array(secret), name.length);
    return S.Keypair.fromRawEd25519Seed(S.Buffer ? S.Buffer.from(await sha256(all)) : await sha256(all));
  }
  const hasPasskeys = async () => Boolean(window.PublicKeyCredential && await PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable().catch(() => false));

  return { connect, passkey, hasPasskeys, proof, signWith, signMessageWith, sha256, hex, sleep };
})();
