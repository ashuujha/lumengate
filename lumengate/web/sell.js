(() => {
  "use strict";
  const data = JSON.parse(document.getElementById("data").textContent), L = window.Lumengate, S = window.StellarBase;
  const $ = (id) => document.getElementById(id);
  const TEST_KEY = `lumengate test wallet ${data.passphrase}`;
  const say = (text, bad) => { $("status").textContent = text; $("status").classList.toggle("bad", Boolean(bad)); };
  const number = (id) => Number($(id).value.replace(",", "."));
  const short = (n) => n.toLocaleString("en-US", { maximumFractionDigits: 2 });

  let withGoal = true;
  function sum() {
    const p = number("price"), f = number("floor"), t = number("total"), g = number("goal");
    if (withGoal) {
      $("sum").textContent = !(t > 0) ? "" : !(Number.isInteger(g) && g >= 2 && g <= 20) ? "A goal is 2 to 20 buyers."
        : `Nobody pays until ${g} people are in. Then each pays ${short(t / g)} and you get ${short(t)}. Every buyer after that lowers the price for all of them.`;
    } else {
      $("sum").textContent = p > 0 && f >= 0 && f <= p
        ? `With 10 buyers you earn ${short(p + 9 * f)} and each of them has paid ${short(f + (p - f) / 10)}.` : "";
    }
  }
  function mode(goal) {
    withGoal = goal;
    $("f-goal").hidden = !goal; $("f-fall").hidden = goal;
    $("m-goal").classList.toggle("on", goal); $("m-fall").classList.toggle("on", !goal);
    $("m-goal").setAttribute("aria-pressed", goal); $("m-fall").setAttribute("aria-pressed", !goal);
    sum();
  }
  $("m-goal").onclick = () => mode(true);
  $("m-fall").onclick = () => mode(false);
  for (const id of ["price", "floor", "total", "goal"]) $(id).oninput = sum;
  sum();

  async function busy(work) {
    const buttons = [...document.querySelectorAll("button")];
    buttons.forEach((b) => { b.disabled = true; });
    try { await work(); } catch (e) { say(e.message || String(e), true); }
    buttons.forEach((b) => { b.disabled = false; });
  }

  $("mine").hidden = !data.friendbot;
  $("mine").onclick = () => busy(async () => {
    let secret = null;
    try { secret = localStorage.getItem(TEST_KEY); } catch { /* private window */ }
    let pair = secret && S.Keypair.fromSecret(secret);
    if (!pair) {
      say("Making a test account…");
      pair = await L.connect({ rpc: data.rpc, passphrase: data.passphrase, contract: data.contract, friendbot: data.friendbot }).testPerson();
      try { localStorage.setItem(TEST_KEY, pair.secret()); } catch { /* then it lasts until the page closes */ }
    }
    $("pay_to").value = pair.publicKey();
    say("");
  });

  $("form").onsubmit = (e) => {
    e.preventDefault();
    busy(async () => {
      say("Making the link…");
      const form = Object.fromEntries(["title", "text", "price", "floor", "pay_to", "preview"].map((k) => [k, $(k).value]));
      if (withGoal) Object.assign(form, { price: $("total").value, floor: "0", goal: $("goal").value.trim() });
      form.price = form.price.replace(",", "."); form.floor = form.floor.replace(",", ".");
      const r = await fetch(`${data.root}/lumengate/sell`, { method: "POST", body: JSON.stringify(form) });
      const made = await r.json().catch(() => ({ error: "The shop had a problem. Try again." }));
      if (!r.ok) throw new Error(made.error);
      say("");
      $("url").textContent = made.url;
      $("see").href = data.root + made.resource;
      $("live").href = `${data.root}/lumengate/live?resource=${encodeURIComponent(made.resource)}`;
      $("form").hidden = true;
      $("done").hidden = false;
      $("copy").onclick = async () => {
        try { await navigator.clipboard.writeText(made.url); $("copy").textContent = "Copied"; } catch { getSelection().selectAllChildren($("url")); }
      };
    });
  };
})();
