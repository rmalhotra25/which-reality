"""Predictor router: POST /api/predictor with {"ticker": "AAPL"}.

Research framework only. This router is separate from the rule-based
engines, setup registry, backtest harness, LIVE status, Book
scoreboard, and position sizing. It writes nothing anywhere.
"""
import logging

from fastapi import APIRouter, Body, HTTPException

from services.predictor import PredictorError, run_predictor

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/predictor", tags=["Predictor"])


@router.post("")
def predictor(body: dict = Body(...)):
    ticker = (body or {}).get("ticker", "")
    try:
        return run_predictor(str(ticker))
    except PredictorError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message)
    except Exception as e:
        logger.error("Predictor failed for %r: %s", ticker, e, exc_info=True)
        raise HTTPException(
            status_code=502,
            detail="Predictor is unavailable right now. Try again shortly.")
