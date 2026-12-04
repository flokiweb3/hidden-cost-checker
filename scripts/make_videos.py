"""Edit the real recordings (media/raw/*.mp4) into silent 1920x1080 H.264 videos (demo, post4, post5, post6).

Cards and captions are rendered with Pillow in the dashboard's style; ffmpeg does the rest.
Every number on a card is read from media/src/scenes.json, i.e. exactly what the live app showed
while recording (with its snapshot time). Everything else on screen is the live recording itself.
"""
import json, subprocess, sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
RAW, ASSETS, BUILD, OUT = ROOT/"media/raw", ROOT/"media/assets", ROOT/"media/build", ROOT/"media"
BUILD.mkdir(parents=True, exist_ok=True)
W, H, FPS = 1920, 1080, 30
BG = (7, 9, 12); PANEL = (14, 19, 26); LINE = (26, 34, 45); LINE2 = (35, 46, 59)
FG = (230, 237, 243); FG2 = (154, 167, 180); FG3 = (93, 107, 121)
MINT = (0, 229, 160); CYAN = (42, 212, 255); AMBER = (255, 181, 71)
INTER = str(ROOT/"static/fonts/Inter-Variable.ttf"); MONO = str(ROOT/"static/fonts/JetBrainsMono-Variable.ttf")

_fc = {}
def font(kind, size, wght=400):
    k = (kind, size, wght)
    if k not in _fc:
        f = ImageFont.truetype(INTER if kind == "i" else MONO, size)
        try:
            axes = f.get_variation_axes()
            vals = []
            for a in axes:
                n = a["name"].decode() if isinstance(a["name"], bytes) else str(a["name"])
                vals.append(min(max(size, a["minimum"]), a["maximum"]) if "ptical" in n else wght)
            f.set_variation_by_axes(vals)
        except Exception:
            pass
        _fc[k] = f
    return _fc[k]

def tw(d, s, f): return d.textlength(s, font=f)

def wrap(d, text, f, maxw):
    out = []
    for para in text.split("\n"):
        line = ""
        for w in para.split(" "):
            t = (line + " " + w).strip()
            if tw(d, t, f) <= maxw: line = t
            else: out.append(line); line = w
        out.append(line)
    return out

LOGO = Image.open(ROOT/"static/brand/coingecko-api-lockup-dark.png").convert("RGBA")

def badge(img, x_right=W-48, y_bottom=H-40, opaque=True):
    """'Data by CoinGecko API' badge with the official logo."""
    d = ImageDraw.Draw(img)
    f = font("i", 17, 500)
    lg = LOGO.resize((int(LOGO.width*26/LOGO.height), 26), Image.LANCZOS)
    label = "Data by"
    w = int(tw(d, label, f)) + 12 + lg.width + 32; h = 46
    x0, y0 = x_right - w, y_bottom - h
    if opaque:
        d.rounded_rectangle([x0, y0, x0+w, y0+h], 10, fill=(10, 13, 18, 235), outline=LINE2 + (255,))
    d.text((x0+16, y0+h/2), label, font=f, fill=FG2, anchor="lm")
    img.alpha_composite(lg, (int(x0+16+tw(d, label, f)+12), int(y0+(h-lg.height)/2)))

def brandmark(img, x=72, y=64):
    d = ImageDraw.Draw(img)
    for i, (hh, c) in enumerate([(30, AMBER+(130,)), (20, AMBER+(255,)), (10, MINT+(255,))]):
        d.rectangle([x+i*11, y+30-hh, x+i*11+7, y+30], fill=c)
    f = font("m", 22, 700)
    d.text((x+46, y+15), "HIDDEN", font=f, fill=FG, anchor="lm")
    x2 = x+46+tw(d, "HIDDEN ", f)+4
    d.text((x2, y+15), "COST", font=f, fill=AMBER, anchor="lm")
    d.text((x2+tw(d, "COST ", f)+4, y+15), "CHECKER", font=f, fill=FG, anchor="lm")

def background():
    img = Image.new("RGBA", (W, H), BG + (255,))
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0)); g = ImageDraw.Draw(glow)
    g.ellipse([1150, -500, 2500, 500], fill=(255, 181, 71, 26)); g.ellipse([-500, 600, 700, 1500], fill=(0, 229, 160, 22))
    glow = glow.filter(ImageFilter.GaussianBlur(160)); img.alpha_composite(glow)
    grid = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(grid)
    for x in range(0, W, 64): d.line([(x, 0), (x, H)], fill=(255, 255, 255, 9))
    for y in range(0, H, 64): d.line([(0, y), (W, y)], fill=(255, 255, 255, 9))
    img.alpha_composite(grid)
    return img

def save(img, name):
    p = BUILD/name; img.save(p); return p

# ------------------------------------------------------------------ cards ----
def card(name, eyebrow, title, body=(), rows=(), mono_rows=False, foot=None, title_size=84, accent=MINT, cta=None):
    bg = background(); brandmark(bg); badge(bg)
    txt = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(txt)
    x, maxw = 140, 1500
    blocks_h = 0
    fe, ft, fb = font("m", 22, 600), font("i", title_size, 700), font("i", 36, 400)
    tl = wrap(d, title, ft, maxw)
    bl = [l for b in body for l in (wrap(d, b, fb, 1400) + [""])]
    fr = font("m" if mono_rows else "i", 28 if mono_rows else 32, 500)
    est = 40 + len(tl)*int(title_size*1.12) + 30 + len(bl)*50 + len(rows)*62 + (90 if cta else 0)
    y = max(210, (H - est)//2)
    d.rectangle([x, y+6, x+6, y+28], fill=accent)
    d.text((x+22, y+17), eyebrow, font=fe, fill=accent, anchor="lm"); y += 72
    for l in tl:
        d.text((x, y), l, font=ft, fill=FG); y += int(title_size*1.12)
    y += 44
    for l in bl:
        if l: d.text((x, y), l, font=fb, fill=FG2)
        y += 50 if l else 18
    for r in rows:
        d.rounded_rectangle([x, y+8, x+10, y+18], 2, fill=CYAN)
        d.text((x+32, y), r, font=fr, fill=FG); y += 62
    if cta:
        y += 18
        fc = font("m", 34, 600); w = tw(d, cta, fc) + 60
        d.rounded_rectangle([x, y, x+w, y+74], 12, fill=(0, 229, 160, 28), outline=MINT+(255,), width=2)
        d.text((x+30, y+37), cta, font=fc, fill=MINT, anchor="lm"); y += 74
    if foot:
        d.text((x, H-150), foot, font=font("m", 20, 400), fill=FG3)
    return save(bg, f"{name}_bg.png"), save(txt, f"{name}_txt.png")

def caption(name, eyebrow, head, sub=None, inset=False):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
    fe, fh, fs = font("m", 19, 600), font("i", 34, 600), font("m", 19, 400)
    maxw = 1180
    hl = wrap(d, head, fh, maxw); sl = wrap(d, sub, fs, maxw) if sub else []
    w = int(max([tw(d, eyebrow, fe)] + [tw(d, l, fh) for l in hl] + [tw(d, l, fs) for l in sl])) + 64
    h = 30 + 26 + len(hl)*44 + (12 + len(sl)*28 if sl else 0) + 26
    x0, y0 = 48, H - 40 - h
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0)); ImageDraw.Draw(shadow).rounded_rectangle([x0, y0+10, x0+w, y0+h+10], 14, fill=(0, 0, 0, 150))
    img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(18)))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([x0, y0, x0+w, y0+h], 14, fill=(9, 12, 17, 238), outline=LINE2+(255,))
    d.rectangle([x0, y0+18, x0+4, y0+h-18], fill=MINT)
    y = y0 + 28
    d.text((x0+32, y), eyebrow, font=fe, fill=MINT); y += 34
    for l in hl: d.text((x0+32, y), l, font=fh, fill=FG); y += 44
    if sl:
        y += 8
        for l in sl: d.text((x0+32, y), l, font=fs, fill=CYAN); y += 28
    badge(img)
    return save(img, f"{name}_cap.png")

# ------------------------------------------------------------------ ffmpeg ----
X264 = ["-c:v", "libx264", "-preset", "slow", "-crf", "16", "-profile:v", "high", "-level", "4.1",
        "-pix_fmt", "yuv420p", "-r", str(FPS), "-g", "60", "-bf", "2", "-movflags", "+faststart", "-an"]
FADE = 0.35

def run(args): subprocess.run(["ffmpeg", "-y", "-loglevel", "error"] + args, check=True)

def seg_card(name, dur, bg, txt):
    out = BUILD/f"seg_{name}.mp4"
    fc = (f"[0:v]format=rgba[b];[1:v]format=rgba,fade=t=in:st=0.15:d=0.6:alpha=1[t];"
          f"[b][t]overlay=0:0:format=auto,fade=t=in:st=0:d={FADE},fade=t=out:st={dur-FADE}:d={FADE},format=yuv420p[v]")
    run(["-loop", "1", "-t", str(dur), "-framerate", str(FPS), "-i", str(bg),
         "-loop", "1", "-t", str(dur), "-framerate", str(FPS), "-i", str(txt),
         "-filter_complex", fc, "-map", "[v]", "-t", str(dur)] + X264 + [str(out)])
    return out

def seg_rec(name, src, ss, dur, cap, inset=False):
    out = BUILD/f"seg_{name}.mp4"
    if inset:
        bgp = save(background(), f"{name}_insetbg.png")
        fc = (f"[1:v]format=rgba[b];[0:v]crop=1640:960:140:60,scale=1476:864:flags=lanczos[s];"
              f"[b][s]overlay=222:36[m];[2:v]format=rgba,fade=t=in:st=0.4:d=0.5:alpha=1[c];"
              f"[m][c]overlay=0:0,fade=t=in:st=0:d={FADE},fade=t=out:st={dur-FADE}:d={FADE},format=yuv420p[v]")
        inputs = ["-ss", str(ss), "-t", str(dur), "-i", str(RAW/f"{src}.mp4"),
                  "-loop", "1", "-t", str(dur), "-framerate", str(FPS), "-i", str(bgp)]
    else:
        fc = (f"[0:v]fps={FPS},format=rgba[s];[1:v]format=rgba,fade=t=in:st=0.4:d=0.5:alpha=1[c];"
              f"[s][c]overlay=0:0,fade=t=in:st=0:d={FADE},fade=t=out:st={dur-FADE}:d={FADE},format=yuv420p[v]")
        inputs = ["-ss", str(ss), "-t", str(dur), "-i", str(RAW/f"{src}.mp4")]
    run(inputs + ["-loop", "1", "-t", str(dur), "-framerate", str(FPS), "-i", str(cap),
                  "-filter_complex", fc, "-map", "[v]", "-t", str(dur)] + X264 + [str(out)])
    return out

def concat(segs, outname):
    lst = BUILD/f"{outname}.txt"
    lst.write_text("".join(f"file '{s}'\n" for s in segs))
    out = OUT/outname
    run(["-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", "-movflags", "+faststart", str(out)])
    return out

# ------------------------------------------------------------------ facts ----
# Cards only quote numbers the live app showed on screen while recording (media/src/scenes.json).
import re
SC = json.loads((ROOT/"media/src/scenes.json").read_text())
HACK = "superteam.fun/earn/hackathon/long-tail"
REPO = "github.com/flokiweb3/hidden-cost-checker"
LIVE = "hidden-cost-checker.vercel.app"

def best(scene):
    m = re.search(r"Cheapest for a (\$[\d,]+) (buy|sell) of (.+?): (.+?), est\. (\$[\d,\.]+) \(([\d\.]+)%\)", SC[scene]["headline"])
    return dict(size=m[1], side=m[2], token=m[3], pool=m[4], cost=m[5], pct=m[6])

def busiest(scene):
    m = re.search(r"busiest pool by 24h volume, (.+?), is est\. (\$[\d,\.]+): (\$[\d,\.]+) more", SC[scene]["headline"])
    return dict(pool=m[1], cost=m[2], more=m[3])

def hm():
    sc = SC["live-humidifi"]
    r = next(r for r in sc["rows"] if "Humidifi" in r[1])
    t = sc["snapshot"].replace("snapshot ", "").replace(" UTC", "")
    return dict(reserve=r[4], vol=r[5], impact=r[6], gap=r[9].split(" bps")[0], pairs=r[9].split(" bps ")[1].split(" pairs")[0],
                when=f"{t[:10]}, {t[11:16]} UTC", vs=r[2])

def when(scene):
    t = SC[scene]["snapshot"].replace("snapshot ", "").replace(" UTC", "")
    return f"{t[:10]}, {t[11:16]} UTC"

def lesson_card(name, dur=10):
    h = hm()
    return seg_card(name, dur, *card(name, "ONE HONEST LESSON", "Reported liquidity isn't trade depth.",
        [f"Humidifi {h['vs']} reports a {h['reserve']} reserve. It traded {h['vol']} in 24h.",
         f"A constant-product model says a $10,000 buy costs {h['impact']} there. Recent real trades show an observed buy/sell gap of {h['gap']} bps ({h['pairs']} matched pairs, typical trade size).",
         "So the app marks it “estimate unreliable” instead of trusting the reserve."],
        foot=f"Observed {h['when']} · /onchain/…/pools/multi · /pools/{{pool}}/trades · details in BUILDLOG.md", title_size=76, accent=AMBER))

# ------------------------------------------------------------------ scripts ----
def demo():
    s1, s10, bk = best("live-sol1k"), best("live-sol10k"), best("live-bonk10k")
    S = []
    S.append(seg_card("d01", 6, *card("d01", "LONG TAIL HACKATHON · TRADING & FINANCIAL MARKETS", "Hidden Cost Checker",
        ["See what a Solana swap really costs, pool by pool, before you trade."], title_size=110,
        foot="Built on 4 Dec 2026 during the hackathon · CoinGecko API + Solana onchain data")))
    S.append(seg_card("d02", 8, *card("d02", "THE PROBLEM", "The price you see isn't what you pay.",
        ["A quote shows one price. Your trade also moves the pool, pays a fee, and some pools report liquidity that isn't really there.",
         "Who it's for: anyone swapping Solana tokens who wants to compare pools before they click."])))
    S.append(seg_card("d03", 7, *card("d03", "WHAT I BUILT", "Pick a token and a size. See the cost in every pool.", [],
        rows=["Top pools by 24h volume, from CoinGecko onchain data",
              "Estimated price impact for your trade size, labelled as an estimate",
              "Observed buy/sell gap from real recent trades in each pool",
              "Suspicious pools flagged. API key stays on the server."], title_size=70)))
    S.append(seg_rec("d04", "terminal", 0, 13.0, caption("d04", "STEP 0 · FIRST API CALLS",
        "Pools sorted by 24h volume. Then: what fee does each pool charge?",
        "/onchain/…/tokens/{mint}/pools  →  /pools/multi  ·  key passed as $COINGECKO_API_KEY"), inset=True))
    S.append(seg_rec("d05", "live-start", 0.3, 6.5, caption("d05", "LIVE · " + LIVE.upper(),
        "One-click presets. Mints come from CoinGecko, not from memory.", "/coins/list?include_platform=true")))
    S.append(seg_rec("d06", "live-sol", 2.0, 9.0, caption("d06", "SOL · $1,000 BUY",
        f"Cheapest: {s1['pool']}, est. {s1['cost']} ({s1['pct']}%)", "estimate · constant-product model · not a quote")))
    S.append(seg_rec("d07", "live-sol", 11.2, 10.6, caption("d07", "SOL · $10,000 BUY",
        f"Ten times the size, est. {s10['cost']} ({s10['pct']}%) in the cheapest pool", "the priciest ranked pool is a different story")))
    S.append(seg_rec("d08", "live-bonk", 3.2, 11.0, caption("d08", "BONK · $10,000 BUY",
        f"Best pool: est. {bk['cost']} ({bk['pct']}%). The busiest pool isn't the cheapest.", "thin pools get expensive fast")))
    S.append(seg_rec("d09", "live-fee", 0.2, 5.6, caption("d09", "POOL FEE",
        "CoinGecko reports a pool fee for very few pools", "when it's null the app says “not reported”. It never fills one in.")))
    S.append(seg_rec("d10", "live-flags", 0.3, 10.5, caption("d10", "FLAGGED POOLS · NOT RANKED",
        "Reserve under $1,000 but tens of millions in volume", "also flagged: reserve over 2× the token's total, tiny volume vs huge liquidity")))
    S.append(seg_rec("d11", "live-observed", 0.2, 8.8, caption("d11", "OBSERVED BUY/SELL GAP",
        "From real recent trades: buys vs sells within 30 seconds", "typical trade size, includes fees and spread · needs 20+ pairs")))
    S.append(seg_rec("d12", "live-humidifi", 0.2, 8.5, caption("d12", "WHEN THE MODEL IS WRONG",
        "Tiny reported reserve, huge volume: marked “estimate unreliable”", "Humidifi SOL / USDC")))
    S.append(lesson_card("d13"))
    S.append(seg_card("d14", 7, *card("d14", "HOW SOLANA IS USED", "Every token, pool and trade is Solana onchain data.", [],
        rows=["Tokens are identified by SPL mint address",
              "Pools are Solana DEX pools: Orca, Raydium, Meteora and more",
              "Trades are real onchain swaps", "network = solana on every call"], title_size=68)))
    S.append(seg_card("d15", 9, *card("d15", "UNDER THE HOOD", "8 CoinGecko endpoints, one cached backend", [],
        rows=["/coins/list?include_platform=true     /search",
              "/onchain/networks/solana/tokens/multi/{mints}",
              "/onchain/networks/solana/tokens/{mint}",
              "/onchain/networks/solana/tokens/{mint}/info",
              "/onchain/networks/solana/tokens/{mint}/pools",
              "/onchain/networks/solana/pools/multi/{addresses}",
              "/onchain/networks/solana/pools/{pool}/trades"], mono_rows=True, title_size=60)))
    S.append(seg_rec("d16", "live-repo", 0.5, 9.0, caption("d16", "PUBLIC REPO", "README, endpoints table, BUILDLOG and tests", REPO)))
    S.append(seg_card("d17", 9, *card("d17", "LIVE · LONG TAIL HACKATHON", "Try it. Read it. Build on it.", [],
        rows=["Live   " + LIVE, "Repo   " + REPO, "Event  " + HACK], mono_rows=True, title_size=72,
        foot="Estimates, not quotes · Not financial advice · Data by CoinGecko API")))
    return concat(S, "hidden-cost-checker-demo.mp4")

def post4():
    S = []
    S.append(seg_card("a01", 4, *card("a01", "BUILDING IN PUBLIC · PROJECT 2, DAY 1", "Hidden Cost Checker",
        ["The hidden cost of a Solana swap."], title_size=110)))
    S.append(seg_card("a02", 5, *card("a02", "THE IDEA", "The price you see isn't what you pay.",
        ["I want to see what a swap costs, pool by pool, before I click."], title_size=84)))
    S.append(seg_rec("a03", "terminal", 0, 12.5, caption("a03", "FIRST API CALLS",
        "Pools sorted by 24h volume. Then the fee: null.",
        "/onchain/…/tokens/{mint}/pools  ·  /pools/multi"), inset=True))
    S.append(seg_rec("a04", "live-sol", 2.2, 6.0, caption("a04", "FIRST SCREEN", "Live data, cached backend, key stays on the server")))
    S.append(seg_card("a05", 4, *card("a05", "LONG TAIL HACKATHON", "Building on Solana with CoinGecko data.", [], title_size=72, cta=HACK)))
    return concat(S, "hidden-cost-checker-x-post4.mp4")

def post5():
    s1, s10, bk, bz = best("live-sol1k"), best("live-sol10k"), best("live-bonk10k"), busiest("live-bonk10k")
    S = []
    S.append(seg_card("b01", 3.5, *card("b01", "BUILDING IN PUBLIC · IT WORKS", "Same token. Different pool. Different cost.",
        ["Hidden Cost Checker, live on CoinGecko data."], title_size=84)))
    S.append(seg_rec("b02", "live-sol", 3.0, 5.2, caption("b02", "SOL · $1,000 BUY", f"Cheapest: {s1['pool']}, est. {s1['cost']} ({s1['pct']}%)", "estimate, not a quote")))
    S.append(seg_rec("b03", "live-sol", 11.4, 6.4, caption("b03", "SOL · $10,000 BUY", f"Est. {s10['cost']} ({s10['pct']}%) in the cheapest pool")))
    S.append(seg_rec("b04", "live-bonk", 3.4, 9.0, caption("b04", "BONK · $10,000 BUY", f"Best pool: est. {bk['cost']} ({bk['pct']}%)",
        f"busiest pool by volume: est. {bz['cost']}, {bz['more']} more")))
    S.append(seg_card("b05", 5, *card("b05", "THE NUMBERS ON SCREEN", "Cost depends on the pool, and on the size.", [],
        rows=[f"SOL, {s1['size']} buy: est. {s1['cost']} ({s1['pct']}%)",
              f"SOL, {s10['size']} buy: est. {s10['cost']} ({s10['pct']}%)",
              f"BONK, {bk['size']} buy: est. {bk['cost']} ({bk['pct']}%) at best"], mono_rows=True, title_size=64,
        foot=f"Observed {when('live-bonk10k')} · estimates, not quotes")))
    S.append(seg_rec("b06", "live-flags", 0.3, 6.5, caption("b06", "FLAGGED POOLS", "Reserve under $1,000, tens of millions in volume: not ranked")))
    S.append(seg_card("b07", 3.5, *card("b07", "ESTIMATE, NOT A QUOTE", "Not financial advice. Just the cost, side by side.", [], title_size=62, cta=HACK)))
    return concat(S, "hidden-cost-checker-x-post5.mp4")

def post6():
    S = []
    S.append(seg_card("c01", 3.5, *card("c01", "BUILDING IN PUBLIC · SHIPPED", "Hidden Cost Checker is live.",
        ["See what a Solana swap really costs, pool by pool. Real CoinGecko data."], title_size=92)))
    S.append(seg_rec("c02", "live-walk", 3.6, 14.6, caption("c02", "LIVE · " + LIVE.upper(),
        "SOL, JUP, WIF: pick a token, see the cost in every pool", "FastAPI on Vercel → cached CoinGecko Pro API → this page")))
    S.append(seg_rec("c03", "live-repo", 0.5, 4.0, caption("c03", "PUBLIC REPO", "Code, README and BUILDLOG on GitHub", REPO)))
    S.append(seg_rec("c04", "live-humidifi", 0.2, 5.0, caption("c04", "THE LESSON", "Reported liquidity isn't trade depth", "Humidifi SOL / USDC")))
    S.append(lesson_card("c05", 8))
    S.append(seg_card("c06", 6, *card("c06", "LIVE · LONG TAIL HACKATHON", "Try it. Read it. Build on it.", [],
        rows=["Live   " + LIVE, "Repo   " + REPO, "Event  " + HACK], mono_rows=True, title_size=72,
        foot="Estimates, not quotes · Not financial advice · Data by CoinGecko API")))
    return concat(S, "hidden-cost-checker-x-post6.mp4")

if __name__ == "__main__":
    which = sys.argv[1:] or ["demo", "post4", "post5", "post6"]
    for w in which: print(globals()[w]())
