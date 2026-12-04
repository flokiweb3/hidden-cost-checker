# Hidden Cost Checker

See what a Solana swap really costs, pool by pool, before you trade.

Pick a token (a symbol, a pasted mint, or a one-click preset: SOL, JUP, BONK, WIF), a trade size in USD and a side.
The app pulls the token's top pools from the CoinGecko API, estimates the price impact of your trade in each,
checks it against what recent real trades in that pool executed at, ranks the pools, and flags pools
whose reported liquidity doesn't add up.

Built for the **Long Tail** hackathon (Superteam × CoinGecko), **Trading & Financial Markets** track.
Built on **4 Dec 2026**, during the hackathon window. See [BUILDLOG.md](BUILDLOG.md) for what actually happened.

> Estimates only. Not a swap quote, not financial advice, not a price prediction.

Live: https://hidden-cost-checker.vercel.app

![Hidden Cost Checker](docs/screenshots/03-sol-10000-buy.png)

## What it shows

Per pool, only fields CoinGecko returns:

| Column | Source |
|---|---|
| DEX, pair | `/tokens/{mint}/pools` (`include=base_token,quote_token,dex`) |
| Pool fee | `/pools/multi/{addresses}` → `pool_fee_percentage`. Shown as **not reported** when null (it is null for most pools) |
| Reserve, 24h volume | `reserve_in_usd`, `volume_usd.h24` |
| Est. impact | Computed here from the reserve (see below). **An estimate.** |
| Est. cost | impact + reported fee (if any), times your trade size |
| Observed gap | Computed from `/pools/{pool}/trades` (last 300 trades) |
| Trades ≥ size | Count of those trades at least as large as your trade |
| Flags | Computed here (see below) |

### The estimate
Constant-product approximation. The pool's `reserve_in_usd` is assumed split 50/50, so the side you pay into holds
`reserve / 2`. Price impact is `size / (reserve/2 + size)`. Concentrated-liquidity pools (Orca, Raydium CLMM, Meteora,
Pancakeswap V3) and proprietary AMMs (Humidifi) don't follow this curve, so they are marked "rough estimate".
Pools whose 24h volume is more than 100x the reported reserve are marked "estimate unreliable".

### The observed gap
For every buy in the pool's recent trades we find the sells that landed within 30 seconds, and compare execution prices
(counter-token paid per token). The median of those differences, in basis points, is the observed gap. It includes the
pool fee and the spread of the *typical* trade, not your size. It needs at least 20 matched pairs or it shows n/a.

### Suspicious pools
Never ranked (shown in their own table):
- reported reserve more than 2x the token's total reserve across all Solana pools (`/tokens/{mint}` → `total_reserve_in_usd`)
- reported reserve under $1,000 (or none)
- 24h volume under 0.1% of a reserve above $100K

By default, pools paired with a token CoinGecko doesn't list (no `coingecko_coin_id`) are hidden. A checkbox includes them.

## Endpoints (our backend)

| Endpoint | What it does | CoinGecko calls behind it |
|---|---|---|
| `GET /api/health` | Status, whether a key is configured, cache stats | none |
| `GET /api/presets` | SOL, JUP, BONK, WIF with real mints | `/coins/list?include_platform=true`, `/onchain/networks/solana/tokens/multi/{mints}` |
| `GET /api/search?q=` | Symbol or name → Solana mint (or accepts a pasted mint) | `/search`, `/coins/list?include_platform=true` |
| `GET /api/check?mint=&size=&side=&all_pairs=` | The full analysis | `/onchain/networks/solana/tokens/{mint}`, `…/tokens/{mint}/info`, `…/tokens/{mint}/pools?sort=h24_volume_usd_desc`, `…/pools/multi/{addresses}`, `…/pools/{pool}/trades` |

Calls are cached for 30 to 300 seconds (stale data is served if CoinGecko errors).

## How CoinGecko is used
Everything on screen comes from the CoinGecko Pro API (base `https://pro-api.coingecko.com/api/v3`, header `x-cg-pro-api-key`):
the market-data side (`/coins/list`, `/search`) resolves tokens to Solana mints, and the onchain endpoints (GeckoTerminal data)
supply pools, reserves, volumes, fees (when reported), holders and trades. The key lives only on the server. The UI credits
"Data by CoinGecko API".

## How Solana is used
Solana is the only network queried (`network = solana`). Tokens are identified by their SPL mint address, pools are
Solana DEX pools (Orca, Raydium, Meteora, Pancakeswap V3, PumpSwap, Humidifi and others), and the trade history is real
on-chain swaps with their transaction hashes.

## Run locally

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp env.example .env        # then put your own CoinGecko key in .env
uvicorn app.main:app --port 8794
```
Open http://127.0.0.1:8794. Without a key the app shows a "key not configured" banner and does not crash.
Deep link: `/?token=SOL&size=10000&side=buy` (token can be a preset symbol or a mint).

Tests: `python tests/test_logic.py`. Screenshots: `python scripts/screenshots.py` (needs Playwright and Chrome).

## Deploy (Vercel)
`pyproject.toml` has `[tool.vercel] entrypoint = "app.main:app"` and `vercel.json` trims the bundle. Set `COINGECKO_API_KEY` in the
project's environment variables and redeploy.

## Not included
Router splitting, priority fees and tips, MEV, token-2022 transfer fees, and any pool that CoinGecko doesn't index.

Data by CoinGecko API. On-chain data powered by GeckoTerminal. CoinGecko and GeckoTerminal logos are used unmodified for
attribution only (brand kit: https://brand.coingecko.com/resources/attribution-guide) and are not an endorsement.
