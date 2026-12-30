"""Films the demo from the live site. Needs Xvfb, ffmpeg, Chrome and playwright.

    xvfb-run -s "-screen 0 1920x1300x24" python scripts/film.py out/
"""
import os
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = os.environ.get("BASE", "https://lumengate.vercel.app")
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "film")
OUT.mkdir(exist_ok=True)
scenes: list[Path] = []
top = 0  # height of the browser's own bar, which stays out of the picture

LOOK = """
#cap{position:fixed;left:0;right:0;bottom:0;height:128px;display:flex;align-items:center;justify-content:center;z-index:99999;
 font:450 38px/1.25 Geist,system-ui;letter-spacing:-.02em;color:#f2f5f4;text-align:center;background:linear-gradient(transparent,#0b0d0e 42%);padding:22px 80px 0}
#cap b{color:#8df0c6;font-weight:550}
.tap{position:fixed;z-index:99998;width:64px;height:64px;margin:-32px;border-radius:50%;border:4px solid #fff;pointer-events:none;animation:tap .75s ease-out forwards}
@keyframes tap{from{transform:scale(1.5);opacity:0}35%{opacity:1}to{transform:scale(.55);opacity:0}}
"""
STAGE = """
<style>@font-face{font-family:Geist;src:url(/lumengate/web/geist.woff2);font-weight:100 900}
html,body{margin:0;height:100%;background:#0b0d0e;overflow:hidden}
.laptop{position:absolute;left:56px;top:44px;width:1290px;height:890px;border:1px solid #2c3536;border-radius:18px;overflow:hidden}
.phone{position:absolute;right:76px;top:44px;width:412px;height:890px;border:10px solid #232a2b;border-radius:48px;overflow:hidden;box-sizing:content-box;box-shadow:0 30px 80px #000}
iframe{border:0;width:100%;height:100%;background:#0b0d0e}</style>
<div class="laptop"><iframe name="laptop" src="LIVE"></iframe></div><div class="phone"><iframe name="phone" src="ITEM"></iframe></div>
"""


@contextmanager
def scene(name: str, speed: float = 1):
    path = OUT / f"{len(scenes):02d}-{name}.mp4"
    raw = OUT / f"raw-{name}.mkv"
    camera = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "x11grab", "-draw_mouse", "0", "-framerate", "30", "-video_size", "1920x1080",
         "-i", f"{os.environ['DISPLAY']}+0,{top}", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "10", str(raw)], stdin=subprocess.PIPE)
    time.sleep(.5)
    try:
        yield
    finally:
        camera.communicate(b"q")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "0.4", "-i", str(raw), "-vf", f"setpts=PTS/{speed},fps=30,format=yuv420p",
                    "-c:v", "libx264", "-preset", "medium", "-crf", "18", str(path)], check=True)
    raw.unlink()
    scenes.append(path)


def caption(page, html: str) -> None:
    page.evaluate("""([css, html]) => {
      if (!document.getElementById('look')) { const s = document.createElement('style'); s.id = 'look'; s.textContent = css; document.head.append(s); }
      let c = document.getElementById('cap');
      if (!c) { c = document.createElement('div'); c.id = 'cap'; document.body.append(c); }
      c.innerHTML = '<span>' + html + '</span>';
      c.animate([{opacity: 0}, {opacity: 1}], 350);
    }""", [LOOK, html])


def bigger(page, part: str = "main", size: float = 1.4) -> None:
    page.evaluate("([part, size]) => { document.querySelector(part).style.zoom = size; }", [part, size])


def tap(target) -> None:
    target.scroll_into_view_if_needed()
    target.evaluate("""(e, css) => {
      const d = e.ownerDocument;
      if (!d.getElementById('look')) { const s = d.createElement('style'); s.id = 'look'; s.textContent = css; d.head.append(s); }
      const r = e.getBoundingClientRect(), t = d.createElement('div');
      t.className = 'tap'; t.style.left = r.left + r.width / 2 + 'px'; t.style.top = r.top + r.height / 2 + 'px';
      d.body.append(t); setTimeout(() => t.remove(), 800);
    }""", LOOK)
    time.sleep(.4)
    target.click()


with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome", headless=False, ignore_default_args=["--enable-automation"], args=[
        "--window-size=1920,1167", "--window-position=0,0", "--hide-scrollbars", "--no-sandbox", "--disable-infobars", "--test-type"])
    page = browser.new_context(no_viewport=True, bypass_csp=True).new_page()

    page.goto(BASE)
    top = page.evaluate("outerHeight - innerHeight")
    page.context.new_cdp_session(page).send("Emulation.setDeviceMetricsOverride", {"width": 1920, "height": 1080, "deviceScaleFactor": 1, "mobile": False})
    page.wait_for_timeout(2000)
    with scene("title"):
        page.wait_for_timeout(1300)
        caption(page, "One price for the whole class. <b>On Stellar.</b>")
        page.wait_for_timeout(4000)
    bigger(page, "#how", 1.3)
    page.evaluate("document.querySelector('#how').scrollIntoView({block: 'center', behavior: 'instant'})")
    page.wait_for_timeout(300)
    with scene("idea"):
        caption(page, "Today, everyone pays the full price for the same thing.")
        page.wait_for_timeout(3600)
        caption(page, "Here, each new buyer <b>pays the earlier ones back.</b>")
        page.wait_for_timeout(5200)

    page.goto(BASE + "/new")
    page.wait_for_timeout(1500)
    live = page.url
    item = page.locator("#url").inner_text()
    page.goto(BASE + "/lumengate/health")  # an empty page on the same address, for the two frames
    page.evaluate("(html) => { document.documentElement.innerHTML = '<head></head><body></body>'; document.body.innerHTML = html; }", STAGE.replace("LIVE", live).replace("ITEM", item))
    page.wait_for_timeout(5000)
    phone, laptop = page.frame("phone"), page.frame("laptop")
    laptop.evaluate("document.querySelector('.title').style.display = 'none'")
    with scene("first"):
        caption(page, "Left: the seller's live view. Right: your phone. <b>Real payments on testnet.</b>")
        page.wait_for_timeout(3600)
        caption(page, "You are the first buyer. You pay the full <b>10 XLM.</b>")
        page.wait_for_timeout(1500)
        tap(phone.locator("#test"))
        phone.wait_for_selector("#got:not([hidden])", timeout=60_000)
        laptop.wait_for_function("document.querySelectorAll('.col:not(.ghost)').length >= 1", timeout=30_000)
        phone.evaluate("scrollTo({top: 0, behavior: 'smooth'})")
        page.wait_for_timeout(2000)

    def robots(button: str, count: int, words: str, name: str, speed: float) -> None:
        with scene(name, speed):
            caption(page, words)
            page.wait_for_timeout(int(1200 * speed))
            laptop.evaluate("(b) => document.querySelector(b).click()", button)
            laptop.wait_for_function(f"document.querySelectorAll('.col:not(.ghost)').length >= {count} && !document.querySelector('#one').disabled", timeout=150_000)
            page.wait_for_timeout(int(3600 * speed))
    robots("#one", 2, "Somebody else buys. <b>4.5 XLM comes straight back to you.</b>", "second", 1.3)
    robots("#more", 7, "Five more buy, sped up. Everyone ends up paying the same.", "crowd", 3)
    with scene("same"):
        caption(page, "You paid 10. After seven buyers it has cost you <b>2.29.</b>")
        page.wait_for_timeout(4200)

    page.goto(BASE + "/notes")
    bigger(page)
    page.wait_for_timeout(2500)
    with scene("alone", 1.2):
        caption(page, "A student sells her exam notes. <b>She wants 30, from ten classmates.</b>")
        page.wait_for_timeout(4200)
        caption(page, "Nobody goes first. Each one joins for 3.")
        page.wait_for_timeout(2200)
        tap(page.locator("#join"))
        page.wait_for_selector("#wait:not([hidden])", timeout=60_000)
        page.evaluate("scrollTo({top: 0, behavior: 'smooth'})")
        caption(page, "Your money waits in the contract. <b>You can leave at any time.</b>")
        page.wait_for_timeout(3800)
    with scene("group", 7):
        caption(page, "Nine classmates join, sped up.")
        for _ in range(6):
            if page.evaluate("!document.querySelector('#got').hidden"):
                break
            page.evaluate("document.querySelector('#more').click()")
            page.wait_for_timeout(1500)
            page.wait_for_function("!document.querySelector('#more').disabled || !document.querySelector('#got').hidden", timeout=150_000)
        page.wait_for_selector("#got:not([hidden])", timeout=90_000)
    with scene("bought"):
        page.evaluate("scrollTo({top: 0, behavior: 'smooth'})")
        people = page.evaluate("document.querySelectorAll('.col:not(.ghost)').length")
        each = page.evaluate("Math.round(Number(document.querySelector('#number').dataset.n) / 1e5) / 100")
        caption(page, f"The group is complete. <b>All {people} have the notes, for {each:g} each. She has her 30.</b>")
        page.wait_for_timeout(4600)

    page.goto(BASE + "/lumengate/sell")
    page.wait_for_timeout(1000)
    page.click("#mine")
    page.wait_for_function("document.querySelector('#pay_to').value.length === 56", timeout=60_000)
    with scene("sell", 1.2):
        caption(page, "Anybody can sell. No code, no account.")
        page.wait_for_timeout(1200)
        page.locator("#title").press_sequentially("Notes for the networks exam", delay=45)
        page.locator("#text").press_sequentially("TCP opens with SYN, SYN-ACK, ACK.", delay=35)
        page.wait_for_timeout(800)
        page.evaluate("scrollTo({top: 400, behavior: 'smooth'})")
        page.wait_for_timeout(900)
        tap(page.locator("#make"))
        page.wait_for_selector("#done:not([hidden])", timeout=60_000)
        caption(page, "One link to share. <b>The money goes to you.</b>")
        page.wait_for_timeout(3600)

    # Chrome's own test device stands in for the finger. Everything else is as on a phone.
    finger = page.context.new_cdp_session(page)
    finger.send("WebAuthn.enable")
    finger.send("WebAuthn.addVirtualAuthenticator", {"options": {
        "protocol": "ctap2", "ctap2Version": "ctap2_1", "transport": "internal", "hasResidentKey": True, "hasUserVerification": True,
        "isUserVerified": True, "hasPrf": True, "automaticPresenceSimulation": True}})
    page.goto(BASE + "/report/paid-apis-on-stellar?room=" + os.urandom(3).hex())
    bigger(page)
    page.wait_for_timeout(2500)
    with scene("finger", 1.5):
        caption(page, "No wallet, no seed phrase. <b>Pay with your fingerprint.</b>")
        page.wait_for_timeout(3000)
        tap(page.locator("#touch"))
        page.wait_for_selector("#got:not([hidden])", timeout=90_000)
        page.evaluate("scrollTo({top: 0, behavior: 'smooth'})")
        caption(page, "The finger opens a real Stellar account. <b>Nothing is stored.</b> (Test finger in this film)")
        page.wait_for_timeout(5200)

    page.goto(BASE + "/never")
    bigger(page)
    page.wait_for_timeout(2500)
    with scene("never", 1.5):
        caption(page, "What if the seller never delivers?")
        page.wait_for_timeout(2500)
        tap(page.locator("#test"))
        page.wait_for_selector("#late:not([hidden])", timeout=60_000)
        caption(page, "The contract holds the money. <b>The seller gets nothing yet.</b>")
        page.wait_for_timeout(4800)
    caption(page, "Nothing comes. <b>Waiting for the time limit, sped up.</b>")
    with scene("wait", 14):
        page.wait_for_selector("#refund:not([hidden])", timeout=120_000)
    with scene("refund"):
        caption(page, "Time is up. The buyer takes <b>everything back.</b>")
        page.wait_for_timeout(1800)
        tap(page.locator("#refund"))
        page.wait_for_function("document.querySelector('#say').textContent.includes('everything back')", timeout=60_000)
        page.wait_for_timeout(3200)

    page.goto(live.replace("/live?", "/cheat?"))
    bigger(page, size=1.25)
    page.wait_for_timeout(2000)
    with scene("attacks", 4):
        caption(page, "Ten attacks on the real contract, sped up.")
        page.wait_for_timeout(4000)
        tap(page.locator("#all"))
        page.wait_for_function("document.querySelector('#all').dataset.stopped", timeout=150_000)
    blocked = page.locator("#status").inner_text()
    with scene("blocked"):
        caption(page, f"<b>{blocked}</b>")
        page.wait_for_timeout(3400)

    page.goto(BASE)
    page.wait_for_timeout(1500)
    bigger(page, "#sell")
    page.evaluate("document.querySelector('#sell').scrollIntoView({block: 'center', behavior: 'instant'})")
    with scene("code"):
        caption(page, "For developers it is one line of code. <b>AI agents can buy together too.</b>")
        page.wait_for_timeout(5000)
    if page.evaluate("!document.querySelector('#numbers').hidden"):
        page.evaluate("document.querySelector('#numbers').scrollIntoView({block: 'center', behavior: 'instant'})")
        with scene("numbers"):
            caption(page, "Every number comes from the ledger. <b>Check it yourself.</b> (Our own tests included)")
            page.wait_for_timeout(5000)
    page.evaluate("scrollTo({top: 0, behavior: 'instant'})")
    with scene("end"):
        caption(page, "<b>lumengate.vercel.app</b>")
        page.wait_for_timeout(4000)
    browser.close()

# The story of the notes comes first. Whoever watches ten seconds has seen the idea.
FIRST = ["alone", "group", "bought", "title"]
scenes.sort(key=lambda s: FIRST.index(s.stem[3:]) if s.stem[3:] in FIRST else 99)
(OUT / "list.txt").write_text("".join(f"file '{s.name}'\n" for s in scenes))
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-i", str(OUT / "list.txt"), "-c", "copy", "-movflags", "+faststart",
                str(OUT / "lumengate-demo.mp4")], check=True)
