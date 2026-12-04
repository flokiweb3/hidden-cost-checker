"""Hidden Cost Checker backend.

Calls the CoinGecko Pro API server-side only. The API key is read from the
environment (or a local .env file) and is never sent to the browser, logged
or returned in any response.

Nothing here is invented: every number shown comes from a CoinGecko endpoint,
or is arithmetic on those numbers and is labelled as an estimate.
"""
from __future__ import annotations

import asyncio
import os
import re
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent.parent
BASE_URL = "https://pro-api.coingecko.com/api/v3"
NETWORK = "solana"

# CoinGecko coin ids for the one-click presets. Mints are resolved at runtime
# from /coins/list?include_platform=true, never hard-coded.
PRESET_IDS = [
    ("wrapped-solana", "SOL"),
    ("jupiter-exchange-solana", "JUP"),
    ("bonk", "BONK"),
    ("dogwifcoin", "WIF"),
]
POOLS_ANALYSED = 12      # top pools by 24h volume that get a full analysis
TRADE_POOLS = POOLS_ANALYSED  # every analysed pool gets a /trades call
MIN_SIZE, MAX_SIZE = 1.0, 10_000_000.0
MINT_RE = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")
# DEX ids whose liquidity is concentrated or non-constant-product, so a
# constant-product estimate is only a rough guide.
CONCENTRATED = ("clmm", "dlmm", "whirlpool", "orca", "meteora", "v3", "v4", "humidifi", "lifinity", "goonfi", "tessera", "solfi")


def _load_dotenv() -> None:
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def _clean_secret(value: str | None) -> str:
    """Strip whitespace and a single layer of surrounding quotes from an env value."""
    v = (value or "").strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in {"'", '"'}:
        v = v[1:-1].strip()
    return v


_load_dotenv()
API_KEY = _clean_secret(os.environ.get("COINGECKO_API_KEY"))


class UpstreamAuthFailed(Exception):
    """CoinGecko rejected the API key (HTTP 401)."""


class NotFound(Exception):
    """CoinGecko has no such token / pool (HTTP 404)."""


app = FastAPI(title="Hidden Cost Checker", docs_url=None, redoc_url=None)


@app.exception_handler(UpstreamAuthFailed)
async def _auth_failed(_r, _e) -> JSONResponse:
    return JSONResponse(
        {"error": "upstream_auth_failed",
         "message": "CoinGecko rejected the API key (HTTP 401). Check that COINGECKO_API_KEY is the correct Pro/Analyst key, with no extra spaces, quotes or newlines, then redeploy."},
        status_code=502)


@app.exception_handler(NotFound)
async def _not_found(_r, _e) -> JSONResponse:
    return JSONResponse(
        {"error": "token_not_found",
         "message": "CoinGecko has no onchain data for that Solana token address. Check the mint, or pick a preset."},
        status_code=404)


def _no_key() -> JSONResponse:
    return JSONResponse(
        {"error": "key_not_configured",
         "message": "COINGECKO_API_KEY is not set on the server. Add it in your host's environment variables and redeploy."},
        status_code=503)


# ---------------------------------------------------------------- cache ----
_cache: dict[str, tuple[float, Any]] = {}
_locks: dict[str, asyncio.Lock] = {}
_stats = {"upstream_calls": 0, "cache_hits": 0, "errors": 0}
_client: httpx.AsyncClient | None = None


def client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(
            base_url=BASE_URL,
            headers={"x-cg-pro-api-key": API_KEY, "accept": "application/json"},
            timeout=20.0,
        )
    return _client


async def cg(path: str, params: dict | None = None, ttl: int = 60, optional: bool = False) -> Any:
    """GET a CoinGecko endpoint with a TTL cache. Serves stale data on error.

    optional=True returns None instead of raising when the endpoint fails.
    """
    key = path + "?" + "&".join(f"{k}={v}" for k, v in sorted((params or {}).items()))
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < ttl:
        _stats["cache_hits"] += 1
        return hit[1]
    lock = _locks.setdefault(key, asyncio.Lock())
    async with lock:
        hit = _cache.get(key)
        if hit and time.time() - hit[0] < ttl:
            _stats["cache_hits"] += 1
            return hit[1]
        try:
            _stats["upstream_calls"] += 1
            r = await client().get(path, params=params)
            if r.status_code == 401:
                raise UpstreamAuthFailed()
            if r.status_code == 404:
                raise NotFound()
            r.raise_for_status()
            data = r.json()
            _cache[key] = (time.time(), data)
            return data
        except (UpstreamAuthFailed, NotFound):
            if optional:
                return None
            raise
        except Exception as exc:  # never include headers (key) in errors
            _stats["errors"] += 1
            if hit:
                return hit[1]
            if optional:
                return None
            raise RuntimeError(f"CoinGecko request failed: {type(exc).__name__}") from None


# --------------------------------------------------------------- helpers ----
def f(v: Any) -> float | None:
    try:
        x = float(v)
        return x if x == x else None
    except (TypeError, ValueError):
        return None


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def ts(s: str) -> float:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def token_brief(t: dict | None) -> dict:
    a = (t or {}).get("attributes", {})
    return {"address": a.get("address"), "symbol": a.get("symbol"), "name": a.get("name"),
            "image": a.get("image_url"), "coingecko_coin_id": a.get("coingecko_coin_id")}


async def coin_platforms() -> dict[str, str]:
    """CoinGecko coin id -> Solana mint, from /coins/list?include_platform=true."""
    data = await cg("/coins/list", {"include_platform": "true"}, ttl=3600)
    return {c["id"]: c["platforms"]["solana"] for c in data if (c.get("platforms") or {}).get("solana")}


# ----------------------------------------------------------- core maths ----
def impact_pct(size: float, reserve_usd: float) -> float:
    """Constant-product price impact for swapping `size` USD into a pool.

    Assumes the pool's reserve_in_usd is split 50/50, so the side being paid
    in holds reserve/2. Execution price is worse than spot by size/(r + size).
    """
    r = reserve_usd / 2
    return size / (r + size) * 100


def observed(trades: list[dict], token: str, side: str) -> dict | None:
    """What recent real trades in this pool actually executed at.

    Execution price = counter-token paid per 1 token. For every buy we compare
    its price with the sells that landed within 30 seconds of it, then take the
    median. Pairing trades in time cancels most market movement. The gap still
    includes the pool fee and impact of the *typical* trade, not of your size.
    """
    buys, sells, sizes, times = [], [], [], []
    for t in trades:
        a = t["attributes"]
        if a.get("is_anomalous"):
            continue
        fa, ta = f(a.get("from_token_amount")), f(a.get("to_token_amount"))
        vol = f(a.get("volume_in_usd"))
        if not fa or not ta:
            continue
        when = ts(a["block_timestamp"])
        if a.get("to_token_address") == token:      # someone bought the token
            buys.append((when, fa / ta))
        elif a.get("from_token_address") == token:  # someone sold it
            sells.append((when, ta / fa))
        else:
            continue
        sizes.append(vol or 0)
        times.append(when)
    n = len(buys) + len(sells)
    if n < 10:
        return None
    gaps = []
    for when, p in buys:
        near = [sp for st, sp in sells if abs(st - when) <= 30]
        if len(near) >= 2:
            m = statistics.median(near)
            gaps.append((p - m) / ((p + m) / 2) * 1e4)
    return {
        "trades": n, "buys": len(buys), "sells": len(sells),
        "window_seconds": int(max(times) - min(times)),
        "median_trade_usd": statistics.median(sizes),
        "largest_trade_usd": max(sizes),
        "trades_at_least_size": None,
        "gap_bps": statistics.median(gaps) if len(gaps) >= 20 else None,
        "gap_pairs": len(gaps),
    }


def pool_flags(reserve: float | None, vol24: float | None, token_total_reserve: float | None) -> list[dict]:
    """Suspicious-pool checks. severity 'exclude' pools are never ranked."""
    flags: list[dict] = []
    if reserve is None:
        flags.append({"code": "reserve_unreliable", "severity": "exclude", "text": "CoinGecko reports no usable reserve for this pool, so no impact estimate is possible."})
    elif reserve < 1000:
        flags.append({"code": "reserve_unreliable", "severity": "exclude", "text": "Reported reserve is under $1,000, so any impact estimate is meaningless."})
    else:
        if token_total_reserve and reserve > 2 * token_total_reserve:
            flags.append({"code": "reserve_gt_2x_token", "severity": "exclude", "text": f"Reported reserve is {reserve / token_total_reserve:.1f}x the token's total reserve across Solana pools."})
        if vol24 is not None and reserve > 100_000 and vol24 < 0.001 * reserve:
            flags.append({"code": "tiny_volume_vs_liquidity", "severity": "exclude", "text": "24h volume is under 0.1% of reported liquidity."})
        if vol24 and vol24 > 100 * reserve:
            flags.append({"code": "volume_gt_100x_reserve", "severity": "caution",
                          "text": f"24h volume is {vol24 / reserve:,.0f}x the reported reserve. The reserve figure probably is not the depth you can trade against (proprietary or concentrated liquidity), so the estimate likely overstates impact."})
    return flags


async def analyse(mint: str, size: float, side: str, all_pairs: bool) -> dict:
    tok, info, pools = await asyncio.gather(
        cg(f"/onchain/networks/{NETWORK}/tokens/{mint}", ttl=60),
        cg(f"/onchain/networks/{NETWORK}/tokens/{mint}/info", ttl=300, optional=True),
        cg(f"/onchain/networks/{NETWORK}/tokens/{mint}/pools",
           {"sort": "h24_volume_usd_desc", "include": "base_token,quote_token,dex", "page": 1}, ttl=45),
    )
    ta = tok["data"]["attributes"]
    token_total_reserve = f(ta.get("total_reserve_in_usd"))
    inc = {i["id"]: i for i in pools.get("included", [])}
    rows = pools.get("data", [])
    listed_n = len(rows)

    cand = []
    hidden_unlisted = 0
    for p in rows:
        rel = p["relationships"]
        b = inc.get(rel["base_token"]["data"]["id"]); q = inc.get(rel["quote_token"]["data"]["id"])
        is_base = (b or {}).get("attributes", {}).get("address") == mint
        counter = q if is_base else b
        c_brief = token_brief(counter)
        if not all_pairs and not c_brief.get("coingecko_coin_id"):
            hidden_unlisted += 1
            continue
        cand.append((p, is_base, c_brief, inc.get(rel["dex"]["data"]["id"])))
        if len(cand) >= POOLS_ANALYSED:
            break

    addrs = [p["attributes"]["address"] for p, *_ in cand]
    detail_task = cg(f"/onchain/networks/{NETWORK}/pools/multi/{','.join(addrs)}", ttl=45, optional=True) if addrs else asyncio.sleep(0, result=None)
    trade_tasks = [cg(f"/onchain/networks/{NETWORK}/pools/{a}/trades", ttl=30, optional=True) for a in addrs[:TRADE_POOLS]]
    detail, *trades = await asyncio.gather(detail_task, *trade_tasks)
    details = {d["attributes"]["address"]: d["attributes"] for d in (detail or {}).get("data", [])}

    out = []
    for i, (p, is_base, counter, dex) in enumerate(cand):
        a = p["attributes"]; d = details.get(a["address"], {})
        reserve = f(a.get("reserve_in_usd")); vol24 = f((a.get("volume_usd") or {}).get("h24"))
        fee = f(d.get("pool_fee_percentage"))
        dex_id = p["relationships"]["dex"]["data"]["id"]
        conc = any(k in dex_id.lower() for k in CONCENTRATED)
        flags = pool_flags(reserve, vol24, token_total_reserve)
        imp = impact_pct(size, reserve) if reserve and reserve >= 1000 else None
        total = (imp + (fee or 0)) if imp is not None else None
        obs = observed(trades[i]["data"], mint, side) if i < len(trades) and trades[i] else None
        if obs:
            obs["trades_at_least_size"] = sum(1 for t in trades[i]["data"] if (f(t["attributes"].get("volume_in_usd")) or 0) >= size)
        out.append({
            "address": a["address"], "name": a.get("name"), "dex_id": dex_id,
            "dex": (dex or {}).get("attributes", {}).get("name") or dex_id,
            "counter": counter, "token_is_base": is_base,
            "created_at": a.get("pool_created_at"),
            "reserve_usd": reserve, "volume_24h_usd": vol24,
            "txns_24h": (a.get("transactions") or {}).get("h24"),
            "fee_pct": fee, "fee_reported": fee is not None,
            "concentrated": conc,
            "est_impact_pct": imp, "est_total_pct": total,
            "est_cost_usd": size * total / 100 if total is not None else None,
            "size_vs_reserve_pct": size / reserve * 100 if reserve else None,
            "flags": flags, "observed": obs,
            "observed_checked": i < TRADE_POOLS,
        })

    def excluded(r: dict) -> bool:
        return r["est_total_pct"] is None or any(x["severity"] == "exclude" for x in r["flags"])

    ranked = sorted([r for r in out if not excluded(r)], key=lambda r: r["est_total_pct"])
    flagged = [r for r in out if excluded(r)]
    for n, r in enumerate(ranked, 1):
        r["rank"] = n
    cheapest = ranked[0] if ranked else None
    worst = ranked[-1] if len(ranked) > 1 else None
    return {
        "generated_at": now_iso(),
        "inputs": {"mint": mint, "size_usd": size, "side": side, "all_pairs": all_pairs},
        "token": {
            **token_brief(tok["data"]),
            "decimals": ta.get("decimals"),
            "price_usd": f(ta.get("price_usd")),
            "total_reserve_usd": token_total_reserve,
            "volume_24h_usd": f((ta.get("volume_usd") or {}).get("h24")),
            "market_cap_usd": f(ta.get("market_cap_usd")), "fdv_usd": f(ta.get("fdv_usd")),
            "info": _info(info),
        },
        "pools_found": listed_n, "pools_hidden_unlisted_pair": hidden_unlisted, "pools_analysed": len(out),
        "ranked": ranked, "flagged": flagged,
        "cheapest": cheapest and {"address": cheapest["address"], "dex": cheapest["dex"], "name": cheapest["name"],
                                    "est_total_pct": cheapest["est_total_pct"], "est_cost_usd": cheapest["est_cost_usd"],
                                    "fee_reported": cheapest["fee_reported"]},
        "spread_usd": (worst["est_cost_usd"] - cheapest["est_cost_usd"]) if cheapest and worst else None,
        "worst": worst and {"dex": worst["dex"], "name": worst["name"], "est_cost_usd": worst["est_cost_usd"], "est_total_pct": worst["est_total_pct"]},
        "fees_reported": sum(1 for r in out if r["fee_reported"]),
        "attribution": "Data by CoinGecko API (onchain data via GeckoTerminal)",
    }


def _info(info: dict | None) -> dict | None:
    a = ((info or {}).get("data") or {}).get("attributes")
    if not a:
        return None
    h = a.get("holders") or {}
    keep = {
        "gt_score": a.get("gt_score"), "gt_verified": a.get("gt_verified"),
        "holders": h.get("count"), "top10_pct": (h.get("distribution_percentage") or {}).get("top_10"),
        "mint_authority": a.get("mint_authority"), "freeze_authority": a.get("freeze_authority"),
    }
    return {k: v for k, v in keep.items() if v is not None} or None


# ----------------------------------------------------------------- routes ----
@app.get("/api/health")
async def health() -> dict:
    return {"ok": True, "key_configured": bool(API_KEY), "cache_entries": len(_cache), **_stats}


@app.get("/api/presets")
async def presets() -> JSONResponse:
    if not API_KEY:
        return _no_key()
    plat = await coin_platforms()
    mints = [(cid, sym, plat[cid]) for cid, sym in PRESET_IDS if cid in plat]
    multi = await cg(f"/onchain/networks/{NETWORK}/tokens/multi/{','.join(m for *_, m in mints)}", ttl=300, optional=True)
    byaddr = {t["attributes"]["address"]: t["attributes"] for t in (multi or {}).get("data", [])}
    res = []
    for cid, sym, m in mints:
        a = byaddr.get(m, {})
        res.append({"coingecko_id": cid, "preset": sym, "mint": m, "symbol": a.get("symbol") or sym,
                    "name": a.get("name"), "image": a.get("image_url"), "price_usd": f(a.get("price_usd"))})
    return JSONResponse({"presets": res, "source": "/coins/list?include_platform=true + /onchain/networks/solana/tokens/multi"})


@app.get("/api/search")
async def search(q: str = Query(min_length=1, max_length=64)) -> JSONResponse:
    if not API_KEY:
        return _no_key()
    q = q.strip()
    if MINT_RE.match(q):
        return JSONResponse({"results": [{"mint": q, "symbol": None, "name": "Pasted mint address", "image": None}]})
    s, plat = await asyncio.gather(cg("/search", {"query": q}, ttl=300), coin_platforms())
    res = []
    for c in s.get("coins", []):
        m = plat.get(c["id"])
        if m:
            res.append({"mint": m, "symbol": c.get("symbol"), "name": c.get("name"),
                        "image": c.get("thumb"), "market_cap_rank": c.get("market_cap_rank"), "coingecko_id": c["id"]})
        if len(res) >= 6:
            break
    return JSONResponse({"results": res})


@app.get("/api/check")
async def check(mint: str, size: float = 1000, side: str = "buy", all_pairs: bool = False) -> JSONResponse:
    if not API_KEY:
        return _no_key()
    if not MINT_RE.match(mint or ""):
        return JSONResponse({"error": "bad_mint", "message": "That does not look like a Solana mint address (32-44 base58 characters)."}, status_code=400)
    if not (MIN_SIZE <= size <= MAX_SIZE):
        return JSONResponse({"error": "bad_size", "message": f"Trade size must be between ${MIN_SIZE:,.0f} and ${MAX_SIZE:,.0f}."}, status_code=400)
    if side not in ("buy", "sell"):
        return JSONResponse({"error": "bad_side", "message": "side must be buy or sell."}, status_code=400)
    return JSONResponse(await analyse(mint, size, side, all_pairs))


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(ROOT / "static" / "index.html")


app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
