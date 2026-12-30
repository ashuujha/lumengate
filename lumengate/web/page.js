(() => {
  "use strict";
  const data = JSON.parse(document.getElementById("data").textContent);
  const page = document.querySelector("main").dataset.page;
  const $ = (id) => document.getElementById(id);
  const make = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
  const units = (n) => Number(n) / 1e7;
  const money = (n) => units(n).toLocaleString("en-US", { maximumFractionDigits: 2 });
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const liveUrl = (resource) => `${data.root}/lumengate/live?resource=${encodeURIComponent(resource)}`;

  if (page === "shop") {
    $("shop").textContent = data.shop;
    for (const item of data.items) {
      const { extra, amount } = item.offer;
      const n = extra.buyers;
      $("items").append(make("div", { className: "item" },
        make("h2", { textContent: item.title }), make("strong", { textContent: `${money(amount)} ${item.asset}` }),
        make("p", { className: "soft", textContent: n ? `${n} ${n === 1 ? "person has" : "people have"} it, for ${money(extra.each)} each so far` : "Nobody has it yet" }),
        make("span"),
        make("div", { className: "links" }, make("a", { href: data.root + item.resource, textContent: "Open it" }),
          make("a", { href: liveUrl(item.resource), textContent: "Big screen" }))));
      $("contract").href = `${data.explorer}/contract/${item.offer.payTo}`;
    }
    return;
  }

  const L = window.Lumengate, S = window.StellarBase;
  const offer = data.offer.accepts[0];
  const { terms, resource, assetCode, site } = offer.extra;
  const chain = L.connect({ rpc: data.rpc, passphrase: data.passphrase, contract: offer.payTo, friendbot: data.friendbot });
  const playMoney = Boolean(data.friendbot) && !data.issuer; // free test money is XLM
  const each = (n) => Number(terms.floor) + Math.ceil((Number(terms.price) - Number(terms.floor)) / n);
  const fixed = terms.price === terms.floor;

  // ---- What this browser remembers. Losing it loses nothing: the seat is on the chain.
  const keep = (key, value) => { try { value === null ? localStorage.removeItem(key) : localStorage.setItem(key, value); } catch {} };
  const recall = (key) => { try { return localStorage.getItem(key); } catch { return null; } };
  const TEST_KEY = `lumengate test wallet ${data.passphrase}`, PROOF_KEY = `lumengate proof ${data.host}`;
  let me = null;
  let card = recall(PROOF_KEY);
  try { me = card && JSON.parse(atob(card)).address; } catch { card = null; }

  // ---- The columns: one for each buyer, always as high as what they have paid by now.
  let shown = [];
  let count = 0;
  let top = Number(terms.price);

  function draw(buyers, total) {
    const old = new Map(shown.map((b) => [b.buyer, b]));
    const list = [...buyers].reverse();
    const fresh = shown.length || count ? list.filter((b) => !old.has(b.buyer)) : [];
    const first = !$("chart").firstChild;
    const ghost = page === "buy" && !mine(list) && !fixed;
    top = Number(terms.price);
    $("chart").className = list.length > 14 ? "crowd" : "";
    let columns = $("chart").querySelector(".columns");
    if (!columns) {
      $("chart").append(columns = make("div", { className: "columns" }), make("div", { className: "names" }));
      if (!fixed) columns.append(make("div", { className: "start", textContent: `The first price: ${money(terms.price)}` }));
    }
    const names = columns.nextSibling;
    columns.querySelectorAll(".ghost").forEach((g) => g.remove());
    const have = new Map([...columns.querySelectorAll(".col")].map((c) => [c.dataset.buyer, c]));
    names.replaceChildren();
    const now = each(Math.max(total, 1));
    for (const b of list) {
      let c = have.get(b.buyer);
      if (!c) {
        c = make("div", { className: "col" }, make("span"));
        c.dataset.buyer = b.buyer;
        c.style.height = first ? `${(now / top) * 100}%` : `${(Number(b.paid) / top) * 100}%`;
        columns.append(c);
      }
      have.delete(b.buyer);
      c.classList.toggle("you", b.buyer === me);
      c.title = `Buyer ${b.number}`;
      c.firstChild.textContent = money(now);
      names.append(make("span", { textContent: b.buyer === me ? "You" : b.number }));
    }
    have.forEach((c) => c.remove());
    if (ghost) {
      const g = make("div", { className: "col ghost" }, make("span", { textContent: money(each(total + 1)) }));
      g.style.height = `${(each(total + 1) / top) * 100}%`;
      columns.append(g);
      names.append(make("span", { textContent: "You?" }));
    }
    const settle = () => list.forEach((b) => {
      const c = [...columns.children].find((x) => x.dataset.buyer === b.buyer);
      if (c) c.style.height = `${(now / top) * 100}%`;
    });
    if (fresh.length && !calm && !fixed && !document.hidden) {
      const from = [...columns.children].filter((c) => fresh.some((b) => b.buyer === c.dataset.buyer));
      const to = [...columns.children].filter((c) => c.dataset.buyer && !from.includes(c));
      requestAnimationFrame(() => { from.slice(0, 5).forEach((f, i) => setTimeout(() => throwCoins(f, to), i * 220)); setTimeout(settle, 480); });
    } else { requestAnimationFrame(settle); }
    shown = list;
    count = total;
  }

  function throwCoins(from, to) {
    const a = from.getBoundingClientRect();
    to.slice(-12).forEach((t, i) => {
      const b = t.getBoundingClientRect();
      const coin = make("div", { className: "coin" });
      coin.style.left = `${a.left + a.width / 2 - 10}px`; coin.style.top = `${a.top - 6}px`;
      document.body.append(coin);
      const dx = b.left + b.width / 2 - a.left - a.width / 2, dy = b.top - a.top;
      coin.animate([
        { transform: "translate(0,0) scale(.6)" },
        { transform: `translate(${dx / 2}px,${Math.min(dy, 0) - 90}px) scale(1.15)`, offset: 0.5 },
        { transform: `translate(${dx}px,${dy}px) scale(.8)` },
      ], { duration: 850, delay: i * 45, easing: "ease-in-out", fill: "backwards" }).onfinish = () => coin.remove();
    });
  }

  const mine = (list) => list.find((b) => b.buyer === me);

  let rolling = 0;
  function big(n) {
    const node = $("number"), from = Number(node.dataset.n ?? n), id = ++rolling, began = performance.now();
    node.dataset.n = n;
    const put = (v) => node.replaceChildren(money(v), make("small", { textContent: assetCode }));
    if (calm || from === Number(n) || document.hidden) return put(n);
    const step = (t) => {
      if (id !== rolling) return;
      const k = Math.min((t - began) / 900, 1);
      put(from + (Number(n) - from) * (1 - (1 - k) ** 3));
      if (k < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }

  function toast(text) {
    document.querySelector(".toast")?.remove();
    const t = make("div", { className: "toast", role: "status", textContent: text });
    document.body.append(t);
    setTimeout(() => t.remove(), 4200);
  }

  // ---- Asking the chain, again and again.
  let mySeat = null, asking = null;
  async function look() {
    const [quote, buyers] = await Promise.all([chain.quote(terms), chain.buyers(terms)]);
    // The two answers can be one ledger apart. The newest buyer's number is the count.
    const total = buyers.length ? buyers[0].number : 0;
    const seat = me ? (mine(buyers) || (total > 40 ? await chain.seat(terms, me) : null)) : null;
    draw(buyers, total);
    page === "live" ? tellLive(total, buyers) : tellBuy(total, quote, seat);
  }
  const refresh = () => (asking ??= look().finally(() => { asking = null; }));
  async function watch() {
    for (;;) {
      if (!document.hidden) await refresh().catch(() => {});
      await L.sleep(2500);
    }
  }

  const people = (n) => (n === 1 ? "1 person" : `${n} people`);

  function tellLive(total, buyers) {
    $("chart-title").textContent = total ? `${people(total)} bought this. Each of them has paid` : "Nobody has bought this yet. The first one pays";
    big(each(Math.max(total, 1)));
    $("say").replaceChildren(fixed ? "The price stays the same." : total
      ? make("span", {}, "The next one pays ", make("b", { textContent: `${money(each(total + 1))} ${assetCode}` }),
        `, and ${money(each(total + 1) - Number(terms.floor))} of it goes back to them.`)
      : "Then everybody who comes later gives some of it back.");
    const row = (b) => {
      const text = b.number === 1 ? `Buyer 1 paid ${money(terms.price)} to the seller`
        : `Buyer ${b.number} paid ${money(each(b.number))}, ${money(each(b.number) - Number(terms.floor))} of it for the ${b.number === 2 ? "one" : b.number - 1} before`;
      return make("li", {}, make("span", { textContent: text }),
        make("a", { href: `${data.explorer}/account/${b.buyer}`, target: "_blank", rel: "noopener", textContent: "On Stellar" }));
    };
    $("feed").replaceChildren(...buyers.slice(0, 6).map(row));
  }

  function tellBuy(total, quote, seat) {
    $("live").href = liveUrl(resource);
    if (seat) {
      const cost = Number(seat.paid - seat.back - seat.owed), back = Number(seat.back + seat.owed);
      if (mySeat) {
        const more = back - Number(mySeat.back + mySeat.owed);
        if (more > 0) toast(`${money(more)} ${assetCode} just came back to you`);
      }
      mySeat = seat;
      big(cost);
      $("say").replaceChildren(...(back > 0
        ? [`You paid ${money(seat.paid)}. `, make("b", { textContent: `${money(back)} came back.` }), " This is what it cost you."]
        : fixed ? ["You have paid this. It is yours for good."]
        : ["You have paid this. ", make("b", { textContent: "When others buy, you get some of it back." })]));
      $("claim").hidden = seat.owed <= 0n;
      $("claim").textContent = `${money(seat.owed)} ${assetCode} is waiting for you. Get it now`;
    } else {
      big(Number(quote.next));
      $("say").replaceChildren(...(fixed ? ["A fixed price. You pay once and keep it."] : total === 0
        ? ["You would be the first. ", make("b", { textContent: "Each time somebody else buys it, you get money back." })]
        : [make("b", { textContent: `${money(Number(quote.next) - Number(terms.floor))} of it goes back to ${total === 1 ? "the person" : `the ${total} people`} before you.` }),
          " When the next one buys, some comes back to you."]));
    }
    $("chart-title").textContent = total ? `${people(total)} bought this and paid the same` : "What each buyer pays";
    $("more").hidden = !playMoney || !seat || fixed;
  }

  // ---- Buying.
  const say = (id, text, bad) => { $(id).hidden = false; $(id).textContent = text; $(id).classList.toggle("bad", Boolean(bad)); };
  async function busy(id, work) {
    const buttons = [...document.querySelectorAll("button")];
    buttons.forEach((b) => { b.disabled = true; });
    try { await work(); say(id, ""); } catch (e) { say(id, e.message || String(e), true); }
    buttons.forEach((b) => { b.disabled = false; });
  }

  async function robots(n) {
    for (let i = 1; i <= n; i++) {
      say("more-status", n === 1 ? "A test buyer is on the way…" : `Test buyer ${i} of ${n} is on the way…`);
      const pair = await chain.testPerson();
      await chain.buy(terms, pair.publicKey(), L.signWith(pair));
      await refresh();
    }
  }

  async function purchase(who, sign, signMessage) {
    if (!(await chain.seat(terms, who))) {
      say("status", "Paying on Stellar. This takes about five seconds…");
      await chain.buy(terms, who, sign);
    }
    say("status", "Paid. Now show that it was you…");
    card = await L.proof(data.host, who, signMessage);
    me = who;
    keep(PROOF_KEY, card);
    say("status", "Opening it…");
    if (!(await open())) throw new Error("The seller has not answered yet. You own it: open this page again in a moment.");
  }

  async function open() {
    let r;
    for (let i = 0; i < 6; i++) {
      r = await fetch(location.href, { headers: { "PAYMENT-SIGNATURE": card, Accept: "application/json" }, cache: "no-store" });
      if (r.status !== 503 && r.status !== 402) break;
      if (r.status === 402 && !(await chain.seat(terms, me))) return false; // another item, not bought
      await L.sleep(1200);
    }
    if (r.status === 401) { keep(PROOF_KEY, null); return false; }
    if (!r.ok) throw new Error(`The seller answered with an error (${r.status}). You own it, so you can try again for nothing.`);
    await reveal(r);
    return true;
  }

  function lay(value, depth = 0) {
    if (Array.isArray(value)) return make("div", {}, ...value.map((v) => make("div", { className: "entry" }, lay(v, depth + 1))));
    if (value && typeof value === "object") {
      return make("div", {}, ...Object.entries(value).map(([k, v]) => {
        const name = k.replaceAll("_", " ");
        return v && typeof v === "object" ? make("div", {}, make("h3", { textContent: name[0].toUpperCase() + name.slice(1) }), lay(v, depth + 1))
          : make("p", {}, make("span", { className: "soft", textContent: `${name[0].toUpperCase() + name.slice(1)}: ` }), String(v));
      }));
    }
    return document.createTextNode(String(value));
  }

  async function reveal(r) {
    const type = r.headers.get("content-type") || "", bytes = await r.arrayBuffer(), box = $("body");
    const text = () => new TextDecoder().decode(bytes);
    if (type.includes("json")) box.replaceChildren(make("div", { className: "doc" }, lay(JSON.parse(text()))));
    else if (type.includes("html")) {
      const frame = make("iframe", { title: "What you bought", srcdoc: text() });
      frame.setAttribute("sandbox", "");
      box.replaceChildren(frame);
    } else if (type.startsWith("text/")) box.replaceChildren(make("pre", { textContent: text() }));
    else box.replaceChildren(make("a", { className: "button", href: URL.createObjectURL(new Blob([bytes], { type })),
      download: resource.split("?")[0].split("/").pop() || "file", textContent: "Save the file" }));
    const print = L.hex(await L.sha256(bytes));
    if (offer.extra.sha256) {
      const same = offer.extra.sha256 === print;
      $("same").textContent = same ? "Checked: the same copy that the shop had for the buyers before you." : "Careful: this is not the copy that the shop announced before you paid.";
      $("same").classList.toggle("bad", !same);
    }
    $("pay").hidden = true;
    $("got").hidden = false;
    await refresh();
  }

  // ---- Start.
  $("title").textContent = data.offer.resource.description || site;
  document.title = `${$("title").textContent} · Lumengate`;
  $("more").hidden = true;

  if (page === "live") {
    const url = location.origin + data.root + resource;
    const code = window.qrcode(0, "M");
    code.addData(url); code.make();
    $("qr").innerHTML = code.createSvgTag({ cellSize: 4, margin: 0, scalable: true });
    $("qr").href = url;
    $("url").textContent = url;
    $("robots").hidden = !playMoney;
    $("more").hidden = false;
    $("one").onclick = () => busy("more-status", () => robots(1));
    $("more").onclick = () => busy("more-status", () => robots(5));
    watch();
    return;
  }

  $("shop").textContent = data.shop;
  $("contract").href = `${data.explorer}/contract/${offer.payTo}`;
  $("split").textContent = fixed ? "The payment goes through a contract on Stellar that has no owner."
    : `The seller gets ${money(terms.price)} from the first buyer${Number(terms.floor) ? ` and ${money(terms.floor)} from each later one` : " and nothing after that"}. A contract on Stellar with no owner splits the rest.`;
  $("test").hidden = !playMoney;
  if (playMoney) $("wallet").className = "quiet";
  $("more").onclick = () => busy("more-status", () => robots(3));

  $("test").onclick = () => busy("status", async () => {
    let pair;
    const secret = recall(TEST_KEY);
    if (secret) pair = S.Keypair.fromSecret(secret);
    else {
      say("status", "Making you a test wallet with free test money…");
      pair = await chain.testPerson();
      keep(TEST_KEY, pair.secret());
    }
    await purchase(pair.publicKey(), L.signWith(pair), L.signMessageWith(pair));
  });

  async function freighter() {
    const f = window.freighterApi;
    say("status", "Looking for Freighter…");
    if (!(await f.isConnected()).isConnected) throw new Error("Freighter is not installed in this browser.");
    say("status", "Say yes to this site in Freighter…");
    const access = await f.requestAccess();
    if (access.error) throw new Error("Freighter did not share an account.");
    if ((await f.getNetworkDetails()).networkPassphrase !== data.passphrase) throw new Error("Freighter is on another network. Switch it and try again.");
    const options = { networkPassphrase: data.passphrase, address: access.address };
    return {
      who: access.address,
      async sign(tx) {
        const r = await f.signTransaction(tx.toXDR(), options);
        if (r.error) throw new Error("The payment was not approved in Freighter. Nothing was paid.");
        return r.signedTxXdr;
      },
      async signMessage(text) {
        const r = await f.signMessage(text, options);
        if (r.error || !r.signedMessage) throw new Error("Freighter did not sign the message. You own it: press the button again to open it.");
        return typeof r.signedMessage === "string" ? r.signedMessage : btoa(String.fromCharCode(...r.signedMessage));
      },
    };
  }
  $("wallet").onclick = () => busy("status", async () => { const w = await freighter(); await purchase(w.who, w.sign, w.signMessage); });

  $("claim").onclick = () => busy("status", async () => {
    const secret = recall(TEST_KEY);
    const pair = secret && S.Keypair.fromSecret(secret);
    const w = pair && pair.publicKey() === me ? { who: me, sign: L.signWith(pair) } : await freighter();
    await chain.claim(terms, me, w.who, w.sign);
    await refresh();
  });

  if (card) open().catch((e) => say("status", e.message, true));
  watch();
})();
