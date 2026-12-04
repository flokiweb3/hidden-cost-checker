"""Plain-assert tests for the maths and flag rules. Run: python tests/test_logic.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.main import impact_pct, pool_flags  # noqa: E402

# $10k into a $20M pool: half (10M) per side -> 10k / (10M + 10k) = 0.0999%
assert abs(impact_pct(10_000, 20_000_000) - 0.0999) < 0.001
# size equal to a side's reserve -> 50% worse than spot
assert abs(impact_pct(500_000, 1_000_000) - 50.0) < 1e-9
codes = lambda fl: [f["code"] for f in fl]  # noqa: E731
assert "reserve_gt_2x_token" in codes(pool_flags(8_060_000_000, 5_000_000, 301_000_000))
assert "reserve_unreliable" in codes(pool_flags(0.000004, 38_000_000, 1e9))
assert "reserve_unreliable" in codes(pool_flags(None, 1e6, 1e9))
assert "tiny_volume_vs_liquidity" in codes(pool_flags(5_000_000, 1_000, 1e9))
assert "volume_gt_100x_reserve" in codes(pool_flags(100_000, 27_000_000, 1e9))
assert pool_flags(17_000_000, 219_000_000, 16e9) == []
print("ok")
