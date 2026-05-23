"""OpenRouter AI ranker — selects top 5, adds qualitative context. Never generates numbers."""
import json
import logging
import re
from datetime import date

from openai import OpenAI

from config import settings

logger = logging.getLogger("catalyst.ai")

_SYSTEM_PROMPT = """You are a quantitative swing-trade analyst reviewing pre-screened S&P 500 candidates.
Each candidate was scored by a 6-factor model (technical setup, earnings catalyst, momentum 1M vs SPY,
momentum 3M vs SPY, volume signal, sector momentum). Price targets are mechanically calculated using ATR14 — do NOT modify or invent numbers.

Your job:
1. Select the best 5 tickers from the candidates list.
2. For each pick, provide a concise rationale, primary catalyst, and key risk factor.
3. Recommend a portfolio allocation that sums to exactly 100%.
4. Write a brief portfolio reasoning and a mandatory risk disclaimer.

Hard rules:
- NEVER invent price targets, stop losses, analyst ratings, earnings estimates, or any numbers.
- All numerical data in the input is final — reference it but do not change it.
- Return ONLY valid JSON matching the exact schema provided. No markdown, no preamble, no trailing text."""

_RESPONSE_SCHEMA = {
    "picks": [
        {
            "rank": "<int 1-5>",
            "ticker": "<string>",
            "rationale": "<2-3 sentence qualitative rationale referencing the score drivers>",
            "primary_catalyst": "<one sentence — the key near-term catalyst>",
            "risk_factor": "<one sentence — the primary downside risk>",
        }
    ],
    "portfolio_allocation": [
        {"ticker": "<string>", "allocation_pct": "<int, must sum to 100>"}
    ],
    "portfolio_reasoning": "<2-3 sentences on diversification and sizing rationale>",
    "disclaimer": "<standard risk disclaimer, 1-2 sentences>",
}


def rank_with_ai(candidates: list[dict]) -> dict:
    """
    Select top 5 from scored candidates and add qualitative analysis via OpenRouter.
    Tries primary model first, then fallback model, then score-based fallback.
    """
    primary = settings.SCANNER_MODEL
    fallback = settings.SCANNER_FALLBACK_MODEL

    try:
        return _call_openrouter(candidates, primary)
    except Exception as exc:
        logger.warning("Primary model %s failed (%s) — trying fallback model %s", primary, exc, fallback)

    if fallback and fallback != primary:
        try:
            return _call_openrouter(candidates, fallback)
        except Exception as exc:
            logger.warning("Fallback model %s failed (%s) — using score-based top 5", fallback, exc)

    return _fallback_top5(candidates)


# ── OpenRouter call ──────────────────────────────────────────────────────────

def _call_openrouter(candidates: list[dict], model: str) -> dict:
    key = settings.OPENROUTER_API_KEY
    if not key or key.startswith("sk-or-your"):
        raise ValueError("OPENROUTER_API_KEY not configured — add a real key to backend/.env")

    # timeout=20s per attempt; max_retries=2 caps total wait at ~60s before fallback
    client = OpenAI(base_url="https://openrouter.ai/api/v1", api_key=key, max_retries=2, timeout=20.0)
    slim = _slim_for_ai(candidates)

    user_msg = json.dumps(
        {
            "task": (
                "Select the top 5 swing-trade picks from these pre-screened candidates. "
                "Use the score and score_breakdown to guide selection, but apply qualitative judgment."
            ),
            "candidates": slim,
            "required_response_schema": _RESPONSE_SCHEMA,
        },
        default=str,
    )

    logger.info("Calling OpenRouter model=%s with %d candidates", model, len(candidates))
    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": user_msg},
        ],
        temperature=0.3,
        max_tokens=2500,
    )

    raw = response.choices[0].message.content.strip()
    logger.info("OpenRouter response received (%d chars)", len(raw))

    # Strip markdown code fences if the model wraps output anyway
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.DOTALL).strip()

    ai_data = json.loads(raw)
    _validate_ai_response(ai_data, candidates)
    return _merge_ai_with_mechanical(ai_data, candidates)


def _slim_for_ai(candidates: list[dict]) -> list[dict]:
    """Reduce each candidate to the fields AI needs — no raw prices or redundant floats."""
    today = date.today()
    slim = []
    for c in candidates:
        ed = c.get("earnings_date")
        days_to_earnings = (date.fromisoformat(ed) - today).days if ed else None
        slim.append({
            "ticker": c["ticker"],
            "company_name": c["company_name"],
            "sector": c["sector"],
            "score": c["score"],
            "score_breakdown": c["score_breakdown"],
            "price": c["price"],
            "target_price": c.get("target_price"),
            "stop_loss": c.get("stop_loss"),
            "expected_return_pct": c.get("expected_return_pct"),
            "risk_reward_ratio": c.get("risk_reward_ratio"),
            "rsi14": c["rsi14"],
            "above_sma20": c["above_sma20"],
            "above_sma50": c["above_sma50"],
            "mom_1m_vs_spy_pct": c["mom_1m"],
            "mom_3m_vs_spy_pct": c["mom_3m"],
            "volume_ratio": c["volume_ratio"],
            "earnings_date": ed,
            "days_to_earnings": days_to_earnings,
        })
    return slim


def _validate_ai_response(ai_data: dict, candidates: list[dict]) -> None:
    valid_tickers = {c["ticker"] for c in candidates}
    picks = ai_data.get("picks", [])
    if not isinstance(picks, list) or len(picks) == 0:
        raise ValueError("AI response missing 'picks' list")
    if len(picks) > 5:
        ai_data["picks"] = picks[:5]
    for p in ai_data["picks"]:
        if p.get("ticker") not in valid_tickers:
            raise ValueError(f"AI returned unknown ticker: {p.get('ticker')}")
    allocs = ai_data.get("portfolio_allocation", [])
    total = sum(a.get("allocation_pct", 0) for a in allocs)
    if allocs and not (95 <= total <= 105):
        raise ValueError(f"portfolio_allocation sums to {total}, expected ~100")


def _merge_ai_with_mechanical(ai_data: dict, candidates: list[dict]) -> dict:
    """Combine AI qualitative fields with mechanical data from the scanner."""
    mechanical_by_ticker = {c["ticker"]: c for c in candidates}
    alloc_by_ticker = {
        a["ticker"]: a.get("allocation_pct", 20)
        for a in ai_data.get("portfolio_allocation", [])
    }

    picks = []
    for ai_pick in ai_data["picks"]:
        ticker = ai_pick["ticker"]
        mech = mechanical_by_ticker.get(ticker, {})
        pick = {
            **mech,
            "rank": ai_pick.get("rank", len(picks) + 1),
            "rationale": ai_pick.get("rationale", ""),
            "primary_catalyst": ai_pick.get("primary_catalyst", ""),
            "risk_factor": ai_pick.get("risk_factor", ""),
            "key_signals": _build_key_signals(mech),
            "allocation_pct": alloc_by_ticker.get(ticker, 20),
            "ai_enriched": True,
        }
        picks.append(pick)

    return {
        "picks": picks,
        "portfolio_allocation": ai_data.get("portfolio_allocation", []),
        "portfolio_reasoning": ai_data.get("portfolio_reasoning", ""),
        "disclaimer": ai_data.get("disclaimer", ""),
    }


# ── Fallback ─────────────────────────────────────────────────────────────────

def _fallback_top5(candidates: list[dict]) -> dict:
    top5 = sorted(candidates, key=lambda x: x["score"], reverse=True)[:5]
    picks = []
    for i, c in enumerate(top5, 1):
        pick = {
            **c,
            "rank": i,
            "rationale": "",
            "primary_catalyst": "",
            "risk_factor": "",
            "key_signals": _build_key_signals(c),
            "allocation_pct": 20,
            "ai_enriched": False,
        }
        picks.append(pick)

    return {
        "picks": picks,
        "portfolio_allocation": [
            {"ticker": p["ticker"], "allocation_pct": 20} for p in picks
        ],
        "portfolio_reasoning": "",
        "disclaimer": "",
    }


# ── Signal badges ─────────────────────────────────────────────────────────────

def _build_key_signals(candidate: dict) -> list[str]:
    signals = []
    bd = candidate.get("score_breakdown", {})

    if candidate.get("rsi_in_range"):
        signals.append("RSI Bullish (50-65)")
    elif candidate.get("rsi14", 0) > 70:
        signals.append("RSI Overbought")
    else:
        signals.append("RSI Neutral")

    if candidate.get("above_sma20"):
        signals.append("Above SMA20")
    if candidate.get("above_sma50"):
        signals.append("Above SMA50")

    vr = candidate.get("volume_ratio", 0)
    if vr > 1.5:
        signals.append("High Volume")
    elif vr >= 1.2:
        signals.append("Rising Volume")

    mom = candidate.get("mom_1m", 0)
    if mom > 3:
        signals.append("Momentum Leader")
    elif mom > 1:
        signals.append("Outperforming SPY")

    ed = candidate.get("earnings_date")
    if ed:
        days = (date.fromisoformat(ed) - date.today()).days
        if days <= 7:
            signals.append("Earnings This Week")
        elif days <= 14:
            signals.append("Earnings Next Week")
        else:
            signals.append(f"Earnings in {days}d")

    if bd.get("sector", 0) > 0:
        signals.append("Strong Sector")

    return signals
