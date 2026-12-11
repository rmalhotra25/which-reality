"""Predictor: AI scenario research framework, fully separate from trading.

This module is deliberately isolated from the rule-based engines, the
setup registry, the backtest harness, LIVE status, the Book scoreboard,
and position sizing. It writes nothing to any journal or database and
its output must never feed a trade decision path. It exists so a user
can see a structured bull / base / bear scenario framework for a ticker.

Data comes only from the existing Polygon client wrapper
(services.polygon_client). Missing fields stay null and are listed in
missing_fields. Nothing is invented: derived values (EPS, P/E,
performance, implied returns) are computed server-side only from
retrieved numbers, and the disclaimer is set server-side.

Cache: in-memory, per ticker per calendar day in America/New_York.
A restart clears it. That is fine for v1 and controls Claude cost.
"""
import copy
import json
import logging
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)

DISCLAIMER = (
    "AI-generated research framework only. Not a price prediction or "
    "recommendation. Actual results will differ. Data is delayed per "
    "Polygon Options Starter plan."
)
DATA_SOURCE = "Polygon (delayed, Options Starter)"
HORIZONS = ("1m", "1y", "3y", "5y")
SCENARIOS = ("bull", "base", "bear")
_TICKER_RE = re.compile(r"^[A-Z][A-Z0-9.\-]{0,9}$")

SYSTEM_PROMPT = (
    "You are a structured equity research analyst producing a scenario "
    "framework, not a forecast. You will be given a ticker, a delayed "
    "current price, and whatever fundamentals were retrieved. Some "
    "fields may be null. Never invent a number that was not supplied, "
    "and never state a peer multiple, growth rate, or margin as fact "
    "unless it is in the supplied data. If you use industry context "
    "from general knowledge, label it as qualitative context, not data. "
    "For each horizon, 1 month, 1 year, 3 years, 5 years, produce "
    "bull, base, and bear price ranges. Ranges must widen as the "
    "horizon lengthens. The 1-month range should reflect volatility "
    "and near-term catalysts, not fundamentals. The 3-year and 5-year "
    "ranges should be driven by industry structure, competitive "
    "position, margin trajectory, capital allocation, and valuation "
    "multiple relative to history, and must include at least one bear "
    "case where the multiple compresses materially. For each horizon "
    "state the key drivers, the explicit assumptions behind the "
    "ranges, and what observable event or data point would invalidate "
    "the base case and move the stock toward bull or bear. Do not "
    "claim precision, do not give a probability, do not recommend "
    "buying, selling, or holding, and do not mention options "
    "strategies. Return only valid JSON matching the supplied schema, "
    "with no markdown fences and no commentary."
)

# In-memory cache: {(ticker, et_date_iso): response_dict}
_CACHE: dict = {}


class PredictorError(Exception):
    """Named failure with an HTTP status the router can surface plainly."""

    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _et_today() -> str:
    return datetime.now(ZoneInfo("America/New_York")).date().isoformat()


def _num(value):
    try:
        if value is None:
            return None
        out = float(value)
        return out if out == out else None  # drop NaN
    except (TypeError, ValueError):
        return None


def _is_rate_limit(exc: Exception) -> bool:
    if getattr(exc, "status_code", None) == 429:
        return True
    name = type(exc).__name__.lower()
    return "ratelimit" in name or "rate_limit" in name or "429" in str(exc)


def _performance_pct(dated_closes, current_price):
    """1m/3m/1y percent change from retrieved daily closes only.

    Uses trading-day offsets (21/63/252) against the latest close in
    the series. A horizon with too little history stays null.
    """
    closes = [c for _, c in (dated_closes or []) if _num(c)]
    perf = {"1m_pct": None, "3m_pct": None, "1y_pct": None}
    if not closes or not current_price:
        return perf
    for key, offset in (("1m_pct", 21), ("3m_pct", 63), ("1y_pct", 252)):
        if len(closes) > offset and closes[-1 - offset]:
            perf[key] = round((current_price / closes[-1 - offset] - 1) * 100, 2)
    return perf


def fetch_market_data(ticker: str) -> dict:
    """Retrieve real data via the existing Polygon client wrapper.

    Mapping to existing polygon_client methods:
    - get_ticker_snapshot: current price (day close, prev close fallback)
    - get_dated_closes: daily closes for 1m/3m/1y performance, and
      the price fallback when the snapshot has no price. On the
      Options Starter plan the stocks snapshot can come back empty
      or zeroed while daily aggregates still work (the rest of the
      app prices from aggregates), so the latest daily close is
      used as the delayed current price and labeled as such.
    - get_ticker_details: company name, market cap, SIC description
      (used as industry; the wrapper exposes no sector, so sector
      stays null and is listed as missing)
    - get_financials: latest annual revenue and net income
    EPS is net income divided by weighted shares outstanding, and
    P/E is price divided by EPS, only when every input was retrieved.
    """
    from services import polygon_client

    try:
        snapshot = polygon_client.get_ticker_snapshot(ticker) or {}
        details = polygon_client.get_ticker_details(ticker) or {}
    except Exception as e:
        if _is_rate_limit(e):
            raise PredictorError(
                429, "Polygon rate limit reached. Wait a minute and try again.")
        raise PredictorError(
            503, "Market data is unavailable right now. Try again shortly.")

    try:
        dated_closes = polygon_client.get_dated_closes(ticker, days=380) or []
    except Exception:
        dated_closes = []

    price = _num(snapshot.get("price")) or _num(snapshot.get("prev_close"))
    price_note = None
    data_as_of = datetime.now(timezone.utc).isoformat()
    if not price:
        # Snapshot empty or zeroed (seen live on Options Starter for
        # liquid tickers): fall back to the latest daily close from
        # aggregates, the same source other tabs price from.
        for close_date, close in reversed(dated_closes):
            close = _num(close)
            if close:
                price = close
                date_label = (
                    close_date.isoformat()
                    if hasattr(close_date, "isoformat")
                    else str(close_date))
                data_as_of = date_label
                price_note = (
                    "Current price is the latest daily close retrieved "
                    f"from Polygon aggregates ({date_label}, delayed), "
                    "because the snapshot endpoint returned no price.")
                break
    if not price and not details.get("name"):
        raise PredictorError(
            404, f"No market data found for ticker {ticker}. "
                 "Check the symbol and try again.")
    if not price:
        raise PredictorError(
            503, f"No current price available for {ticker} right now. "
                 "Try again shortly.")

    try:
        financials = polygon_client.get_financials(ticker) or {}
    except Exception as e:
        if _is_rate_limit(e):
            raise PredictorError(
                429, "Polygon rate limit reached. Wait a minute and try again.")
        financials = {}

    revenue = _num(financials.get("revenue"))
    net_income = _num(financials.get("net_income"))
    shares = _num(details.get("shares_outstanding"))
    eps = round(net_income / shares, 4) if net_income is not None and shares else None
    pe = round(price / eps, 2) if eps and eps > 0 else None

    fundamentals = {
        "market_cap": _num(details.get("market_cap")),
        "sector": None,
        "industry": details.get("sic_description") or None,
        "revenue_ttm": revenue,
        "eps_ttm": eps,
        "pe_ratio": pe,
        "performance": _performance_pct(dated_closes, price),
        "missing_fields": [],
    }
    for field in ("market_cap", "sector", "industry", "revenue_ttm",
                  "eps_ttm", "pe_ratio"):
        if fundamentals[field] is None:
            fundamentals["missing_fields"].append(field)
    for field, value in fundamentals["performance"].items():
        if value is None:
            fundamentals["missing_fields"].append(f"performance.{field}")

    return {
        "ticker": ticker,
        "company_name": details.get("name") or "",
        "current_price": round(price, 2),
        "data_as_of": data_as_of,
        "price_note": price_note,
        "fundamentals": fundamentals,
    }


def build_user_prompt(data: dict) -> str:
    f = data["fundamentals"]
    schema = {
        "horizons": {
            h: {
                "bull": {"low": None, "high": None},
                "base": {"low": None, "high": None},
                "bear": {"low": None, "high": None},
                "drivers": "", "assumptions": "", "invalidation": "",
            } for h in HORIZONS
        },
        "key_risks": [""],
        "data_limitations": [""],
    }
    lines = [
        f"Ticker: {data['ticker']}",
        f"Company name: {data['company_name'] or 'not available'}",
        f"Current price (delayed): {data['current_price']}",
        f"Data as of: {data['data_as_of']}",
        f"Price note: {data.get('price_note') or 'snapshot price'}",
        f"Sector: {f['sector']}",
        f"Industry: {f['industry']}",
        f"Market cap: {f['market_cap']}",
        f"Revenue (latest annual filing retrieved): {f['revenue_ttm']}",
        f"EPS (derived from retrieved net income and shares): {f['eps_ttm']}",
        f"P/E (derived from price and EPS): {f['pe_ratio']}",
        f"Performance 1m pct: {f['performance']['1m_pct']}",
        f"Performance 3m pct: {f['performance']['3m_pct']}",
        f"Performance 1y pct: {f['performance']['1y_pct']}",
        f"Missing fields: {', '.join(f['missing_fields']) or 'none'}",
        "",
        "Produce the scenario framework for this company. Where a "
        "field is null, say so in data_limitations and widen the "
        "ranges accordingly rather than estimating the missing figure. "
        "For every horizon, bear low must be at or below base low, "
        "base low at or below bull low, and the same ordering must "
        "hold for the highs. Each low must be at or below its high. "
        "Return only JSON in exactly this shape:",
        json.dumps(schema),
    ]
    return "\n".join(lines)


def call_claude(system: str, user: str) -> str:
    """One Claude call, same client pattern as services.claude_analyst."""
    import anthropic
    from config import settings
    from services.claude_analyst import MODEL

    if not settings.anthropic_api_key:
        raise PredictorError(
            503, "AI analysis is not configured on this server.")
    client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
    try:
        msg = client.messages.create(
            model=MODEL,
            max_tokens=4096,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
    except Exception as e:
        if _is_rate_limit(e):
            raise PredictorError(
                429, "AI rate limit reached. Wait a minute and try again.")
        logger.warning("Predictor Claude call failed: %s", e)
        raise PredictorError(
            503, "AI analysis is unavailable right now. Try again shortly.")
    parts = [b.text for b in msg.content if getattr(b, "type", None) == "text"]
    return "".join(parts)


def parse_model_json(text: str) -> dict:
    cleaned = (text or "").strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("model response contained no JSON object")
    parsed = json.loads(cleaned[start:end + 1])
    if not isinstance(parsed, dict):
        raise ValueError("model response was not a JSON object")
    return parsed


def validate_horizons(model: dict) -> dict:
    """Validate shape and range ordering. Returns cleaned horizons.

    Raises ValueError with a plain reason on any problem. Only the
    fields the schema allows are kept, so stray model fields such as
    a disclaimer or a recommendation never reach the response.
    """
    horizons = model.get("horizons")
    if not isinstance(horizons, dict):
        raise ValueError("horizons missing or not an object")
    cleaned = {}
    for h in HORIZONS:
        entry = horizons.get(h)
        if not isinstance(entry, dict):
            raise ValueError(f"horizon {h} missing")
        out = {}
        for scenario in SCENARIOS:
            band = entry.get(scenario)
            if not isinstance(band, dict):
                raise ValueError(f"{h} {scenario} missing")
            low, high = _num(band.get("low")), _num(band.get("high"))
            if low is None or high is None or low <= 0 or high <= 0:
                raise ValueError(f"{h} {scenario} range is not numeric")
            if low > high:
                raise ValueError(f"{h} {scenario} low is above its high")
            out[scenario] = {"low": round(low, 2), "high": round(high, 2)}
        if not (out["bear"]["low"] <= out["base"]["low"] <= out["bull"]["low"]):
            raise ValueError(f"{h} lows are not ordered bear, base, bull")
        if not (out["bear"]["high"] <= out["base"]["high"] <= out["bull"]["high"]):
            raise ValueError(f"{h} highs are not ordered bear, base, bull")
        for field in ("drivers", "assumptions", "invalidation"):
            value = entry.get(field)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{h} {field} missing")
            out[field] = value.strip()
        cleaned[h] = out
    return cleaned


def _string_list(model: dict, field: str) -> list:
    value = model.get(field)
    if not isinstance(value, list):
        return []
    return [str(v).strip() for v in value if str(v).strip()]


def build_response(data: dict, model: dict) -> dict:
    """Assemble the final response. Server owns disclaimer and returns."""
    horizons = validate_horizons(model)
    price = data["current_price"]
    for entry in horizons.values():
        for scenario in SCENARIOS:
            band = entry[scenario]
            band["implied_return_pct"] = {
                "low": round((band["low"] / price - 1) * 100, 2),
                "high": round((band["high"] / price - 1) * 100, 2),
            }
    limitations = _string_list(model, "data_limitations")
    if data.get("price_note") and data["price_note"] not in limitations:
        limitations.insert(0, data["price_note"])
    missing = data["fundamentals"]["missing_fields"]
    if missing:
        note = ("Fields not available from Polygon and left blank: "
                + ", ".join(missing) + ".")
        if note not in limitations:
            limitations.append(note)
    if data["fundamentals"]["revenue_ttm"] is not None:
        limitations.append(
            "Revenue is the latest annual filing retrieved from Polygon, "
            "not a trailing four quarter sum.")
    return {
        "ticker": data["ticker"],
        "company_name": data["company_name"],
        "current_price": price,
        "data_as_of": data["data_as_of"],
        "data_source": DATA_SOURCE,
        "fundamentals": data["fundamentals"],
        "horizons": horizons,
        "key_risks": _string_list(model, "key_risks"),
        "data_limitations": limitations,
        "disclaimer": DISCLAIMER,
    }


def run_predictor(ticker: str, fetch_fn=None, claude_fn=None) -> dict:
    """Full flow with one correction retry on invalid model output."""
    symbol = (ticker or "").strip().upper()
    if not _TICKER_RE.match(symbol):
        raise PredictorError(
            404, f"No market data found for ticker {ticker!r}. "
                 "Check the symbol and try again.")
    cache_key = (symbol, _et_today())
    if cache_key in _CACHE:
        return copy.deepcopy(_CACHE[cache_key])

    data = (fetch_fn or fetch_market_data)(symbol)
    user_prompt = build_user_prompt(data)
    call = claude_fn or call_claude

    last_error = None
    for attempt in range(2):
        prompt = user_prompt
        if attempt == 1:
            prompt += (
                "\n\nYour previous response was rejected: "
                f"{last_error}. Return corrected JSON only, with bear, "
                "base, bull ranges ordered low to high in every horizon."
            )
        text = call(SYSTEM_PROMPT, prompt)
        try:
            response = build_response(data, parse_model_json(text))
        except (ValueError, json.JSONDecodeError) as e:
            last_error = str(e)
            logger.warning(
                "Predictor model output rejected for %s (attempt %d): %s",
                symbol, attempt + 1, e)
            continue
        _CACHE[cache_key] = copy.deepcopy(response)
        return response
    raise PredictorError(
        502, "The AI returned a scenario framework that failed "
             "validation twice, so nothing is shown. Try again shortly.")
