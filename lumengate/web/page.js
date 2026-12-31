(() => {
  "use strict";
  const data = JSON.parse(document.getElementById("data").textContent);
  const page = document.querySelector("[data-page]").dataset.page;
  const $ = (id) => document.getElementById(id);
  const make = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
  const units = (n) => Number(n) / 1e7;
  const money = (n) => units(n).toLocaleString("en-US", { maximumFractionDigits: 2 });
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const liveUrl = (resource) => `${data.root}/lumengate/live?resource=${encodeURIComponent(resource)}`;

  const bar = (label) => make("div", { className: "col" }, make("div", { className: "net" }, make("span", { textContent: label || "" })));

  // The example in the header: the rule, with the numbers of the text below it.
  // Counted from the contract's own events. See numbers.py.
  async function counts() {
    const n = await fetch(`${data.root}/lumengate/numbers`).then((r) => (r.ok ? r.json() : null)).catch(() => null);
    if (!n?.purchases) return;
    for (const k of ["purchases", "buyers", "paid_back", "joined", "refunded"]) $(`n-${k}`).textContent = n[k].toLocaleString("en-US");
    $("n-since").textContent = `From ${new Date(n.since).toLocaleDateString("en-GB", { day: "numeric", month: "long" })} until now. Stellar's test server remembers about a week.`;
    const earlier = (k) => (k === 1 ? "an earlier buyer" : `${k} earlier buyers`);
    const words = { bought: (e) => (e.people > 1 ? `A group of ${e.people} bought together` : `Buyer number ${e.number} paid`) + (e.paid_back ? `, and ${earlier(e.paid_back)} got money back` : ""),
      joined: () => "Somebody joined a group", paid_back: (e) => `${earlier(e.paid_back)[0].toUpperCase()}${earlier(e.paid_back).slice(1)} collected money`,
      refunded: (e) => (e.people === 1 ? "One buyer got everything back" : `${e.people} buyers got everything back`) };
    const ago = (t) => { const s = Math.max(0, (Date.now() - new Date(t)) / 1000); return s < 90 ? "just now" : s < 5400 ? `${Math.round(s / 60)} min ago` : s < 129600 ? `${Math.round(s / 3600)} h ago` : `${Math.round(s / 86400)} days ago`; };
    $("n-latest").replaceChildren(...n.latest.slice(0, 6).map((e) => make("tr", {}, make("td", {}, make("strong", { textContent: words[e.what](e) })),
      make("td", { className: "n", textContent: money(e.amount) }), make("td", { className: "n soft", textContent: ago(e.at) }),
      make("td", {}, make("a", { href: `${data.explorer}/tx/${e.tx}`, target: "_blank", rel: "noopener", textContent: "Check it" })))));
    $("n-contract").href = `${data.explorer}/contract/${n.contract}`;
    $("numbers").hidden = false;
    if (location.hash === "#numbers") $("numbers").scrollIntoView();
  }

  function example() {
    const columns = make("div", { className: "columns" });
    $("float").append(columns);
    const each = (n) => 1 + 9 / n;
    const say = (v) => money(v * 1e7);
    let n = 0;
    const next = () => {
      if (document.hidden && n) return;
      if (n === 8) { n = 0; columns.replaceChildren(); }
      n += 1;
      const c = bar();
      c.dataset.paid = each(n);
      c.style.height = `${each(n) * 10}%`;
      columns.append(c);
      requestAnimationFrame(() => requestAnimationFrame(() => [...columns.children].forEach((x) => {
        x.firstChild.style.height = `${(each(n) / x.dataset.paid) * 100}%`;
        x.querySelector("span").textContent = say(each(n));
      })));
    };
    next(); next(); next();
    if (calm) { next(); next(); return; }
    setInterval(next, 2400);
  }

  if (page === "shop") {
    if (data.welcome) {
      $("welcome").hidden = false;
      $("welcome").textContent = data.welcome[0];
      $("welcome").href = data.root + data.welcome[1];
    }
    // With a goal that is not reached yet, the price to show is what each pays when it is.
    const goalPrice = (item) => {
      const t = item.offer.extra.terms, g = item.goal;
      if (!g || item.offer.extra.buyers + 1 >= g) return "";
      return `${money(Number(t.floor) + Math.ceil((Number(t.price) - Number(t.floor)) / g))} ${item.asset} each, for ${g}`;
    };
    for (const item of data.items) {
      const { extra, amount } = item.offer;
      const n = extra.buyers;
      $("items").append(make("tr", {},
        make("td", {}, make("strong", { textContent: item.title }), ...(item.wait ? [] : [make("span", { className: "soft small", textContent: " · no refund promised" })])),
        make("td", { className: "n", textContent: n ? `${n} ${innerWidth < 860 ? (n === 1 ? "buyer" : "buyers") : ""}` : innerWidth < 860 ? "No buyers yet" : "0" }),
        make("td", { className: "n", textContent: n ? `${innerWidth < 860 ? "each paid " : ""}${money(extra.each)}` : innerWidth < 860 ? "" : "–" }),
        make("td", { className: "n now" }, make("strong", { textContent: goalPrice(item) || `${money(amount)} ${item.asset}` })),
        make("td", {}, make("a", { href: data.root + item.resource, textContent: "Open" }), document.createTextNode("\u2003"),
          make("a", { href: liveUrl(item.resource), textContent: "Live view" }))));
      $("contract").href = `${data.explorer}/contract/${item.offer.payTo}`;
      if (!$("cheat").href) $("cheat").href = `${data.root}/lumengate/cheat?resource=${encodeURIComponent(item.resource)}`;
    }
    if (data.down) $("items").append(make("tr", {}, make("td", { colSpan: 5, className: "soft", textContent: "Stellar cannot be reached right now. Try again in a moment." })));
    if (data.sell) $("sell-link").hidden = $("sell-nav").hidden = false;
    example();
    counts();
    return;
  }

  const L = window.Lumengate, S = window.StellarBase;
  const offer = data.offer.accepts[0];
  const { terms, resource, assetCode, site } = offer.extra;
  const chain = L.connect({ rpc: data.rpc, passphrase: data.passphrase, contract: offer.payTo, friendbot: data.friendbot });
  const playMoney = Boolean(data.friendbot);
  // An item in dollars: a test account buys test dollars with its test XLM first.
  const dollars = offer.extra.issuer ? { code: assetCode, issuer: offer.extra.issuer } : null;
  async function funded(pair, times = 2n) {
    if (!dollars) return pair;
    const need = BigInt(terms.price) * times;
    if (await chain.balance(offer.asset, pair.publicKey()) < BigInt(terms.price)) {
      await chain.testDollars(pair, dollars, need > 100000000n ? need : 100000000n);
    }
    return pair;
  }
  const newPerson = async (times) => funded(await chain.testPerson(), times);
  const each = (n) => Number(terms.floor) + Math.ceil((Number(terms.price) - Number(terms.floor)) / n);
  const fixed = terms.price === terms.floor;
  const goal = fixed ? 0 : Number(offer.extra.goal) || 0;
  const file = offer.extra.file || null; // for a file: its type, size and fingerprint, fixed in the link
  let promise = "";
  const GROUP = 20; // how many can wait for one item at a time, as in the contract
  // How many have to buy before nobody pays more than this.
  const needed = (most) => Math.max(1, Math.ceil((Number(terms.price) - Number(terms.floor)) / (most - Number(terms.floor))));
  // The size of the group that could buy now, or 0. The contract decides with the same rule.
  const ready = (group, total) => { for (let k = group.length; k > 0; k--) if (group.filter((p) => Number(p.most) >= each(total + k)).length >= k) return k; return 0; };

  // ---- What this browser remembers. Losing it loses nothing: the seat is on the chain.
  const keep = (key, value) => { try { value === null ? localStorage.removeItem(key) : localStorage.setItem(key, value); } catch {} };
  const recall = (key) => { try { return localStorage.getItem(key); } catch { return null; } };
  const TEST_KEY = `lumengate test wallet ${data.passphrase}`, PROOF_KEY = `lumengate proof ${data.host}`;
  const testWallet = () => { const secret = recall(TEST_KEY); return secret ? S.Keypair.fromSecret(secret) : null; };
  // A fingerprint account lives in memory only. After a reload the finger opens it again.
  const TOUCH_KEY = `lumengate fingerprint account ${data.passphrase}`;
  let touched = null;
  const near = () => [testWallet(), touched].find((p) => p && p.publicKey() === me) || null; // can sign without asking
  let me = null;
  let card = recall(PROOF_KEY);
  try { me = card && JSON.parse(atob(card)).address; } catch { card = null; }

  // ---- The columns: one for each buyer, always as high as what they have paid by now.
  let shown = [];
  let count = 0;
  const top = Number(terms.price);

  function draw(buyers, total) {
    const old = new Set(shown.map((b) => b.buyer));
    const list = [...buyers].reverse();
    const first = !$("chart").firstChild;
    const fresh = first ? [] : list.filter((b) => !old.has(b.buyer));
    const now = each(Math.max(total, 1));
    $("chart").className = list.length > 14 ? "crowd" : list.length > 7 ? "many" : "";
    let columns = $("chart").querySelector(".columns");
    if (!columns) $("chart").append(columns = make("div", { className: "columns" }), make("div", { className: "names" }));
    const names = columns.nextSibling;
    columns.querySelectorAll(".ghost").forEach((g) => g.remove());
    names.replaceChildren();
    const have = new Map([...columns.children].map((c) => [c.dataset.buyer, c]));
    for (const b of list) {
      let c = have.get(b.buyer);
      // What this buyer needed to pay. Change that came straight back does not count.
      const paid = Math.max(Math.min(each(b.number), Number(b.paid)), now);
      if (!c) {
        c = bar();
        c.dataset.buyer = b.buyer;
        c.dataset.paid = paid;
        c.style.height = `${(paid / top) * 100}%`;
        if (first) c.firstChild.style.height = `${(now / paid) * 100}%`;
        columns.append(c);
      }
      have.delete(b.buyer);
      c.classList.toggle("you", b.buyer === me);
      c.title = `Buyer ${b.number}: paid ${money(paid)}, ${money(paid - now)} came back`;
      c.querySelector("span").textContent = money(now);
      names.append(make("span", { textContent: b.buyer === me ? "You" : b.number }));
    }
    have.forEach((c) => c.remove());
    if (!mine(list) && !fixed && list.length < 14) {
      const g = bar(money(each(total + 1)));
      g.classList.add("ghost");
      g.style.height = `${(each(total + 1) / top) * 100}%`;
      columns.append(g);
      names.append(make("span", { textContent: page === "buy" ? "You?" : "Next" }));
    }
    const settle = () => [...columns.children].forEach((c) => {
      if (c.dataset.paid) c.firstChild.style.height = `${(now / c.dataset.paid) * 100}%`;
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
      coin.style.left = `${a.left + a.width / 2 - 5}px`; coin.style.top = `${a.top - 5}px`;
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
  // One look at the ledger can change its mind about the number. Only the last word is shown.
  let wanted = null;
  const big = (n) => { if (wanted === null) queueMicrotask(() => { paintBig(wanted); wanted = null; }); wanted = n; };
  function paintBig(n) {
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
  let mySeat = null, asking = null, opened = false, refunded = false, group = [], myPledge = null, moving = false;
  async function look() {
    const [quote, buyers, waiting] = await Promise.all([chain.quote(terms), chain.buyers(terms), chain.waiting(terms)]);
    group = waiting;
    // The two answers can be one ledger apart. The newest buyer's number is the count.
    const total = buyers.length ? buyers[0].number : 0;
    const seat = me ? (mine(buyers) || (total > 40 ? await chain.seat(terms, me) : null)) : null;
    draw(buyers, total);
    page === "live" ? tellLive(total, buyers, Number(quote.until)) : tellBuy(total, quote, seat);
  }
  const refresh = () => (asking ??= look().finally(() => { asking = null; }));
  async function watch() {
    for (;;) {
      if (!document.hidden) await refresh().catch(() => {});
      await L.sleep(2500);
    }
  }

  // While this browser waits for a group: buy when it is complete, and open it when it was bought.
  async function move(total, seat) {
    if (moving || opened || page !== "buy") return;
    moving = true;
    try {
      if (seat && myPledge) {
        myPledge = null;
        toast("The group is complete. It is yours");
        await open();
      } else if (!seat && myPledge && ready(group, total) && near()) {
        say("wait-status", "Everybody is here. Buying for the whole group…");
        // The first in line pays the fee. The others step in when that takes too long.
        if (group[0].buyer !== me) await L.sleep(12000 + Math.random() * 8000);
        if (await chain.seat(terms, me)) return;
        await chain.start(terms, me, L.signWith(near())).catch(() => {}); // or somebody else was faster
      }
    } finally { moving = false; }
  }

  function tellGroup(total, seat) {
    const pledge = seat ? null : group.find((p) => p.buyer === me);
    if (pledge) myPledge = pledge;
    else if (!seat) myPledge = null;
    $("wait").hidden = !pledge;
    $("group").hidden = fixed || Boolean(seat);
    if (!pledge) { limit(); tellGoal(total, seat); return; }
    $("pay").classList.remove("goal");
    const most = Number(pledge.most), all = needed(most), here = total + group.filter((p) => Number(p.most) >= most).length;
    $("start").hidden = !ready(group, total);
    // A group fills only when its members bring others.
    $("gather").hidden = here >= all;
    $("gather").textContent = `Invite people, ${all - here} more needed`;
    $("gather").onclick = () => share(`${$("title").textContent}: ${here} of ${all} are in. When ${all} are, everybody gets it for ${money(most)} ${assetCode} or less.`);
    $("pay").hidden = true;
    $("number-label").textContent = "You would pay at most";
    big(most);
    $("say").replaceChildren(make("b", { textContent: `${Math.min(here, all)} of ${all} people ${Math.min(here, all) === 1 ? "is" : "are"} in.` }),
      " When the group is complete, everybody gets it at once. Until then the contract holds your money and you can leave.");
    $("more").hidden = !playMoney;
    $("more").textContent = "Send in 2 test people who join";
  }

  // The seller hopes for a number of buyers. Until they are there, a group is the main way in.
  function tellGoal(total, seat) {
    const open = Boolean(goal) && !seat && total + 1 < goal && $("late").hidden;
    $("pay").classList.toggle("goal", open);
    $("test").classList.toggle("quiet", open);
    $("wallet").classList.toggle("quiet", open || playMoney);
    $("join").classList.toggle("quiet", !open);
    $("test").textContent = open ? `Or buy it alone for ${money(each(total + 1))} ${assetCode}, with test money` : "Buy with free test money";
    $("touch").textContent = open ? "Join with fingerprint or face" : "Pay with fingerprint or face";
    $("wallet").textContent = open ? "Or buy it alone with Varial" : "Buy with Varial";
    $("join").textContent = !open ? "Join a group" : playMoney ? "Join with free test money" : "Join with Varial";
    $("group-title").textContent = open ? "Join the group" : "Too much for one?";
    $("group-say").textContent = open ? "Your money is locked, not spent. If the group does not fill, you take it back."
      : "Buy it together. Lock the most you would pay. If not enough people join, you take it back.";
    if (!open) return;
    const share = each(goal), here = total + group.filter((p) => Number(p.most) >= share).length;
    $("number-label").textContent = `Each pays, once ${goal} people are in`;
    big(share);
    $("say").replaceChildren(make("b", { textContent: `${here} of ${goal} ${here === 1 ? "is" : "are"} in.` }),
      " Then everybody gets it at the same moment, and every buyer after that makes it cheaper still.");
    if (!$("most").value) { $("most").value = String(share / 1e7); limit(); }
  }

  function limit() {
    const most = Math.round(Number($("most").value.replace(",", ".")) * 1e7), low = Number(terms.floor);
    const fits = most > low && needed(most) <= count + GROUP;
    const good = fits && most < each(count + 1);
    $("join").disabled = !good;
    if (!$("most").value) { $("most-say").textContent = group.length ? `${people(group.length)} waiting for a group now.` : ""; return good; }
    if (most > low && !fits) $("most-say").textContent = `That takes ${needed(most)} people, and only ${GROUP} can wait at a time. Offer ${money(Math.ceil(each(count + GROUP) / 1e5) * 1e5)} or more.`;
    else if (!good) $("most-say").textContent = most > low ? `It costs ${money(each(count + 1))} right now. Just buy it.` : `It never costs less than ${money(low + 1e5)}.`;
    else {
      const all = needed(most), here = count + group.filter((p) => Number(p.most) >= most).length;
      $("most-say").textContent = `That takes ${all} people. ${here ? `${here} ${here === 1 ? "is" : "are"} in, you would be one more.` : "You would be the first."}`;
    }
    return good;
  }

  const people = (n) => (n === 1 ? "1 person" : `${n} people`);

  const unit = (n) => [money(n), make("small", { textContent: assetCode })];

  function tellLive(total, buyers, until) {
    const [price, floor] = [Number(terms.price), Number(terms.floor)];
    $("s-n").textContent = total;
    total ? big(each(total)) : $("number").replaceChildren("–");
    $("s-next").replaceChildren(...unit(each(total + 1)));
    $("s-sum").replaceChildren(...unit(total ? price + (total - 1) * floor : 0));
    const late = until && total && until < Date.now() / 1000;
    $("say").replaceChildren(...(late
      ? ["The seller did not deliver in time. ", make("a", { href: data.root + resource, textContent: "Everybody gets everything back" }), "."]
      : fixed ? ["A fixed price."] : ["Each new buyer lowers the price for everyone who already paid."]));
    $("empty").hidden = total > 0;
    document.querySelector(".feed").hidden = !total;
    $("feed").replaceChildren(...buyers.slice(0, 8).map((b) => {
      // Somebody who came with a group paid less than a single buyer would have.
      const alone = Number(b.paid) >= each(b.number), paid = alone ? each(b.number) : Number(b.paid), sellers = b.number === 1 ? price : floor;
      return make("tr", {}, make("td", {}, make("strong", { textContent: b.buyer === me ? "You" : `Buyer ${b.number}` })),
        make("td", { className: "n", textContent: money(paid) }), make("td", { className: "n", textContent: alone ? money(sellers) : "in a group" }),
        make("td", { className: "n", textContent: alone ? money(paid - sellers) : "–" }),
        make("td", { className: "hide" }, make("a", { href: `${data.explorer}/account/${b.buyer}`, target: "_blank", rel: "noopener", textContent: "View on Stellar" })));
    }));
  }

  // The seller's money is held until the answer is there. This tells how that stands.
  function tellDelivery(total, quote, seat) {
    const left = Number(quote.until) - Math.floor(Date.now() / 1000);
    const show = Number(quote.until) > 0 && total > 0 && (seat ? opened !== true : left < 0);
    $("late").hidden = !show;
    if (!show) return;
    const clock = left > 90 ? `${Math.ceil(left / 60)} minutes` : `${Math.max(left, 0)} seconds`;
    $("late-title").textContent = left >= 0 ? "Your money is safe" : "The seller did not deliver";
    $("late-say").textContent = left >= 0
      ? `The seller has not been paid. If the answer is not there in ${clock}, you can take everything back.`
      : "The contract has not paid the seller. It gives every buyer everything back.";
    $("refund").hidden = left >= -5 || !playMoney && !seat;
    $("refund").textContent = seat ? "Get my money back" : "Give the buyers their money back";
    if (left < 0) $("pay").hidden = true;
  }

  function tellBuy(total, quote, seat) {
    $("live").href = liveUrl(resource);
    tellDelivery(total, quote, seat);
    if (refunded) {
      big(0);
      $("number-label").textContent = "It cost you";
      $("say").replaceChildren("You paid, nothing came, and ", make("b", { textContent: "you got everything back." }));
      $("chart-title").textContent = "The seller did not deliver";
      $("invite").hidden = $("claim").hidden = true;
      return;
    }
    const next = seat && !fixed ? each(total) - each(total + 1) : 0;
    $("invite").hidden = !(seat && opened && next >= 50000);
    $("invite").textContent = `Invite one friend, get ${money(next)} ${assetCode} back`;
    if (seat) {
      const cost = Number(seat.paid - seat.back - seat.owed), back = Number(seat.back + seat.owed);
      if (mySeat) {
        const more = back - Number(mySeat.back + mySeat.owed);
        if (more > 0) toast(`${money(more)} ${assetCode} just came back to you`);
      }
      mySeat = seat;
      big(cost);
      $("say").replaceChildren(...(back > 0
        ? [`You paid ${money(seat.paid)}. `, make("b", { textContent: `${money(back)} came back.` }), " The number falls with every new buyer."]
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
    if (seat && Number(quote.until) && Number(quote.until) < Date.now() / 1000) $("say").replaceChildren("You can have all of it back.");
    $("chart-title").textContent = total ? `${people(total)} bought this` : "Nobody has bought this yet";
    // Refunds end with the first confirmed delivery. Whoever buys after that has to know it.
    if (terms.wait) $("promise").textContent = quote.print ? "The first buyers already have it. From here on there are no refunds." : promise;
    $("number-label").textContent = refunded ? "It cost you" : seat ? "It has cost you" : "Price now";
    $("more").hidden = !playMoney || !seat || fixed;
    $("more").textContent = "Send in 3 test buyers";
    tellGroup(total, seat);
    if (!seat && !myPledge && !opened && !(Number(quote.until) && Number(quote.until) < Date.now() / 1000)) $("pay").hidden = false;
    move(total, seat);
  }

  // ---- Buying.
  const say = (id, text, bad) => { $(id).hidden = false; $(id).textContent = text; $(id).classList.toggle("bad", Boolean(bad)); };
  async function busy(id, work, stay) {
    const buttons = [...document.querySelectorAll("button")];
    buttons.forEach((b) => { b.disabled = true; });
    try { await work(); if (!stay) say(id, ""); } catch (e) { say(id, e.message || String(e), true); }
    buttons.forEach((b) => { b.disabled = false; });
  }

  // A test buyer also opens what it bought. The first time, that makes the shop deliver.
  async function collectAs(pair) {
    const card = await L.proof(data.host, pair.publicKey(), L.signMessageWith(pair));
    await fetch(data.root + resource, { headers: { "PAYMENT-SIGNATURE": card, Accept: "application/json" }, cache: "no-store" }).catch(() => {});
  }

  async function friends(n) {
    const most = myPledge.most;
    // Nobody else is sent in once the group is complete and only waits to be bought.
    for (let i = 1; i <= n && myPledge && !ready(group, count); i++) {
      say("more-status", `Test person ${i} of ${n} is joining…`);
      const pair = await newPerson();
      await chain.join(terms, pair.publicKey(), most, L.signWith(pair));
      await refresh();
    }
  }

  async function robots(n) {
    for (let i = 1; i <= n; i++) {
      say("more-status", n === 1 ? "A test buyer is paying…" : `Test buyer ${i} of ${n} is paying…`);
      const pair = await newPerson();
      await chain.buy(terms, pair.publicKey(), L.signWith(pair));
      await refresh();
      await collectAs(pair);
    }
  }

  async function story() {
    const tell = async (text, wait = 2600) => { say("more-status", text); await L.sleep(calm ? 400 : wait); };
    const two = [];
    if (!count) {
      await tell(`Somebody needs this today and pays the full ${money(terms.price)}.`);
      await robots(1);
    }
    await tell("A second person buys. The first one gets money back.");
    await robots(1);
    await tell("Three more.");
    await robots(3);
    say("more-status", "Now two people buy at the same moment…");
    two.push(await newPerson(), await newPerson());
    await Promise.all(two.map((p) => chain.buy(terms, p.publicKey(), L.signWith(p))));
    await refresh();
    const n = count;
await tell(`Done. The first buyer went from ${money(terms.price)} to ${money(each(n))}.`, 9000);
  }

  async function cheat() {
    $("back").href = data.root + resource;
    $("contract").href = `${data.explorer}/contract/${offer.payTo}`;
    if (!playMoney) { $("all").hidden = true; say("status", "This works on the test network only."); return; }
    const t = terms, zero = "0".repeat(64);
    let honest = null, thief = null;
    const list = [
      ["Pay almost nothing", "Buy it for 0.0000001.", "buy", (v) => [v.address(thief), v.terms(t), v.i128(1), v.none()]],
      ["Take a refund without buying", "Ask for money that was never paid in.", "claim", (v) => [v.terms(t), v.address(thief)]],
      ["Pay with somebody else's money", "Name another account as the buyer and hope that nobody checks the signature.", "buy", (v) => [v.address(t.seller), v.terms(t), v.i128(t.price), v.none()]],
      ["Change the price afterwards", "Say that the price was 1 stroop all along, and ask for the difference.", "claim", (v) => [v.terms({ ...t, price: "1", floor: "0" }), v.address(honest)]],
      ["Say that it was delivered", "Release the seller's money without being the seller's server.", "deliver", (v) => [v.terms(fresh()), v.bytes(zero)]],
      ["Refund too early", "Pull all the money out before the seller's time is over.", "refund", (v) => [v.terms(t), v.u32(8)]],
      ["Charge more than the price", "Sell under terms where the floor is above the price.", "buy", (v) => [v.address(thief), v.terms({ ...t, floor: String(BigInt(t.price) + 1n) }), v.i128(BigInt(t.price) * 2n), v.none()]],
      ["Take money out of a group", "Leave a group in the name of somebody else.", "leave", (v) => [v.address(honest), v.terms(undelivered2)]],
      ["Start a group too early", "Make people buy who do not have enough company yet.", "start", (v) => [v.terms(undelivered2)]],
      ["Buy it twice", "Take two seats with one account.", "buy", (v) => [v.address(honest), v.terms(t), v.i128(t.price), v.none()], true],
    ];
    let undelivered = t, undelivered2 = t;
    const fresh = () => undelivered;
    const rows = list.map(([name, how]) => {
      const what = make("p", { className: "soft small", textContent: how }), badge = make("span", { className: "badge", textContent: "Not run" });
      $("attacks").append(make("tr", {}, make("td", {}, make("strong", { textContent: name })), make("td", {}, what), make("td", {}, badge)));
      return { what, badge, how };
    });
    $("all").onclick = () => busy("status", async () => {
      rows.forEach((r) => { r.what.textContent = r.how; r.badge.textContent = "Not run"; r.badge.className = "badge"; });
      say("status", "Making an honest buyer and a thief…");
      const [a, b] = [await newPerson(4n), await newPerson(4n)];
      honest = a.publicKey(); thief = b.publicKey();
      await chain.buy(t, honest, L.signWith(a));
      // Attack 5 needs an item that is sold and not delivered. Anybody can make one.
      undelivered = { ...t, wait: t.wait || 600, resource: L.hex(crypto.getRandomValues(new Uint8Array(32))) };
      await chain.buy(undelivered, honest, L.signWith(a));
      // Attacks 8 and 9 need somebody who waits for a group.
      undelivered2 = { ...undelivered, floor: "0", resource: L.hex(crypto.getRandomValues(new Uint8Array(32))) };
      await chain.join(undelivered2, honest, BigInt(t.price) / 2n + 1n, L.signWith(a));
      let stopped = 0;
      for (const [i, [name, , fn, args, asHonest]] of list.entries()) {
        say("status", `${i + 1} of ${list.length}: ${name}…`);
        const who = asHonest ? a : b;
        const r = await chain.attack(fn, args, who.publicKey(), L.signWith(who));
        const good = r.stopped && r.sure;
        stopped += good;
        rows[i].badge.className = `badge ${good ? "good" : "bad"}`;
        rows[i].badge.textContent = good ? "Blocked" : r.stopped ? "No answer" : "It worked";
        rows[i].what.replaceChildren(r.stopped ? `${r.why} ` : "That should not happen. ",
          ...(r.hash ? [make("a", { href: `${data.explorer}/tx/${r.hash}`, target: "_blank", rel: "noopener", textContent: "Transaction" })] : []));
      }
      say("status", `${stopped} of ${list.length} attacks blocked.`);
      await L.sleep(60);
      $("all").textContent = "Run again";
      $("all").dataset.stopped = stopped;
    }, true);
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
    if (r.status === 402) return false;
    $("pay").hidden = true;
    if (!r.ok) { await refresh(); return true; }
    await reveal(r);
    return true;
  }

  function lay(value, depth = 0) {
    // A list of small records: the first field is the name of each.
    const flat = (v) => v && typeof v === "object" && !Array.isArray(v) && Object.values(v).every((x) => typeof x !== "object");
    if (Array.isArray(value) && value.every(flat)) {
      return make("div", {}, ...value.map((v) => {
        const [[, title], ...rest] = Object.entries(v);
        return make("div", { className: "entry" }, make("strong", { textContent: title }), lay(Object.fromEntries(rest), depth + 1));
      }));
    }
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
    else {
      const end = { "application/pdf": "pdf", "image/png": "png", "image/jpeg": "jpg" }[type.split(";")[0]];
      const name = end ? `${$("title").textContent.replace(/[^\p{L}\p{N} ._-]+/gu, " ").replace(/ +/g, " ").trim() || "file"}.${end}` : resource.split("?")[0].split("/").pop() || "file";
      box.replaceChildren(make("p", { className: "soft filename", textContent: `${name}, ${(bytes.byteLength / 1e6).toFixed(bytes.byteLength < 1e5 ? 3 : 1)} MB` }),
        make("a", { className: "button", href: URL.createObjectURL(new Blob([bytes], { type })), download: name, textContent: "Save the file" }));
    }
    const print = L.hex(await L.sha256(bytes));
    // What the seller put on the ledger for everybody. Its own word would not be worth much.
    const known = (await chain.quote(terms).catch(() => ({}))).print;
    const promised = !file || file.sha256 === print;
    if (known || !promised) {
      const same = promised && L.hex(known) === print;
      $("same").textContent = same ? "Same copy as every buyer" : promised ? "Not the copy that others got" : "Not the file that was promised";
      $("same").className = `badge ${same ? "good" : "bad"}`;
    }
    $("pay").hidden = true;
    $("got").hidden = false;
    opened = true;
    await refresh();
  }

  const cheatUrl = `${data.root}/lumengate/cheat?resource=${encodeURIComponent(resource)}`;
  if (page === "cheat") return cheat();

  // ---- Start.
  $("title").textContent = data.offer.resource.description || site;
  document.title = `${$("title").textContent} · Lumengate`;
  if ($("sample") && offer.extra.preview) { $("sample-text").textContent = offer.extra.preview; $("sample").hidden = false; }
  $("more").hidden = true;

  if (page === "live") {
    const url = location.origin + data.root + resource;
    try {
      if (url.length > 700) throw new Error("no phone could read a code that dense");
      const code = window.qrcode(0, "M");
      code.addData(url); code.make();
      $("qr").innerHTML = code.createSvgTag({ cellSize: 4, margin: 0, scalable: true });
      $("qr").href = url;
    } catch {
      $("qr").hidden = true;
      $("qr-say").textContent = "Share this link";
      $("qr-say").nextElementSibling.textContent = "It is too long for a code to scan.";
    }
    $("url").textContent = url;
    $("robots").hidden = !playMoney;
    $("more").hidden = false;
    $("one").onclick = () => busy("more-status", () => robots(1));
    $("more").onclick = () => busy("more-status", () => robots(5));
    $("story").hidden = fixed;
    $("story").onclick = () => busy("more-status", story);
    $("cheat").href = cheatUrl;
    $("contract").href = `${data.explorer}/contract/${offer.payTo}`;
    watch();
    return;
  }

  $("cheat").href = cheatUrl;
  $("contract").href = `${data.explorer}/contract/${offer.payTo}`;
  promise = !terms.wait ? "" : `If nothing comes within ${terms.wait >= 120 ? `${Math.round(terms.wait / 60)} minutes` : `${terms.wait} seconds`} of the first sale, everybody gets everything back.`;
  $("promise").textContent = promise;
  if (file) {
    const kind = { "application/pdf": "PDF", "image/png": "PNG picture", "image/jpeg": "JPG picture" }[file.type] || "file";
    $("file-say").textContent = `A ${kind}, ${file.bytes < 1e6 ? `${Math.ceil(file.bytes / 1e3)} KB` : `${(file.bytes / 1e6).toFixed(1)} MB`}. The seller cannot swap it: its fingerprint is part of this link, and your browser checks it when the file arrives. That shows it is the same file, not that it is good.`;
    $("file-print").textContent = `SHA-256 ${file.sha256.slice(0, 16)}…${file.sha256.slice(-8)}`;
    $("file-print").title = file.sha256;
    $("file").hidden = false;
  }
  $("split").textContent = fixed ? "The payment goes through a contract on Stellar that has no owner."
    : `The seller gets ${money(terms.price)} from the first buyer${Number(terms.floor) ? ` and ${money(terms.floor)} from each later one` : " and nothing after that"}. A contract on Stellar with no owner splits the rest.`;
  $("test").hidden = !playMoney;
  if (playMoney) $("wallet").className = "full quiet";
  // With free test money as the obvious choice, tuck the other ways to pay behind a summary.
  // Where there is no test money (a real deployment), leave them open so a wallet is in sight.
  if ($("more-pay")) $("more-pay").open = !playMoney;
  $("more").onclick = () => busy("more-status", () => (myPledge ? friends(2) : robots(3)));

  // ---- Buying together.
  const suggestion = Number(terms.floor) + (Number(terms.price) - Number(terms.floor)) / 4.5;
  $("most").placeholder = String(Math.ceil(suggestion / 1e7) * 1e7 < each(1) ? Math.ceil(suggestion / 1e7) : money(suggestion));
  $("most-code").textContent = assetCode;
  $("most").oninput = limit;
  $("join").disabled = true;
  $("group").onsubmit = (e) => {
    e.preventDefault();
    if (!limit()) return;
    const most = Math.round(Number($("most").value.replace(",", ".")) * 1e7);
    joinWith(most, () => (playMoney ? testPerson() : varial()));
  };
  function joinWith(most, wallet) {
    return busy("status", async () => {
      const w = await wallet();
      say("status", "Locking your money in the contract…");
      await chain.join(terms, w.who, most, w.sign);
      card = await L.proof(data.host, w.who, w.signMessage);
      me = w.who;
      keep(PROOF_KEY, card);
      await refresh();
    });
  }
  L.hasPasskeys().then((yes) => {
    $("touch").hidden = !yes;
    $("touch-old").hidden = !yes || Boolean(recall(TOUCH_KEY));
  });
  const byTouch = (isNew) => {
    const most = Math.round(Number($("most").value.replace(",", ".")) * 1e7);
    if ($("pay").classList.contains("goal") && limit()) return joinWith(most, () => touch(isNew));
    return busy("status", async () => { const w = await touch(isNew); await purchase(w.who, w.sign, w.signMessage); });
  };
  $("touch").onclick = () => byTouch(!recall(TOUCH_KEY));
  $("touch-old").onclick = () => byTouch(false);
  $("start").onclick = () => busy("wait-status", async () => {
    const w = await buyerWallet("wait-status");
    await chain.start(terms, w.who, w.sign);
    await refresh();
  });
  $("leave").onclick = () => busy("wait-status", async () => {
    const w = await buyerWallet("wait-status");
    say("wait-status", "Taking your money back…");
    await chain.leave(terms, me, w.sign);
    toast("Your money is back");
    await refresh();
  });

  async function testPerson() {
    let pair = testWallet();
    if (!pair) {
      say("status", "Making you a test wallet with free test money…");
      pair = await chain.testPerson();
      keep(TEST_KEY, pair.secret());
    }
    if (dollars) {
      say("status", `Getting you test ${assetCode} for your test XLM…`);
      await funded(pair);
    }
    return { who: pair.publicKey(), sign: L.signWith(pair), signMessage: L.signMessageWith(pair) };
  }

  $("test").onclick = () => busy("status", async () => {
    const w = await testPerson();
    await purchase(w.who, w.sign, w.signMessage);
  });

  const signer = (pair) => ({ who: pair.publicKey(), sign: L.signWith(pair), signMessage: L.signMessageWith(pair) });

  // Whoever bought it here, in whatever way they paid.
  async function buyerWallet(where) {
    if (near()) return signer(near());
    if (recall(TOUCH_KEY) !== me) return varial();
    say(where, "Use your fingerprint or face…");
    touched = await L.passkey(false);
    if (touched.publicKey() !== me) throw new Error("That is another account. Choose the passkey that you paid with.");
    return signer(touched);
  }

  async function touch(isNew) {
    say("status", isNew ? "Your phone or computer asks for your fingerprint, face or PIN, maybe twice…" : "Use your fingerprint or face…");
    touched ||= await L.passkey(isNew);
    const who = touched.publicKey();
    keep(TOUCH_KEY, who);
    if (!(await chain.exists(who))) {
      if (!playMoney) throw new Error(`Your account is ${who}. Send it some XLM, then press the button again.`);
      say("status", "Giving your new account free test money…");
      await chain.testPerson(touched);
    }
    if (dollars && playMoney) { say("status", `Getting you test ${assetCode} for your test XLM…`); await funded(touched); }
    return signer(touched);
  }

  async function varial() {
    const f = window.freighterApi;
    say("status", "Looking for Varial…");
    if (!(await f.isConnected()).isConnected) throw new Error("Varial, the wallet that was called Freighter, is not installed in this browser. It is at varialwallet.com.");
    say("status", "Say yes to this site in Varial…");
    const access = await f.requestAccess();
    if (access.error) throw new Error("Varial did not share an account.");
    if ((await f.getNetworkDetails()).networkPassphrase !== data.passphrase) throw new Error("Varial is on another network. Switch it to the test network and try again.");
    const options = { networkPassphrase: data.passphrase, address: access.address };
    return {
      who: access.address,
      async sign(tx) {
        const r = await f.signTransaction(tx.toXDR(), options);
        if (r.error) throw new Error("The payment was not approved in Varial. Nothing was paid.");
        return r.signedTxXdr;
      },
      async signMessage(text) {
        const r = await f.signMessage(text, options);
        if (r.error || !r.signedMessage) throw new Error("Varial did not sign the message. You own it: press the button again to open it.");
        return typeof r.signedMessage === "string" ? r.signedMessage : btoa(String.fromCharCode(...r.signedMessage));
      },
    };
  }
  $("wallet").onclick = () => busy("status", async () => { const w = await varial(); await purchase(w.who, w.sign, w.signMessage); });

  async function share(text) {
    const url = location.origin + data.root + resource;
    try {
      if (navigator.share) await navigator.share({ title: $("title").textContent, text, url });
      else { await navigator.clipboard.writeText(url); toast("The link is copied"); }
    } catch { /* closed without sharing */ }
  }
  $("invite").onclick = () => share(`${$("title").textContent}: ${money(each(count + 1))} ${assetCode} now, and less for everyone with each new buyer.`);

  $("refund").onclick = () => busy("late-status", async () => {
    say("late-status", "Asking the contract for the money…");
    const pair = near() || (me ? null : testWallet() || (playMoney && await chain.testPerson()));
    const w = pair ? { who: pair.publicKey(), sign: L.signWith(pair) } : await buyerWallet("late-status");
    const had = Boolean(mySeat);
    for (let i = 0; i < 12 && Number((await chain.quote(terms)).buyers) > 0; i++) await chain.refund(terms, w.who, w.sign);
    if (had) { refunded = true; mySeat = null; toast("Everything came back to you"); }
    await refresh();
  });

  $("claim").onclick = () => busy("status", async () => {
    const w = await buyerWallet("status");
    await chain.claim(terms, me, w.who, w.sign);
    await refresh();
  });

  if (card) open().catch((e) => say("status", e.message, true));
  watch();
})();
