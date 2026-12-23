"""Research notifications are separate from scored alerts and wallet calibration."""
import re
from dataclasses import replace
from datetime import datetime, timezone
from math import isfinite


def project_tier(candidate, market, history, now):
    raw = market.raw
    security = raw.get("security") or {}
    origin = candidate.launch_at
    valuation = market.market_cap_usd or market.fdv_usd or 0
    trades = market.buys_5m + market.sells_5m
    if (candidate.chain != "base" or market.chain != "base"
            or not re.fullmatch(r"0x[a-f0-9]{40}", candidate.token_address)
            or candidate.token_address != market.token_address
            or market.source != "dexscreener" or not origin
            or not 0 <= (now - origin).total_seconds() <= 86400
            or not 0 <= (now - market.captured_at).total_seconds() <= 180
            or not all(isfinite(v) and v > 0 for v in
                       (market.price_usd or 0, valuation, market.liquidity_usd, market.volume_5m_usd))
            or not 5000 <= valuation <= 2_000_000
            or market.liquidity_usd < max(3000, valuation * .025)
            or market.volume_5m_usd < 1000 or trades < 12 or market.sells_5m < 2
            or market.buys_5m < .55 * trades
            or market.deployer_sells_15m or market.smart_wallet_sells
            or raw.get("hard_risk", True)
            or any(security.get(k) for k in ("cannot_sell", "cannot_buy", "is_honeypot",
                   "fake_token", "owner_change_balance", "selfdestruct", "blacklist_function"))
            or (security.get("simulation_checked") and not security.get("sell_simulation_success"))
            or any((security.get(k) or 0) >= 5 for k in ("buy_tax", "sell_tax"))
            or (market.flow_checked and market.unique_buyers_5m < market.buys_5m * .25)):
        return None
    launch = bool(set(candidate.source.split(",")) & {"clanker", "bankr", "flaunch", "baseline"})
    if not (launch or market.social_links or market.smart_wallet_buys):
        return None
    # Do not count the same rolling window twice or compare different pools.
    persistent = any(
        p.source == market.source and p.pair_address and p.pair_address == market.pair_address
        and 300 <= (market.captured_at - p.captured_at).total_seconds() <= 1200
        and p.volume_5m_usd >= 1000 and p.buys_5m >= 7 and p.sells_5m >= 2
        and p.buys_5m > p.sells_5m and market.liquidity_usd >= .85 * p.liquidity_usd
        for p in history
    )
    if (persistent and market.liquidity_usd >= 10000 and market.volume_5m_usd >= 5000
            and trades >= 30 and market.buys_5m >= .60 * trades and market.social_links):
        return "MOMENTUM"
    return "LEAD"


async def deliver_project(state, callback, rows, now=None):
    now = now or datetime.now(timezone.utc)
    timestamp = int(now.timestamp())
    options = []
    for candidate, market, result in rows:
        tier = market.raw.get("project_tier")
        if result.eligible or not tier:
            continue
        previous = state.get_cursor("project:" + candidate.key)
        if previous in (tier, "MOMENTUM", "MAIN"):
            continue
        if timestamp - int(state.get_cursor("project:last:" + tier) or 0) < 1800:
            continue
        options.append((candidate, market, replace(result, signal=tier)))
    if not options:
        return 0
    c, m, r = max(options, key=lambda row: (
        row[2].signal == "MOMENTUM", bool(row[1].social_links),
        min(row[1].volume_5m_usd, row[1].liquidity_usd)))
    await callback(c, m, r)
    state.set_cursor("project:" + c.key, r.signal)
    state.set_cursor("project:last:" + r.signal, str(timestamp))
    state.mark_feed_success("telegram-projects", 1)
    return 1
