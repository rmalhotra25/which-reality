"""Predictor tests: mocked Polygon data and Claude, no live calls."""
import copy
import json

import pytest

from services import predictor as pred


def _data(missing=("sector",)):
    return {
        "ticker": "AAPL",
        "company_name": "Apple Inc.",
        "current_price": 200.0,
        "data_as_of": "2026-12-11T14:30:00+00:00",
        "fundamentals": {
            "market_cap": 3_000_000_000_000.0,
            "sector": None,
            "industry": "Electronic Computers",
            "revenue_ttm": 400_000_000_000.0,
            "eps_ttm": 8.0,
            "pe_ratio": 25.0,
            "performance": {"1m_pct": 2.0, "3m_pct": 5.0, "1y_pct": 20.0},
            "missing_fields": list(missing),
        },
    }


def _model(**overrides):
    horizon = {
        "bull": {"low": 220, "high": 240},
        "base": {"low": 195, "high": 215},
        "bear": {"low": 170, "high": 190},
        "drivers": "Services growth and buybacks.",
        "assumptions": "Margins hold near current levels.",
        "invalidation": "A guidance cut or margin break.",
    }
    model = {
        "horizons": {h: copy.deepcopy(horizon) for h in pred.HORIZONS},
        "key_risks": ["Valuation multiple compression."],
        "data_limitations": ["Sector not available."],
        "disclaimer": "Model tried to overwrite this.",
        "recommendation": "buy",
    }
    model.update(overrides)
    return model


@pytest.fixture(autouse=True)
def clear_cache():
    pred._CACHE.clear()
    yield
    pred._CACHE.clear()


def test_schema_disclaimer_and_implied_returns():
    out = pred.run_predictor(
        "aapl",
        fetch_fn=lambda t: _data(),
        claude_fn=lambda s, u: json.dumps(_model()),
    )
    assert out["ticker"] == "AAPL"
    assert out["disclaimer"] == pred.DISCLAIMER
    assert "recommendation" not in out
    assert set(out["horizons"]) == {"1m", "1y", "3y", "5y"}
    bull = out["horizons"]["1y"]["bull"]
    assert bull["implied_return_pct"] == {"low": 10.0, "high": 20.0}
    bear = out["horizons"]["1y"]["bear"]
    assert bear["implied_return_pct"] == {"low": -15.0, "high": -5.0}
    assert any("sector" in note for note in out["data_limitations"])


def test_fenced_json_is_parsed():
    text = "```json\n" + json.dumps(_model()) + "\n```"
    out = pred.run_predictor(
        "AAPL", fetch_fn=lambda t: _data(), claude_fn=lambda s, u: text)
    assert out["current_price"] == 200.0


def test_bad_range_ordering_retries_once_then_succeeds():
    bad = _model()
    bad["horizons"]["1y"]["bear"] = {"low": 210, "high": 230}
    replies = [json.dumps(bad), json.dumps(_model())]
    prompts = []

    def fake_claude(system, user):
        prompts.append(user)
        return replies.pop(0)

    out = pred.run_predictor(
        "AAPL", fetch_fn=lambda t: _data(), claude_fn=fake_claude)
    assert out["horizons"]["1y"]["bear"]["low"] == 170
    assert len(prompts) == 2
    assert "rejected" in prompts[1]


def test_bad_range_ordering_twice_returns_error():
    bad = _model()
    bad["horizons"]["5y"]["bull"] = {"low": 100, "high": 110}
    with pytest.raises(pred.PredictorError) as exc:
        pred.run_predictor(
            "AAPL",
            fetch_fn=lambda t: _data(),
            claude_fn=lambda s, u: json.dumps(bad),
        )
    assert exc.value.status_code == 502


def test_missing_horizon_field_rejected():
    bad = _model()
    del bad["horizons"]["3y"]["invalidation"]
    with pytest.raises(ValueError):
        pred.validate_horizons(bad)


def test_invalid_ticker_format_404():
    with pytest.raises(pred.PredictorError) as exc:
        pred.run_predictor("not a ticker!!")
    assert exc.value.status_code == 404


def test_cache_hit_avoids_second_claude_call():
    calls = []

    def fake_claude(system, user):
        calls.append(user)
        return json.dumps(_model())

    first = pred.run_predictor(
        "AAPL", fetch_fn=lambda t: _data(), claude_fn=fake_claude)
    second = pred.run_predictor(
        "AAPL", fetch_fn=lambda t: _data(), claude_fn=fake_claude)
    assert first == second
    assert len(calls) == 1


def test_fetch_market_data_missing_fields_and_derived_eps(monkeypatch):
    from services import polygon_client

    monkeypatch.setattr(polygon_client, "get_ticker_snapshot",
                        lambda t: {"price": 200.0, "prev_close": 198.0})
    monkeypatch.setattr(polygon_client, "get_ticker_details", lambda t: {
        "name": "Apple Inc.", "market_cap": None,
        "shares_outstanding": 100.0, "sic_description": None,
    })
    monkeypatch.setattr(polygon_client, "get_financials",
                        lambda t: {"revenue": None, "net_income": 800.0})
    monkeypatch.setattr(polygon_client, "get_dated_closes",
                        lambda t, days=380: [])
    data = pred.fetch_market_data("AAPL")
    f = data["fundamentals"]
    assert f["eps_ttm"] == 8.0
    assert f["pe_ratio"] == 25.0
    assert f["revenue_ttm"] is None
    for field in ("market_cap", "sector", "industry", "revenue_ttm",
                  "performance.1m_pct"):
        assert field in f["missing_fields"]


def test_fetch_market_data_unknown_ticker_404(monkeypatch):
    from services import polygon_client

    monkeypatch.setattr(polygon_client, "get_ticker_snapshot", lambda t: {})
    monkeypatch.setattr(polygon_client, "get_ticker_details", lambda t: {})
    monkeypatch.setattr(polygon_client, "get_dated_closes",
                        lambda t, days=380: [])
    with pytest.raises(pred.PredictorError) as exc:
        pred.fetch_market_data("ZZZZ")
    assert exc.value.status_code == 404


def _mock_polygon(monkeypatch, snapshot, details, dated_closes):
    from services import polygon_client

    monkeypatch.setattr(polygon_client, "get_ticker_snapshot",
                        lambda t: snapshot)
    monkeypatch.setattr(polygon_client, "get_ticker_details",
                        lambda t: details)
    monkeypatch.setattr(polygon_client, "get_financials", lambda t: {})
    monkeypatch.setattr(polygon_client, "get_dated_closes",
                        lambda t, days=380: dated_closes)


def test_snapshot_empty_falls_back_to_latest_daily_close(monkeypatch):
    from datetime import date, timedelta

    closes = [(date(2026, 12, 10) - timedelta(days=i), 100.0 + i)
              for i in range(30, -1, -1)]
    # Live failure mode: snapshot zeroed, details fine, aggregates fine.
    _mock_polygon(
        monkeypatch,
        snapshot={"price": 0, "prev_close": 0},
        details={"name": "Amazon.com, Inc.", "market_cap": 1.0,
                 "shares_outstanding": None, "sic_description": "Retail"},
        dated_closes=closes,
    )
    data = pred.fetch_market_data("AMZN")
    assert data["current_price"] == 100.0
    assert data["data_as_of"] == "2026-12-10"
    assert "latest daily close" in data["price_note"]
    assert "2026-12-10" in data["price_note"]
    # The note reaches the response limitations and the Claude prompt.
    out = pred.run_predictor(
        "AMZN", fetch_fn=lambda t: data,
        claude_fn=lambda s, u: json.dumps(_model()))
    assert any("latest daily close" in n for n in out["data_limitations"])
    assert "latest daily close" in pred.build_user_prompt(data)


def test_snapshot_price_present_uses_snapshot(monkeypatch):
    from datetime import date

    _mock_polygon(
        monkeypatch,
        snapshot={"price": 205.5, "prev_close": 200.0},
        details={"name": "Apple Inc.", "market_cap": 1.0,
                 "shares_outstanding": None, "sic_description": None},
        dated_closes=[(date(2026, 12, 10), 190.0)],
    )
    data = pred.fetch_market_data("AAPL")
    assert data["current_price"] == 205.5
    assert data["price_note"] is None


def test_no_price_anywhere_but_name_503(monkeypatch):
    _mock_polygon(
        monkeypatch,
        snapshot={},
        details={"name": "Apple Inc.", "market_cap": 1.0,
                 "shares_outstanding": None, "sic_description": None},
        dated_closes=[],
    )
    with pytest.raises(pred.PredictorError) as exc:
        pred.fetch_market_data("AAPL")
    assert exc.value.status_code == 503


def test_endpoint_with_mocks(monkeypatch):
    # Call the route function directly: httpx is not in requirements,
    # so TestClient is unavailable in this venv.
    from routers import predictor as predictor_router

    monkeypatch.setattr(
        predictor_router, "run_predictor",
        lambda ticker: {"ticker": ticker.upper(),
                        "disclaimer": pred.DISCLAIMER})
    out = predictor_router.predictor({"ticker": "aapl"})
    assert out["ticker"] == "AAPL"
    assert out["disclaimer"] == pred.DISCLAIMER

    def boom(ticker):
        raise pred.PredictorError(404, "No market data found.")

    monkeypatch.setattr(predictor_router, "run_predictor", boom)
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as exc:
        predictor_router.predictor({"ticker": "ZZZZ"})
    assert exc.value.status_code == 404
