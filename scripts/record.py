"""Record the real running app with Chrome DevTools screencast, segment by segment.

Each segment becomes JPEG frames plus an ffconcat file with real frame durations, then a 30 fps
H.264 clip in media/raw/. Nothing is mocked: every frame is the live app (app/main.py) answering
with real CoinGecko data. Also writes media/src/marks.json (time offsets of key moments inside
each clip) and media/src/scenes.json (what was actually on screen: headline, table rows, snapshot time).

usage: python scripts/record.py [base_url] [segments,comma,separated] [raw_prefix]
segments: terminal start sol bonk flags observed humidifi method walk repo   (repo only when named)
"""
import asyncio, base64, json, subprocess, sys, time
from pathlib import Path
from playwright.async_api import async_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8794"
ONLY = set(sys.argv[2].split(",")) if len(sys.argv) > 2 and sys.argv[2] else None
PREFIX = sys.argv[3] if len(sys.argv) > 3 else ""
REPO_URL = "https://github.com/flokiweb3/hidden-cost-checker"
ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "media" / "raw"; SRC = ROOT / "media" / "src"
RAW.mkdir(parents=True, exist_ok=True); SRC.mkdir(parents=True, exist_ok=True)
MARKS = json.loads((SRC / "marks.json").read_text()) if (SRC / "marks.json").exists() else {}
SCENES = json.loads((SRC / "scenes.json").read_text()) if (SRC / "scenes.json").exists() else {}

CURSOR_JS = """
document.addEventListener('DOMContentLoaded', () => {
  if (document.getElementById('__cur')) return;
  const c = document.createElement('div'); c.id='__cur';
  Object.assign(c.style,{position:'fixed',left:'0',top:'0',width:'22px',height:'22px',margin:'-11px 0 0 -11px',
    borderRadius:'50%',border:'2px solid rgba(230,237,243,.85)',background:'rgba(255,181,71,.2)',
    boxShadow:'0 0 0 6px rgba(255,181,71,.08)',pointerEvents:'none',zIndex:99999,transition:'opacity .3s',opacity:'0'});
  document.documentElement.appendChild(c);
  addEventListener('mousemove', e => { c.style.opacity='1'; c.style.transform=`translate(${e.clientX}px,${e.clientY}px)`; }, true);
});
"""
SCROLL_JS = """
async ([sel, offset, ms]) => {
  const el = typeof sel === 'number' ? null : document.querySelector(sel);
  const start = scrollY;
  let target = el ? (start + el.getBoundingClientRect().top - offset) : sel;
  target = Math.max(0, Math.min(target, document.documentElement.scrollHeight - innerHeight));
  const t0 = performance.now();
  const ease = t => t < .5 ? 4*t*t*t : 1 - Math.pow(-2*t+2, 3)/2;
  await new Promise(res => { const step = now => { const t = Math.min(1,(now-t0)/ms);
    scrollTo(0, start + (target-start)*ease(t)); t < 1 ? requestAnimationFrame(step) : res(); }; requestAnimationFrame(step); });
}
"""
# spotlight CSS used while talking about one column / row
SPOT = {
  "obs": "#pool-table td:nth-child(10),#pool-table th:nth-child(10){background:rgba(255,181,71,.10)!important;box-shadow:inset 1px 0 0 rgba(255,181,71,.5),inset -1px 0 0 rgba(255,181,71,.5)}#pool-table th:nth-child(10){color:#ffb547}",
  "ge": "#pool-table td:nth-child(11),#pool-table th:nth-child(11){background:rgba(42,212,255,.10)!important;box-shadow:inset 1px 0 0 rgba(42,212,255,.5),inset -1px 0 0 rgba(42,212,255,.5)}#pool-table th:nth-child(11){color:#2ad4ff}",
  "fee": "#pool-table td:nth-child(4),#pool-table th:nth-child(4){background:rgba(255,181,71,.10)!important;box-shadow:inset 1px 0 0 rgba(255,181,71,.5),inset -1px 0 0 rgba(255,181,71,.5)}#pool-table th:nth-child(4){color:#ffb547}",
  "row": "#pool-table tr.spot td{background:rgba(255,181,71,.14)!important}#pool-table tr.spot td:first-child{box-shadow:inset 3px 0 0 #ffb547}",
}


async def center(page, sel, nth=0):
    return await page.evaluate("""([s,n]) => { const e=document.querySelectorAll(s)[n]; if(!e) return null;
      const r=e.getBoundingClientRect(); return [r.left+r.width/2, r.top+r.height/2]; }""", [sel, nth])

async def hover(page, sel, nth=0, steps=30, dx=0):
    c = await center(page, sel, nth)
    if c: await page.mouse.move(c[0] + dx, c[1], steps=steps)

async def click(page, sel, nth=0, steps=28):
    await hover(page, sel, nth, steps); await page.wait_for_timeout(260)
    await page.mouse.down(); await page.wait_for_timeout(70); await page.mouse.up()

async def scroll(page, sel, offset=24, ms=1400):
    await page.evaluate(SCROLL_JS, [sel, offset, ms])

async def ready(page, timeout=60000):
    await page.wait_for_selector("#results[data-state='ready']", timeout=timeout)
    await page.wait_for_timeout(500)

async def zoom(page, z):
    await page.evaluate(f"document.body.style.zoom='{z}'"); await page.wait_for_timeout(400)

async def spot(page, name, on=True):
    js = """([id, css, on]) => { let s=document.getElementById('__spot_'+id);
      if(!on){ if(s) s.remove(); return; } if(!s){ s=document.createElement('style'); s.id='__spot_'+id; document.head.appendChild(s);} s.textContent=css; }"""
    await page.evaluate(js, [name, SPOT[name], on])

async def snap(page, label):
    """Record what is on screen: headline, snapshot time and every ranked/flagged row."""
    d = await page.evaluate("""() => {
      const t = s => (document.querySelector(s)||{}).innerText || '';
      const rows = [...document.querySelectorAll('#pool-table tbody tr')].map(r => [...r.children].map(c => c.innerText.replace(/\\s+/g,' ').trim()));
      const fl = [...document.querySelectorAll('#flag-table tbody tr')].map(r => [...r.children].map(c => c.innerText.replace(/\\s+/g,' ').trim()));
      return {headline: t('#headline'), snapshot: t('#gen'), kpis: [...document.querySelectorAll('.kpi')].map(k => k.innerText.replace(/\\s+/g,' ').trim()),
              size: document.querySelector('#size-input').value, side: document.querySelector('#side .on').dataset.side, rows, flagged: fl}; }""")
    SCENES[PREFIX + label] = d
    (SRC / "scenes.json").write_text(json.dumps(SCENES, indent=1))


class Rec:
    def __init__(self, page): self.page = page
    async def start(self, name):
        self.name, self.frames, self.marks = PREFIX + name, [], {}
        self.cdp = await self.page.context.new_cdp_session(self.page)
        def on(p):
            self.frames.append((p["metadata"]["timestamp"], p["data"]))
            asyncio.ensure_future(self.cdp.send("Page.screencastFrameAck", {"sessionId": p["sessionId"]}))
        self.cdp.on("Page.screencastFrame", on)
        self.t0 = time.time()
        await self.cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 95, "maxWidth": 1920, "maxHeight": 1080, "everyNthFrame": 1})
    def mark(self, label): self.marks[label] = round(time.time() - self.t0, 2)
    async def stop(self):
        t1 = time.time()
        await self.cdp.send("Page.stopScreencast"); await asyncio.sleep(0.2)
        d = RAW / self.name; d.mkdir(exist_ok=True)
        for f in d.glob("*.jpg"): f.unlink()
        fr = sorted(self.frames)
        lines = ["ffconcat version 1.0"]
        for i, (ts, data) in enumerate(fr):
            p = d / f"{i:05d}.jpg"; p.write_bytes(base64.b64decode(data))
            nxt = fr[i + 1][0] if i + 1 < len(fr) else t1
            start = max(ts, self.t0) if i == 0 else ts
            lines += [f"file '{p.name}'", f"duration {max(0.001, nxt - start):.4f}"]
        lines.append(f"file '{(len(fr)-1):05d}.jpg'")
        (d / "list.ffconcat").write_text("\n".join(lines) + "\n")
        out = RAW / f"{self.name}.mp4"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(d / "list.ffconcat"),
                        "-vf", "fps=30,scale=1920:1080:flags=lanczos,format=yuv420p", "-c:v", "libx264", "-crf", "14", "-preset", "medium",
                        "-t", f"{t1 - self.t0:.3f}", str(out)], check=True)
        MARKS[self.name] = self.marks
        (SRC / "marks.json").write_text(json.dumps(MARKS, indent=1))
        print(f"{self.name}: {len(fr)} frames over {t1 - self.t0:.1f}s ({len(fr) / (t1 - self.t0):.1f} fps captured) marks={self.marks}", flush=True)


async def fresh(page, z=1.0):
    await page.goto(BASE + "/", wait_until="networkidle")
    await page.wait_for_selector("#presets [data-preset='SOL']", timeout=60000)
    await page.add_style_tag(content="html{scrollbar-width:none}::-webkit-scrollbar{display:none}")
    await zoom(page, z); await scroll(page, 0, ms=10)
    await page.mouse.move(1500, 700); await page.wait_for_timeout(500)


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome",
                                    args=["--no-sandbox", "--hide-scrollbars", "--force-color-profile=srgb"])
        ctx = await b.new_context(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
        await ctx.add_init_script(CURSOR_JS)
        page = await ctx.new_page()
        r = Rec(page)
        want = lambda n: ONLY is None or n in ONLY

        if want("terminal"):
            await page.goto(BASE + "/static/terminal-demo.html", wait_until="networkidle")
            await r.start("terminal")
            await page.wait_for_selector("body[data-done='1']", timeout=90000)
            await page.wait_for_timeout(2500)
            await r.stop()

        if want("start"):
            await fresh(page)
            await r.start("start")
            await page.wait_for_timeout(1200)
            for pre in ("SOL", "JUP", "BONK", "WIF"):
                await hover(page, f"#presets [data-preset='{pre}']", steps=24); await page.wait_for_timeout(500)
            await hover(page, "#sizes [data-size='10000']", steps=26); await page.wait_for_timeout(500)
            await hover(page, "#side-sell", steps=20); await page.wait_for_timeout(400)
            await hover(page, "#side-buy", steps=14); await page.wait_for_timeout(900)
            await r.stop()

        if want("sol"):
            await fresh(page, 1.0)
            await r.start("sol")
            await page.wait_for_timeout(900)
            await click(page, "#presets [data-preset='SOL']"); await ready(page)
            r.mark("sol1k_ready"); await snap(page, "sol1k")
            await page.wait_for_timeout(1500)
            await hover(page, "#headline", steps=26); await page.wait_for_timeout(1700)
            for i in (0, 1, 5): await hover(page, "#pool-table tbody tr", i, steps=20, dx=-300); await page.wait_for_timeout(750)
            r.mark("sol1k_end")
            await click(page, "#sizes [data-size='10000']"); await ready(page)
            r.mark("sol10k_ready"); await snap(page, "sol10k")
            await page.wait_for_timeout(1500)
            await hover(page, "#headline", steps=26); await page.wait_for_timeout(1700)
            for i in (0, 1, 7, 8): await hover(page, "#pool-table tbody tr", i, steps=20, dx=-300); await page.wait_for_timeout(800)
            r.mark("sol10k_end")
            await r.stop()

        if want("bonk"):
            await fresh(page, 1.0)
            await r.start("bonk")
            await page.wait_for_timeout(600)
            await click(page, "#presets [data-preset='BONK']"); await ready(page)
            await click(page, "#sizes [data-size='10000']"); await ready(page)
            r.mark("bonk_ready"); await snap(page, "bonk10k")
            await page.wait_for_timeout(1400)
            await hover(page, "#headline", steps=26); await page.wait_for_timeout(2600)
            for i in (0, 1, 4): await hover(page, "#pool-table tbody tr", i, steps=20, dx=-300); await page.wait_for_timeout(900)
            await hover(page, "#pool-table tbody tr", 11, steps=24, dx=-300); await page.wait_for_timeout(1400)
            r.mark("bonk_end")
            await r.stop()

        if want("flags"):
            await fresh(page, 1.0)
            await click(page, "#presets [data-preset='SOL']"); await ready(page)
            await click(page, "#sizes [data-size='10000']"); await ready(page)
            await page.mouse.move(1500, 160)
            await r.start("flags")
            await page.wait_for_timeout(1000)
            await click(page, "#all-pairs"); await ready(page)
            r.mark("flags_ready"); await snap(page, "sol10k_allpairs")
            await page.wait_for_timeout(1300)
            await scroll(page, "#flag-panel", 150, ms=2000)
            r.mark("flags_scrolled")
            for i in range(4): await hover(page, "#flag-table tbody tr", i, steps=18, dx=-350); await page.wait_for_timeout(1100)
            await page.wait_for_timeout(900)
            await r.stop()

        if want("fee"):
            await fresh(page, 1.0)
            await click(page, "#presets [data-preset='SOL']"); await ready(page)
            await click(page, "#sizes [data-size='10000']"); await ready(page)
            await page.mouse.move(1500, 500)
            await r.start("fee")
            await page.wait_for_timeout(900)
            await spot(page, "fee"); r.mark("fee_on")
            for i in (0, 2, 4): await hover(page, "#pool-table tbody tr", i, steps=18, dx=-250); await page.wait_for_timeout(900)
            await page.wait_for_timeout(1500)
            await r.stop()

        if want("observed"):
            await fresh(page, 1.0)
            await click(page, "#presets [data-preset='SOL']"); await ready(page)
            await click(page, "#sizes [data-size='10000']"); await ready(page)
            await page.mouse.move(1500, 500)
            await r.start("observed")
            await page.wait_for_timeout(800)
            await spot(page, "obs"); r.mark("obs_on")
            for i in (0, 1, 4): await hover(page, "#pool-table tbody tr", i, steps=18, dx=450); await page.wait_for_timeout(1300)
            await spot(page, "obs", False); await spot(page, "ge"); r.mark("ge_on")
            for i in (0, 1): await hover(page, "#pool-table tbody tr", i, steps=18, dx=550); await page.wait_for_timeout(1200)
            await page.wait_for_timeout(600)
            await r.stop()

        if want("humidifi"):
            await fresh(page, 1.0)
            await click(page, "#presets [data-preset='SOL']"); await ready(page)
            await click(page, "#sizes [data-size='10000']"); await ready(page)
            await snap(page, "humidifi")
            idx = await page.evaluate("""() => [...document.querySelectorAll('#pool-table tbody tr')].findIndex(r => r.innerText.includes('Humidifi'))""")
            assert idx >= 0, "Humidifi row not present in the live data right now"
            await page.evaluate("(i) => document.querySelectorAll('#pool-table tbody tr')[i].classList.add('spot')", idx)
            await page.mouse.move(1500, 300)
            await r.start("humidifi")
            await page.wait_for_timeout(900)
            await spot(page, "row"); r.mark("row_on")
            await hover(page, "#pool-table tbody tr", idx, steps=30, dx=-380); await page.wait_for_timeout(2400)
            await hover(page, "#pool-table tbody tr", idx, steps=20, dx=220); await page.wait_for_timeout(2400)
            await hover(page, "#pool-table tbody tr", idx, steps=20, dx=600); await page.wait_for_timeout(2400)
            await r.stop()

        if want("method"):
            await fresh(page, 1.0)
            await click(page, "#presets [data-preset='SOL']"); await ready(page)
            await scroll(page, ".p-note", 160, ms=10)
            await page.mouse.move(1500, 300)
            await r.start("method")
            await page.wait_for_timeout(1000)
            await hover(page, ".isnot div", 0, steps=30); await page.wait_for_timeout(2400)
            await hover(page, ".isnot div", 1, steps=30); await page.wait_for_timeout(2400)
            await hover(page, ".foot .attr", 1, steps=30); await page.wait_for_timeout(1800)
            await r.stop()

        if want("walk"):
            await fresh(page, 1.0)
            await r.start("walk")
            await page.wait_for_timeout(800)
            await click(page, "#presets [data-preset='SOL']"); await ready(page)
            await click(page, "#sizes [data-size='10000']"); await ready(page)
            r.mark("walk_sol"); await snap(page, "walk_sol10k")
            await hover(page, "#headline", steps=24); await page.wait_for_timeout(2400)
            await click(page, "#presets [data-preset='JUP']"); await ready(page)
            r.mark("walk_jup"); await snap(page, "walk_jup10k")
            await hover(page, "#headline", steps=24); await page.wait_for_timeout(2400)
            await click(page, "#presets [data-preset='WIF']"); await ready(page)
            r.mark("walk_wif"); await snap(page, "walk_wif10k")
            await hover(page, "#headline", steps=24); await page.wait_for_timeout(2400)
            await r.stop()

        if ONLY is not None and "repo" in ONLY:
            gh = await ctx.new_page()
            await gh.goto(REPO_URL, wait_until="networkidle"); await gh.wait_for_timeout(1500)
            await gh.add_style_tag(content="html{scrollbar-width:none}::-webkit-scrollbar{display:none}")
            await gh.mouse.move(1300, 420)
            rr = Rec(gh)
            await rr.start("repo")
            await gh.wait_for_timeout(1400)
            await hover(gh, "a[title='README.md']", steps=30); await gh.wait_for_timeout(900)
            await scroll(gh, "article.markdown-body", 90, ms=1800); await gh.wait_for_timeout(1500)
            await scroll(gh, "article.markdown-body h2:nth-of-type(2)", 140, ms=2000); await gh.wait_for_timeout(1800)
            await scroll(gh, "article.markdown-body h2:nth-of-type(4)", 140, ms=2000); await gh.wait_for_timeout(1500)
            await rr.stop()
        await b.close()

asyncio.run(main())
