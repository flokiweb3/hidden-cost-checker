# Build log: Hidden Cost Checker

Times are UTC (Vienna time = UTC+1). Numbers are what the live CoinGecko API returned at that moment.
Source material for build-in-public posts. Keep it honest: only what actually happened.

## 4 Dec 2026

### 11:48 UTC: project start
- Track: Trading & Financial Markets. Idea: a swap has a cost you only see after you click.
  Pick a Solana token and a trade size, see the estimated cost in every top pool.
- Stack mirrors Stablecoin Tape (built earlier today): Python FastAPI backend that holds the key and
  caches calls, plain HTML/CSS/JS frontend. Built in the hackathon window (opens 1 Dec).

### 11:48 UTC: first working API call
`GET /onchain/networks/solana/tokens/So1111…112/pools?sort=h24_volume_usd_desc&include=base_token,quote_token,dex` → 200.
Top pool by 24h volume (trimmed):
```json
{"name": "SOL / USDC", "dex": "orca", "reserve_in_usd": "17412237.6859",
 "volume_usd": {"h24": "219187105.573469"}, "base_token_price_usd": "67.0955381603"}
```
The pool list has no fee field. Fetched the single-pool endpoint next: it has `pool_fee_percentage`,
but for this pool it is `null`.

### 11:49 UTC: mints from CoinGecko, not memory
`GET /coins/list?include_platform=true`. Resolved the four presets:
- SOL (wrapped-solana) `So11111111111111111111111111111111111111112`
- JUP `JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN`
- BONK `DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263`
- WIF `EKpQGSJtjMFqKZ9KQanSqYXRcF8fBopzLHYxdM65zcjm`

### 11:50 UTC: how often is the pool fee reported?
Called `/pools/multi/{addresses}` for the top 20 pools of each preset (80 pools).
**`pool_fee_percentage` was set on 4 of 80.** The other 76 are `null`. The 4 that had a fee
(0.25%, 1%, 0.05%, 0.25%) also had it in the pool name, for example "Bonk / SOL 0.25%".
Decision: show "not reported" and never fill in a fee from memory.

### 11:52 UTC: first real result from the backend
`/api/check` for a $10,000 SOL buy, pools ranked by estimated cost:
- Orca SOL/USDC: reserve $17.4M, est. impact 0.115%, est. cost $11.50
- Raydium CLMM SOL/USDC: reserve $5.25M, est. 0.379%, $37.96
- Pancakeswap V3 SOL/cbBTC: reserve $7.4K, est. 72.9%, $7,288
Same trade, same token, up to ~600x difference in estimated cost across pools.

### 11:53 UTC: bug found in my own "observed" number
First version compared the median buy price with the median sell price over the pool's last 300
trades (windows of 7 to 25 minutes). The market moved during the window, so the gap was mostly
drift: Raydium CLMM SOL/USDC showed **28.5 bps**. Rewrote it to compare each buy only with sells within
30 seconds of it. Same pool: **7.9 bps**. Also now needs at least 20 matched pairs, otherwise "n/a".

### 11:54 UTC: the reserve figure is not trade depth
- Humidifi SOL/USDC reports a $102K reserve but traded $26.8M in 24h (263x its reserve).
  The constant-product model says a $10K buy costs 16.4%. Its observed buy/sell gap in recent
  trades is about -3 to +1 bps. The model is wrong there, and the app says so with an
  "estimate unreliable" badge instead of hiding it.
- PumpSwap SOL pairs (BUFFETTINU/SOL, ACR/SOL, PASCAL/SOL, FSD/SOL) report a reserve under $0.10
  while showing $25M to $38M of 24h volume. Flagged and not ranked.
- 11 of SOL's top 20 pools by volume are paired with tokens CoinGecko doesn't list. Hidden by default,
  with a checkbox to include them.

### 11:56 UTC: verified against the live API (server on a local port)
Estimated total cost, cheapest pool (side = buy), pool fee not reported unless stated:
| Token | $1,000 | $10,000 |
|---|---|---|
| SOL | Orca SOL/USDC: $0.12 (0.012%) | Orca SOL/USDC: $11.49 (0.115%) |
| JUP | Meteora JUP/SOL: $1.27 (0.127%) | Meteora JUP/SOL: $125.48 (1.255%) |
| BONK | Orca Bonk/SOL: $10.03 (1.003%) | Orca Bonk/SOL: $919.72 (9.197%) |
| WIF | Raydium $WIF/SOL: $0.52 (0.052%) | Raydium $WIF/SOL: $51.94 (0.519%) |

For BONK the busiest pool by volume (Meteora Bonk/USDC) is est. $970.65 for $10K, vs $919.72 in the cheapest.
The most expensive ranked BONK pool: $9,059.68 for the same $10K.

### 11:57 UTC: published
Public repo https://github.com/flokiweb3/hidden-cost-checker. Vercel project created and Git-linked; first production
deploy READY at https://hidden-cost-checker.vercel.app. With no key set yet it shows the "key not configured" banner
instead of crashing (`/api/health` → `key_configured: false`). Key is added in Vercel project settings, never in the repo.

### 12:05 to 12:10 UTC: recorded the demo clips from the live site
The Vercel project got its key and went live at https://hidden-cost-checker.vercel.app. Real recordings, no mock data.
What the app showed on screen:
- 12:05 UTC, SOL $1,000 buy: Orca SOL/USDC est. $0.12 (0.012%). $10,000 buy: est. $11.55 (0.115%).
- 12:06 UTC, BONK $10,000 buy: Orca Bonk/SOL est. $917.47 (9.175%). Busiest pool by volume (Meteora Bonk/USDC): est. $977.05.
- 12:07 UTC, Humidifi SOL/USDC: reserve $101.9K, 24h volume $26.61M, est. impact 16.4% for $10K, observed gap 0.4 bps (96 pairs).

### Lessons
1. **Reported liquidity is not executable depth.** A pool with a $102K reserve traded $26.8M in a day
   and filled tight. A pool with a $0.00 reserve traded $38M. Check volume against liquidity before
   you trust either one. (Same lesson as Stablecoin Tape's $8.06B MONERO/USDC reserve, from another angle.)
2. **The fee is the part you can't see.** CoinGecko reported a pool fee for 4 of 80 pools. If a tool
   shows a fee for every pool, it is filling the gap from somewhere else.
3. **Pair observations in time.** Comparing median buy vs median sell over 20 minutes measured the
   market moving, not the cost of trading (28.5 bps became 7.9 bps).
4. **Liquidity fragments fast below the top pools.** $10K into BONK costs ~9% even in the best pool by this estimate. A $10K SOL buy costs ~0.1%.

### What isn't verified
- The constant-product estimate is a model, not a quote. Not compared against Jupiter or any router.
- The `reserve_gt_2x_token` flag has unit tests only (tests/test_logic.py). No live pool tripped it today.
- Fee, priority fees and tips are not included in the estimate unless CoinGecko reports the pool fee.
