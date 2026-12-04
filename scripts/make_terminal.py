"""Run the first real API calls and write static/terminal-demo.html (a typed terminal replay).

The commands shown use $COINGECKO_API_KEY exactly as typed; the key itself is never printed,
written or shown. The outputs are the real, trimmed responses of the calls made right now.
"""
import json, os, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOL = "So11111111111111111111111111111111111111112"
BASE = "https://pro-api.coingecko.com/api/v3"


def sh(cmd: str) -> str:
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True, env=os.environ)
    if r.returncode != 0:
        raise SystemExit("call failed: " + r.stderr[:200].replace(os.environ.get("COINGECKO_API_KEY", "\0"), "***"))
    return r.stdout.strip()


def pretty(jl: str) -> str:
    return "\n".join(json.dumps(json.loads(l)) for l in jl.splitlines())


assert os.environ.get("COINGECKO_API_KEY"), "COINGECKO_API_KEY not set"
now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

cmd1 = (f'curl -s "{BASE}/onchain/networks/solana/tokens/{SOL}/pools?sort=h24_volume_usd_desc" \\\n'
        f'  -H "x-cg-pro-api-key: $COINGECKO_API_KEY" \\\n'
        f"  | jq -c '.data[:3][].attributes | {{name, address: .address[:8], reserve_in_usd, h24_volume: .volume_usd.h24}}'")
out1 = sh(cmd1.replace("\\\n", " "))
pools = json.loads(sh(f'curl -s "{BASE}/onchain/networks/solana/tokens/{SOL}/pools?sort=h24_volume_usd_desc" '
                      f'-H "x-cg-pro-api-key: $COINGECKO_API_KEY"'))["data"][:3]
addrs = [p["attributes"] for p in pools]
cmd2 = (f'curl -s "{BASE}/onchain/networks/solana/pools/multi/<same 3 pools>" \\\n'
        f'  -H "x-cg-pro-api-key: $COINGECKO_API_KEY" \\\n'
        f"  | jq -c '.data[].attributes | {{name, pool_fee_percentage}}'")
out2 = sh(f'curl -s "{BASE}/onchain/networks/solana/pools/multi/{",".join(a["address"] for a in addrs)}" '
          f'-H "x-cg-pro-api-key: $COINGECKO_API_KEY" | jq -c \'.data[].attributes | {{name, pool_fee_percentage}}\'')

steps = [
    {"t": "comment", "c": "# 1) SOL's Solana pools, busiest first (top 3)"},
    {"t": "cmd", "c": cmd1},
    {"t": "out", "c": pretty(out1)},
    {"t": "comment", "c": "# 2) what does each pool charge? (pool fee, if CoinGecko reports it)"},
    {"t": "cmd", "c": cmd2},
    {"t": "out", "c": pretty(out2)},
    {"t": "comment", "c": "# null = not reported. The app shows \"fee not reported\" and never fills it in."},
]
tpl = (ROOT / "scripts" / "terminal-template.html").read_text()
html = tpl.replace("__STEPS__", json.dumps(steps)).replace("__WHEN__", now)
(ROOT / "static" / "terminal-demo.html").write_text(html)
(ROOT / "media" / "src").mkdir(parents=True, exist_ok=True)
(ROOT / "media" / "src" / "terminal_call.json").write_text(json.dumps({"time": now, "out1": [json.loads(l) for l in out1.splitlines()], "out2": [json.loads(l) for l in out2.splitlines()]}, indent=1))
print("terminal written", now)
