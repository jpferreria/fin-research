"""Quantitative technical trend and buy/sell signal analysis engine.

Computes transparent, explainable indicators from local SQLite OHLCV bars,
quotes, analyst consensus, and Tier 2 orderbook/broker flow.
For informational and educational analysis only — not financial advice.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from .db import connect


def _sma(values: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    if period <= 0 or len(values) < period:
        return out
    window_sum = sum(values[:period])
    out[period - 1] = window_sum / period
    for i in range(period, len(values)):
        window_sum += values[i] - values[i - period]
        out[i] = window_sum / period
    return out


def _ema(values: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    if period <= 0 or len(values) < period:
        return out
    k = 2.0 / (period + 1)
    ema_val = sum(values[:period]) / period
    out[period - 1] = ema_val
    for i in range(period, len(values)):
        ema_val = values[i] * k + ema_val * (1.0 - k)
        out[i] = ema_val
    return out


def _rsi(closes: list[float], period: int = 14) -> list[float | None]:
    out: list[float | None] = [None] * len(closes)
    if len(closes) <= period:
        return out

    gains: list[float] = []
    losses: list[float] = []
    for i in range(1, period + 1):
        delta = closes[i] - closes[i - 1]
        gains.append(max(delta, 0.0))
        losses.append(max(-delta, 0.0))

    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period

    def calc(ag: float, al: float) -> float:
        if al == 0:
            return 100.0 if ag > 0 else 50.0
        rs = ag / al
        return 100.0 - (100.0 / (1.0 + rs))

    out[period] = calc(avg_gain, avg_loss)
    for i in range(period + 1, len(closes)):
        delta = closes[i] - closes[i - 1]
        gain = max(delta, 0.0)
        loss = max(-delta, 0.0)
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
        out[i] = calc(avg_gain, avg_loss)
    return out


def _macd(
    closes: list[float],
    fast: int = 12,
    slow: int = 26,
    signal: int = 9,
) -> tuple[list[float | None], list[float | None], list[float | None]]:
    ema_fast = _ema(closes, fast)
    ema_slow = _ema(closes, slow)
    n = len(closes)
    macd_line: list[float | None] = [None] * n
    valid_macd: list[float] = []
    valid_indices: list[int] = []
    for i in range(n):
        if ema_fast[i] is not None and ema_slow[i] is not None:
            val = ema_fast[i] - ema_slow[i]
            macd_line[i] = val
            valid_macd.append(val)
            valid_indices.append(i)

    sig_compact = _ema(valid_macd, signal)
    signal_line: list[float | None] = [None] * n
    hist: list[float | None] = [None] * n
    for j, idx in enumerate(valid_indices):
        s = sig_compact[j]
        signal_line[idx] = s
        if s is not None and macd_line[idx] is not None:
            hist[idx] = macd_line[idx] - s
    return macd_line, signal_line, hist


def _bollinger(
    closes: list[float], period: int = 20, num_std: float = 2.0
) -> tuple[list[float | None], list[float | None], list[float | None]]:
    mid = _sma(closes, period)
    n = len(closes)
    upper: list[float | None] = [None] * n
    lower: list[float | None] = [None] * n
    for i in range(period - 1, n):
        m = mid[i]
        if m is None:
            continue
        window = closes[i - period + 1 : i + 1]
        variance = sum((x - m) ** 2 for x in window) / period
        sd = math.sqrt(variance)
        upper[i] = m + num_std * sd
        lower[i] = m - num_std * sd
    return upper, mid, lower


def _atr(
    highs: list[float], lows: list[float], closes: list[float], period: int = 14
) -> list[float | None]:
    n = len(closes)
    out: list[float | None] = [None] * n
    if n <= period:
        return out
    trs: list[float] = [highs[0] - lows[0]]
    for i in range(1, n):
        tr = max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i - 1]),
            abs(lows[i] - closes[i - 1]),
        )
        trs.append(tr)
    atr_val = sum(trs[1 : period + 1]) / period
    out[period] = atr_val
    for i in range(period + 1, n):
        atr_val = (atr_val * (period - 1) + trs[i]) / period
        out[i] = atr_val
    return out


def _round_opt(val: float | None, digits: int = 2) -> float | None:
    return round(val, digits) if val is not None else None


def _stance_from_score(score: float) -> str:
    if score >= 45:
        return "STRONG BUY"
    if score >= 15:
        return "BUY"
    if score <= -45:
        return "STRONG SELL"
    if score <= -15:
        return "SELL"
    return "HOLD / WAIT"


def analyze_stock_trends(
    db_path: Path | str,
    code: str,
    timeframe: str = "1d",
) -> dict[str, Any]:
    """Compute technical trend indicators, buy/sell scorecard, key levels, and chart overlays."""
    ticker = code.upper()
    with connect(db_path) as conn:
        bars = [
            dict(r)
            for r in conn.execute(
                """
                SELECT bar_ts, open, high, low, close, volume
                FROM ohlcv_bars
                WHERE code = ? AND timeframe = ?
                ORDER BY bar_ts ASC
                """,
                (ticker, timeframe),
            )
        ]
        quote = conn.execute(
            "SELECT * FROM daily_quotes WHERE code = ? ORDER BY trade_date DESC LIMIT 1",
            (ticker,),
        ).fetchone()
        consensus = conn.execute(
            "SELECT * FROM consensus_snapshots WHERE code = ? ORDER BY as_of_date DESC LIMIT 1",
            (ticker,),
        ).fetchone()
        ob_cap = conn.execute(
            "SELECT MAX(captured_at) FROM orderbook_snapshots WHERE code = ?", (ticker,)
        ).fetchone()
        ob_levels = (
            [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT level, bid_vol, ask_vol, bid_price, ask_price
                    FROM orderbook_snapshots
                    WHERE code = ? AND captured_at = ?
                    ORDER BY level
                    """,
                    (ticker, ob_cap[0]),
                )
            ]
            if ob_cap and ob_cap[0]
            else []
        )

    if len(bars) < 30:
        return {
            "code": ticker,
            "timeframe": timeframe,
            "error": "Not enough OHLCV bars to compute trend indicators (need at least 30).",
        }

    dates = [b["bar_ts"] for b in bars]
    highs = [float(b["high"]) for b in bars]
    lows = [float(b["low"]) for b in bars]
    closes = [float(b["close"]) for b in bars]
    volumes = [float(b["volume"]) for b in bars]

    sma20 = _sma(closes, 20)
    sma50 = _sma(closes, 50)
    sma200 = _sma(closes, 200)
    rsi14 = _rsi(closes, 14)
    macd_line, macd_sig, macd_hist = _macd(closes, 12, 26, 9)
    bb_upper, bb_mid, bb_lower = _bollinger(closes, 20, 2.0)
    atr14 = _atr(highs, lows, closes, 14)
    vol_sma20 = _sma(volumes, 20)

    # Latest reference price: use live quote if newer than latest bar, else latest bar close
    last_bar_close = closes[-1]
    last_bar_date = dates[-1]
    live_price = float(quote["last_price"]) if quote and quote["last_price"] is not None else last_bar_close
    ref_price = live_price if (quote and quote["trade_date"] >= last_bar_date) else last_bar_close
    ref_date = quote["trade_date"] if (quote and quote["trade_date"] >= last_bar_date) else last_bar_date

    # Weighted indicator scorecard (-1.0 bearish to +1.0 bullish per factor)
    factors: list[dict[str, Any]] = []

    def add_factor(
        name: str,
        category: str,
        value_display: str,
        signal: str,
        score: float,
        weight: int,
        detail: str,
    ) -> None:
        factors.append(
            {
                "name": name,
                "category": category,
                "value": value_display,
                "signal": signal,
                "score": round(score, 2),
                "weight": weight,
                "detail": detail,
            }
        )

    # 1. Short-term Trend: Price vs SMA 20
    s20 = sma20[-1]
    if s20 is not None:
        pct20 = ((ref_price - s20) / s20) * 100
        if pct20 >= 1.0:
            add_factor("Price vs SMA 20", "Trend", f"₱{s20:.2f} ({pct20:+.1f}%)", "BULLISH", 1.0, 15, "Trading above 20-period average; short-term uptrend intact.")
        elif pct20 <= -1.0:
            add_factor("Price vs SMA 20", "Trend", f"₱{s20:.2f} ({pct20:+.1f}%)", "BEARISH", -1.0, 15, "Trading below 20-period average; short-term weakness.")
        else:
            add_factor("Price vs SMA 20", "Trend", f"₱{s20:.2f} ({pct20:+.1f}%)", "NEUTRAL", 0.0, 15, "Consolidating near the 20-period moving average.")

    # 2. Medium-term Trend: Price vs SMA 50
    s50 = sma50[-1]
    if s50 is not None:
        pct50 = ((ref_price - s50) / s50) * 100
        if pct50 >= 1.5:
            add_factor("Price vs SMA 50", "Trend", f"₱{s50:.2f} ({pct50:+.1f}%)", "BULLISH", 1.0, 15, "Above 50-period trendline; medium-term buyers in control.")
        elif pct50 <= -1.5:
            add_factor("Price vs SMA 50", "Trend", f"₱{s50:.2f} ({pct50:+.1f}%)", "BEARISH", -1.0, 15, "Below 50-period trendline; medium-term pressure.")
        else:
            add_factor("Price vs SMA 50", "Trend", f"₱{s50:.2f} ({pct50:+.1f}%)", "NEUTRAL", 0.0, 15, "Testing the 50-period moving average pivot.")

    # 3. Long-term Regime: Price vs SMA 200 (and 50/200 cross)
    s200 = sma200[-1]
    if s200 is not None:
        pct200 = ((ref_price - s200) / s200) * 100
        if ref_price > s200 and (s50 is None or s50 >= s200):
            add_factor("Long-Term Regime (SMA 200)", "Trend", f"₱{s200:.2f} ({pct200:+.1f}%)", "BULLISH", 1.0, 15, "Above 200-period baseline; primary secular trend is bullish.")
        elif ref_price < s200 and (s50 is None or s50 < s200):
            add_factor("Long-Term Regime (SMA 200)", "Trend", f"₱{s200:.2f} ({pct200:+.1f}%)", "BEARISH", -1.0, 15, "Below 200-period baseline; rallies face overhead long-term resistance.")
        else:
            add_factor("Long-Term Regime (SMA 200)", "Trend", f"₱{s200:.2f} ({pct200:+.1f}%)", "NEUTRAL", 0.0, 15, "Transitional regime between 50- and 200-period averages.")

    # 4. MACD (12, 26, 9) Momentum
    m_cur, ms_cur, mh_cur = macd_line[-1], macd_sig[-1], macd_hist[-1]
    mh_prev = macd_hist[-2] if len(macd_hist) >= 2 else None
    if m_cur is not None and ms_cur is not None and mh_cur is not None:
        if m_cur > ms_cur and (mh_prev is None or mh_cur >= mh_prev):
            add_factor("MACD (12, 26, 9)", "Momentum", f"{m_cur:+.2f} vs {ms_cur:+.2f}", "BULLISH", 1.0, 20, "MACD above signal with expanding positive momentum.")
        elif m_cur > ms_cur:
            add_factor("MACD (12, 26, 9)", "Momentum", f"{m_cur:+.2f} vs {ms_cur:+.2f}", "BULLISH", 0.5, 20, "MACD above signal, though histogram momentum is moderating.")
        elif m_cur < ms_cur and (mh_prev is None or mh_cur <= mh_prev):
            add_factor("MACD (12, 26, 9)", "Momentum", f"{m_cur:+.2f} vs {ms_cur:+.2f}", "BEARISH", -1.0, 20, "MACD below signal with accelerating downward momentum.")
        else:
            add_factor("MACD (12, 26, 9)", "Momentum", f"{m_cur:+.2f} vs {ms_cur:+.2f}", "BEARISH", -0.5, 20, "MACD below signal, but selling momentum is easing.")

    # 5. RSI (14)
    r_cur = rsi14[-1]
    if r_cur is not None:
        if r_cur <= 30:
            add_factor("RSI (14)", "Momentum", f"{r_cur:.1f}", "BULLISH", 1.0, 15, "Oversold (≤ 30); elevated probability of mean-reversion bounce.")
        elif r_cur >= 70:
            add_factor("RSI (14)", "Momentum", f"{r_cur:.1f}", "BEARISH", -1.0, 15, "Overbought (≥ 70); stretched short-term gains, pullback risk.")
        elif r_cur >= 55:
            add_factor("RSI (14)", "Momentum", f"{r_cur:.1f}", "BULLISH", 0.4, 15, "Healthy bullish momentum without being overbought.")
        elif r_cur <= 45:
            add_factor("RSI (14)", "Momentum", f"{r_cur:.1f}", "BEARISH", -0.4, 15, "Subdued momentum below 45; buyers have not fully stepped in.")
        else:
            add_factor("RSI (14)", "Momentum", f"{r_cur:.1f}", "NEUTRAL", 0.0, 15, "Balanced neutral RSI zone (45–55).")

    # 6. Bollinger Bands (20, 2σ)
    bu, bm, bl = bb_upper[-1], bb_mid[-1], bb_lower[-1]
    if bu is not None and bl is not None and bu > bl:
        pct_b = (ref_price - bl) / (bu - bl)
        if pct_b <= 0.15:
            add_factor("Bollinger Band %B", "Volatility", f"{pct_b * 100:.0f}% (₱{bl:.2f}–₱{bu:.2f})", "BULLISH", 0.8, 10, "Near lower Bollinger band; potential value/rebound zone.")
        elif pct_b >= 0.85:
            add_factor("Bollinger Band %B", "Volatility", f"{pct_b * 100:.0f}% (₱{bl:.2f}–₱{bu:.2f})", "BEARISH", -0.8, 10, "Near upper Bollinger band; short-term profit-taking zone.")
        else:
            add_factor("Bollinger Band %B", "Volatility", f"{pct_b * 100:.0f}% (₱{bl:.2f}–₱{bu:.2f})", "NEUTRAL", 0.0, 10, "Trading comfortably inside the 20-day volatility envelope.")

    # 7. Order Book Depth Imbalance (Tier 2 confirmation)
    if ob_levels:
        bid_sum = sum(int(l.get("bid_vol") or 0) for l in ob_levels[:5])
        ask_sum = sum(int(l.get("ask_vol") or 0) for l in ob_levels[:5])
        total_top5 = bid_sum + ask_sum
        if total_top5 > 0:
            imbalance = (bid_sum - ask_sum) / total_top5  # -1..+1
            if imbalance >= 0.25:
                add_factor("Order Book Top-5 Depth", "Microstructure", f"Bid {bid_sum:,} vs Ask {ask_sum:,}", "BULLISH", 0.7, 5, "Bid depth outweighs ask depth near the inside spread.")
            elif imbalance <= -0.25:
                add_factor("Order Book Top-5 Depth", "Microstructure", f"Bid {bid_sum:,} vs Ask {ask_sum:,}", "BEARISH", -0.7, 5, "Heavier ask supply stacked near the inside spread.")
            else:
                add_factor("Order Book Top-5 Depth", "Microstructure", f"Bid {bid_sum:,} vs Ask {ask_sum:,}", "NEUTRAL", 0.0, 5, "Balanced bid/ask liquidity across Top 5 levels.")

    # 8. Analyst Consensus Upside
    if consensus and consensus["target_avg"]:
        target_avg = float(consensus["target_avg"])
        upside = ((target_avg - ref_price) / ref_price) * 100
        if upside >= 15:
            add_factor("Analyst Consensus", "Fundamental", f"₱{target_avg:.2f} ({upside:+.1f}%)", "BULLISH", 0.8, 5, f"{consensus['rating_label']} rating ({consensus['rating']}/5) with >15% implied upside.")
        elif upside <= -5:
            add_factor("Analyst Consensus", "Fundamental", f"₱{target_avg:.2f} ({upside:+.1f}%)", "BEARISH", -0.8, 5, "Trading above average analyst target price.")
        else:
            add_factor("Analyst Consensus", "Fundamental", f"₱{target_avg:.2f} ({upside:+.1f}%)", "NEUTRAL", 0.0, 5, "Trading near consensus fair value range.")

    total_weight = sum(f["weight"] for f in factors) or 1
    composite_score = round(
        (sum(f["score"] * f["weight"] for f in factors) / total_weight) * 100, 1
    )
    stance = _stance_from_score(composite_score)

    # Key support, resistance, and ATR-based risk reference
    recent_20_lows = lows[-20:]
    recent_20_highs = highs[-20:]
    recent_60_lows = lows[-60:]
    recent_60_highs = highs[-60:]
    support_near = min(recent_20_lows)
    resistance_near = max(recent_20_highs)
    support_major = min(recent_60_lows)
    resistance_major = max(recent_60_highs)
    atr_val = atr14[-1] or (ref_price * 0.02)
    stop_ref = max(0.01, ref_price - 1.5 * atr_val)
    target_tech = ref_price + 2.0 * atr_val

    # Recent historical crossover events (last 180 bars -> latest 12 events)
    events: list[dict[str, Any]] = []
    start_idx = max(1, len(bars) - 250)
    for i in range(start_idx, len(bars)):
        # MACD crossover
        if (
            macd_line[i] is not None
            and macd_sig[i] is not None
            and macd_line[i - 1] is not None
            and macd_sig[i - 1] is not None
        ):
            if macd_line[i - 1] <= macd_sig[i - 1] and macd_line[i] > macd_sig[i]:
                events.append(
                    {
                        "date": dates[i],
                        "price": closes[i],
                        "action": "BUY",
                        "trigger": "MACD Bullish Crossover",
                        "detail": f"MACD ({macd_line[i]:+.2f}) crossed above Signal ({macd_sig[i]:+.2f})",
                    }
                )
            elif macd_line[i - 1] >= macd_sig[i - 1] and macd_line[i] < macd_sig[i]:
                events.append(
                    {
                        "date": dates[i],
                        "price": closes[i],
                        "action": "SELL",
                        "trigger": "MACD Bearish Crossover",
                        "detail": f"MACD ({macd_line[i]:+.2f}) crossed below Signal ({macd_sig[i]:+.2f})",
                    }
                )
        # SMA 20 / SMA 50 crossover
        if (
            sma20[i] is not None
            and sma50[i] is not None
            and sma20[i - 1] is not None
            and sma50[i - 1] is not None
        ):
            if sma20[i - 1] <= sma50[i - 1] and sma20[i] > sma50[i]:
                events.append(
                    {
                        "date": dates[i],
                        "price": closes[i],
                        "action": "BUY",
                        "trigger": "SMA 20/50 Bullish Cross",
                        "detail": f"SMA 20 (₱{sma20[i]:.2f}) crossed above SMA 50 (₱{sma50[i]:.2f})",
                    }
                )
            elif sma20[i - 1] >= sma50[i - 1] and sma20[i] < sma50[i]:
                events.append(
                    {
                        "date": dates[i],
                        "price": closes[i],
                        "action": "SELL",
                        "trigger": "SMA 20/50 Bearish Cross",
                        "detail": f"SMA 20 (₱{sma20[i]:.2f}) crossed below SMA 50 (₱{sma50[i]:.2f})",
                    }
                )

    events.sort(key=lambda e: e["date"], reverse=True)
    recent_events = events[:12]

    # Chart overlay arrays aligned by bar_ts
    overlays = [
        {
            "bar_ts": dates[i],
            "sma20": _round_opt(sma20[i], 2),
            "sma50": _round_opt(sma50[i], 2),
            "sma200": _round_opt(sma200[i], 2),
        }
        for i in range(len(bars))
    ]

    rel_vol = (volumes[-1] / vol_sma20[-1]) if (vol_sma20[-1] and vol_sma20[-1] > 0) else None

    return {
        "code": ticker,
        "timeframe": timeframe,
        "as_of_date": ref_date,
        "ref_price": round(ref_price, 2),
        "stance": stance,
        "composite_score": composite_score,
        "bullish_count": sum(1 for f in factors if f["signal"] == "BULLISH"),
        "neutral_count": sum(1 for f in factors if f["signal"] == "NEUTRAL"),
        "bearish_count": sum(1 for f in factors if f["signal"] == "BEARISH"),
        "indicators": {
            "sma20": _round_opt(s20, 2),
            "sma50": _round_opt(s50, 2),
            "sma200": _round_opt(s200, 2),
            "rsi14": _round_opt(r_cur, 2),
            "macd": _round_opt(m_cur, 3),
            "macd_signal": _round_opt(ms_cur, 3),
            "macd_hist": _round_opt(mh_cur, 3),
            "bb_upper": _round_opt(bu, 2),
            "bb_mid": _round_opt(bm, 2),
            "bb_lower": _round_opt(bl, 2),
            "atr14": _round_opt(atr_val, 2),
            "rel_volume_20d": _round_opt(rel_vol, 2),
        },
        "levels": {
            "support_20d": round(support_near, 2),
            "resistance_20d": round(resistance_near, 2),
            "support_60d": round(support_major, 2),
            "resistance_60d": round(resistance_major, 2),
            "atr_stop_ref": round(stop_ref, 2),
            "atr_target_ref": round(target_tech, 2),
        },
        "factors": factors,
        "recent_signals": recent_events,
        "overlays": overlays,
        "disclaimer": (
            "Quantitative trend & momentum analysis generated from historical local data. "
            "For informational and educational purposes only — not personalized financial advice."
        ),
    }
