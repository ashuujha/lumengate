(() => {
  "use strict";
  const data = JSON.parse(document.getElementById("data").textContent), L = window.Lumengate, S = window.StellarBase;
  const $ = (id) => document.getElementById(id);
  const TEST_KEY = `lumengate test wallet ${data.passphrase}`;
  const say = (text, bad) => { $("status").textContent = text; $("status").classList.toggle("bad", Boolean(bad)); };
  const number = (id) => Number($(id).value.replace(",", "."));
  const short = (n) => n.toLocaleString("en-US", { maximumFractionDigits: 2 });

  function sum() {
    const p = number("price"), f = number("floor");
    $("sum").textContent = p > 0 && f >= 0 && f <= p
      ? `With 10 buyers you earn ${short(p + 9 * f)} and each of them has paid ${short(f + (p - f) / 10)}.` : "";
  }
  $("price").oninput = $("floor").oninput = sum;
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
      const form = Object.fromEntries(["title", "text", "price", "floor", "pay_to"].map((k) => [k, $(k).value]));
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
