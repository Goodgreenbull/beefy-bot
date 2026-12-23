from __future__ import annotations

import html
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from .config import BASE_WALLET_LABELS
from .models import Candidate, MarketSnapshot, ScoreResult


def _money(value: float | None) -> str:
    if value is None:
        return "n/a"
    if value >= 1_000_000:
        return f"${value / 1_000_000:.2f}m"
    if value >= 1_000:
        return f"${value / 1_000:.1f}k"
    return f"${value:,.0f}"


def _multiple(value: float) -> str:
    return f"{value:.1f}".rstrip("0").rstrip(".") + "x"


def _setup_summary(snapshot: MarketSnapshot, result: ScoreResult) -> str:
    trades = snapshot.buys_5m + snapshot.sells_5m
    buy_ratio = snapshot.buys_5m / trades if trades else 0.0
    gmgn = snapshot.raw.get("gmgn") if isinstance(snapshot.raw, dict) else {}
    gmgn = gmgn if isinstance(gmgn, dict) else {}
    attention_rank = int(gmgn.get("attention_rank") or 0)
    recent_signal_types = gmgn.get("recent_signal_types") or []
    evidence = [
        f"GMGN 1m activity #{attention_rank}" if attention_rank else None,
        "fresh GMGN smart/KOL attention" if set(recent_signal_types) & {12, 20} else None,
        "fresh GMGN platform call" if set(recent_signal_types) & {13, 19} else None,
        f"{snapshot.unique_buyers_5m} unique buyers/5m" if snapshot.flow_checked else None,
        f"{buy_ratio:.0%} buy share",
        (
            f"{int((snapshot.raw.get('verified_wallet_flow') or {}).get('buys', 0))} monitored-wallet entries"
            if (snapshot.raw.get("verified_wallet_flow") or {}).get("buys", 0)
            else None
        ),
        (
            f"{snapshot.exact_ca_mentions_5m} exact-CA mentions/5m"
            if snapshot.exact_ca_mentions_5m
            else None
        ),
    ]
    chosen = [item for item in evidence if item][:3]
    if chosen:
        return " · ".join(chosen)
    return " · ".join(result.drivers[:2]) or "measured flow inflection"


def format_alert(candidate: Candidate, snapshot: MarketSnapshot, result: ScoreResult) -> str:
    if result.signal in {"LEAD", "MOMENTUM"}:
        label = "🔎 EARLY LEAD" if result.signal == "LEAD" else "📈 STRONGER MOMENTUM · 2 windows"
        ca = candidate.token_address
        title = html.escape(" ".join((candidate.name or candidate.symbol or "Unknown").split())[:60])
        first = _money(candidate.metadata.get("first_detected_market_cap_usd"))
        source = html.escape(candidate.source[:80])
        value = ("MC " + _money(snapshot.market_cap_usd) if snapshot.market_cap_usd
                 else "FDV " + _money(snapshot.fdv_usd))
        return (
            f"<b>{label} · BASE</b>\n{title}\n<code>{ca}</code>\n"
            f"First seen {candidate.discovered_at:%d %b %H:%M} UTC · first MC/FDV {first}\n"
            f"{value} · liquidity {_money(snapshot.liquidity_usd)}\n"
            f"5m {_money(snapshot.volume_5m_usd)} · {snapshot.buys_5m} buys / {snapshot.sells_5m} sells"
            f" · {snapshot.price_change_5m:+.1f}%\n"
            f"{source} · DEX Screener\n"
            "Research only · identity, unique demand and sellability unconfirmed.\n"
            f'<a href="https://basescan.org/token/{ca}">BaseScan</a> · '
            f'<a href="https://dexscreener.com/base/{ca}">Chart</a>'
        )
    origin = candidate.launch_at or candidate.discovered_at
    age_minutes = max(0, int((datetime.now(timezone.utc) - origin).total_seconds() / 60))
    age = f"{age_minutes}m" if age_minutes < 120 else f"{age_minutes / 60:.1f}h"
    alert_market_cap = snapshot.market_cap_usd or snapshot.fdv_usd
    first_market_cap = candidate.metadata.get("first_detected_market_cap_usd")
    symbol = html.escape(candidate.symbol or "UNKNOWN")
    name = html.escape(candidate.name or symbol)
    chain = html.escape(candidate.chain.upper())
    source = html.escape(candidate.source.split(",")[0])
    summary = html.escape(_setup_summary(snapshot, result))
    if result.signal == "A+":
        verdict = "🅰️ <b>Beefy A+ · evidence-filter trial</b>"
    elif result.signal == "ACTION":
        verdict = "🎯 <b>Beefy ACTION · evidence-filter trial</b>"
    elif result.signal == "PULSE":
        verdict = "📡 <b>Beefy PULSE · CHECK NOW — not a buy call</b>"
    else:
        verdict = "🔭 <b>Beefy SCOUT · evidence-filter trial</b>"

    security = snapshot.raw.get("security") if isinstance(snapshot.raw, dict) else {}
    security = security if isinstance(security, dict) else {}
    sell_proxy = bool(
        security.get("sell_simulation_success")
        and float(security.get("sell_tax") or 0.0) < 5
        and snapshot.liquidity_usd >= 3_000
    )
    providers = "+".join(str(item) for item in security.get("providers", [])) or "free checks"
    holder_text = str(snapshot.holder_count) if snapshot.holder_count else "n/a"
    gmgn = snapshot.raw.get("gmgn") if isinstance(snapshot.raw, dict) else {}
    gmgn = gmgn if isinstance(gmgn, dict) else {}
    tagged_wallet_text = ""
    if gmgn:
        tagged_wallet_text = (
            f" · GMGN tagged {int(gmgn.get('smart_count') or 0)} smart/"
            f"{int(gmgn.get('kol_count') or 0)} KOL"
        )
    flow_text = (f"buyer-only wallets {snapshot.net_new_wallets_5m:+d}/5m"
                 if snapshot.flow_checked else "wallet flow unknown")
    social_text = (f"exact-CA social {snapshot.exact_ca_mentions_5m}/5m"
                   if snapshot.raw.get("social_checked") else "exact-CA social unknown")
    lines = [
        f"🚨 <b>{chain} · {html.escape(result.signal)} · {result.score:.0f}/100 · {html.escape(result.stage)}</b>",
        f"<b>{name} (${symbol})</b>",
        verdict,
        f"Why now: {summary}",
        "",
        f"MC first {_money(first_market_cap)} · alert {_money(alert_market_cap)} · Liq {_money(snapshot.liquidity_usd)}",
        f"Age {age} · {snapshot.buys_5m}B/{snapshot.sells_5m}S · {flow_text}",
        f"Holders {holder_text}{tagged_wallet_text} · {social_text} · via {source}",
        (
            f"Sell simulation PASS ({providers}); £20 execution quote unverified · tax "
            f"{float(security.get('buy_tax') or 0):.1f}%/{float(security.get('sell_tax') or 0):.1f}%"
            if sell_proxy
            else f"Sellability unconfirmed ({providers}); £20 execution quote unverified"
        ),
    ]
    if result.signal in {"PULSE", "SCOUT"} and result.upgrade_trigger:
        lines.extend(["", f"<b>Upgrade trigger:</b> {html.escape(result.upgrade_trigger)}"])
    lines.extend(
        [
            "",
            f"<b>Invalidation:</b> {html.escape(result.invalidation)}",
            f"<b>CA:</b> <code>{html.escape(candidate.token_address)}</code>",
        ]
    )
    chart = candidate.chart_url or snapshot.raw.get("url")
    if chart:
        lines.append(f'<a href="{html.escape(str(chart), quote=True)}">Open chart</a>')
    if result.signal == "PULSE":
        lines.extend(
            [
                "",
                "PULSE = early attention breadcrumb; wait for the stated upgrade trigger before treating it as a call.",
                "No auto-trading",
            ]
        )
    else:
        lines.extend(
            [
                "",
                "Trial policy; historical comparison not validated. No numeric upside target.",
                "No auto-trading",
            ]
        )
    return "\n".join(lines)


def format_wallet_discovery_alert(candidate: Candidate) -> str:
    """The first verified wallet swap is an investigation prompt, not a trade call."""
    metadata = candidate.metadata
    wallets = metadata.get("wallet_discovery_wallets") or []
    tx_hash = str(metadata.get("wallet_discovery_tx") or "")
    block = metadata.get("wallet_discovery_block") or "unknown"
    observed = datetime.fromisoformat(metadata["wallet_discovery_at"])
    uk_time = observed.astimezone(ZoneInfo("Europe/London")).strftime("%d %b %H:%M %Z")
    lines = [
        "🔎 <b>BEEFY DISCOVERY · BASE · VERIFY FIRST</b>",
        (f"{len(wallets)} tracked wallet{'s' if len(wallets) != 1 else ''} received tokens in a Uniswap V4 swap transaction. Pool/token link needs review."
         if metadata.get("wallet_discovery_proof") == "v4-manager-net-inflow" else
         f"{len(wallets)} tracked wallet{'s' if len(wallets) != 1 else ''} bought from a verified pool swap."),
        f"Observed {html.escape(uk_time)} · block {html.escape(str(block))}",
        f"Wallets: {html.escape(', '.join(BASE_WALLET_LABELS.get(wallet.lower(), wallet[:8] + '…' + wallet[-4:]) for wallet in wallets))}",
        f"<b>CA:</b> <code>{html.escape(candidate.token_address)}</code>",
        f"<a href=\"https://basescan.org/tx/{html.escape(tx_hash, quote=True)}\">Swap transaction</a>",
        "MC, liquidity, sellability and deployer checks pending. Investigate; no entry verdict yet.",
    ]
    return "\n".join(lines)


def format_protect_alert(
    candidate: Candidate,
    snapshot: MarketSnapshot,
    protection: dict,
) -> str:
    """Format a one-shot warning when a previous call deteriorates materially."""
    symbol = html.escape(candidate.symbol or "UNKNOWN")
    name = html.escape(candidate.name or candidate.symbol or "Unknown token")
    chain = html.escape(candidate.chain.upper())
    reasons = [html.escape(str(item)) for item in protection.get("reasons") or []]
    reason_text = " · ".join(reasons[:3]) or "material deterioration detected"
    return_pct = protection.get("return_pct")
    move_text = f" · {float(return_pct):+.1f}% from alert" if return_pct is not None else ""
    lines = [
        f"⚠️ <b>BEEFY PROTECT · {chain} · {symbol}</b>",
        f"<b>{name} (${symbol})</b>",
        f"Earlier {html.escape(str(protection.get('original_signal') or 'signal'))}{move_text}",
        f"Risk change: {reason_text}",
        "",
        f"Current MC {_money(snapshot.market_cap_usd or snapshot.fdv_usd)} · Liq {_money(snapshot.liquidity_usd)}",
        "If held, review exposure and protect capital; Beefy has not made any trade.",
        f"<b>CA:</b> <code>{html.escape(candidate.token_address)}</code>",
    ]
    chart = candidate.chart_url or snapshot.raw.get("url")
    if chart:
        lines.append(f'<a href="{html.escape(str(chart), quote=True)}">Open chart</a>')
    return "\n".join(lines)
