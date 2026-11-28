"""
Daily digest email via SendGrid.
Required env vars: SENDGRID_API_KEY, SENDGRID_FROM_EMAIL, ALERT_EMAIL
Skips silently if any are missing.
"""
import logging
import os
from datetime import datetime, timedelta, timezone

import requests

logger = logging.getLogger(__name__)

SENDGRID_URL = "https://api.sendgrid.com/v3/mail/send"


def _top_directional(db, limit=5):
    from models.directional_candidate import DirectionalCandidate
    cutoff = datetime.now(tz=timezone.utc) - timedelta(hours=24)
    return (
        db.query(DirectionalCandidate)
        .filter(
            DirectionalCandidate.is_suppressed == False,
            DirectionalCandidate.run_at >= cutoff,
            DirectionalCandidate.rank.isnot(None),
        )
        .order_by(
            DirectionalCandidate.run_at.desc(),
            DirectionalCandidate.rank.asc(),
        )
        .limit(limit)
        .all()
    )


def _top_wheel_puts(limit=5):
    from services.wheel_scanner_service import get_put_cache
    cache = get_put_cache()
    if not cache or not cache.get("candidates"):
        return []
    return cache["candidates"][:limit]


def _recent_alerts(db, limit=10):
    from models.setup_alert import SetupAlert
    cutoff = datetime.now(tz=timezone.utc) - timedelta(hours=48)
    return (
        db.query(SetupAlert)
        .filter(
            SetupAlert.is_suppressed == False,
            SetupAlert.setup_status == "LIVE",
            SetupAlert.fired_at >= cutoff,
            SetupAlert.is_open == True,
        )
        .order_by(SetupAlert.fired_at.desc())
        .limit(limit)
        .all()
    )


def _row(label, value):
    return f"""
      <tr>
        <td style="padding:6px 12px;color:#94a3b8;font-size:13px;white-space:nowrap">{label}</td>
        <td style="padding:6px 12px;color:#e2e8f0;font-size:13px">{value}</td>
      </tr>"""


def _section(title, rows_html):
    return f"""
  <div style="margin-bottom:28px">
    <h2 style="margin:0 0 12px;font-size:15px;font-weight:600;color:#7dd3fc;
               text-transform:uppercase;letter-spacing:0.08em;border-bottom:1px solid #1e293b;
               padding-bottom:8px">{title}</h2>
    <table style="border-collapse:collapse;width:100%">
      {rows_html}
    </table>
  </div>"""


def _build_html(directional, wheel_puts, alerts):
    now_str = datetime.now(tz=timezone.utc).strftime("%b %-d, %Y %H:%M UTC")

    # --- Directional section ---
    if directional:
        dir_rows = ""
        for c in directional:
            bias = getattr(c, "bias", None) or getattr(c, "direction", "")
            score = getattr(c, "score", None)
            score_str = f"{score:.0f}" if score is not None else "--"
            dir_rows += _row(c.ticker, f"{bias}  |  score {score_str}")
    else:
        dir_rows = _row("", "No directional candidates in the last 24h")
    dir_section = _section("Top Directional Candidates", dir_rows)

    # --- Wheel puts section ---
    if wheel_puts:
        put_rows = ""
        for c in wheel_puts:
            ticker = c.get("ticker", "--") if isinstance(c, dict) else getattr(c, "ticker", "--")
            strike = c.get("strike", None) if isinstance(c, dict) else getattr(c, "strike", None)
            expiry = c.get("expiry", "") if isinstance(c, dict) else getattr(c, "expiry", "")
            premium = c.get("premium", None) if isinstance(c, dict) else getattr(c, "premium", None)
            strike_str = f"${strike:.0f}" if strike else "--"
            premium_str = f"${premium:.2f}" if premium else "--"
            put_rows += _row(ticker, f"{strike_str} put  {expiry}  |  premium {premium_str}")
    else:
        put_rows = _row("", "Wheel scanner cache is empty -- check back after 10:30 AM ET")
    put_section = _section("Wheel Candidates (0.30 delta put)", put_rows)

    # --- Setup alerts section ---
    if alerts:
        alert_rows = ""
        for a in alerts:
            fired_str = ""
            if a.fired_at:
                try:
                    fired_str = a.fired_at.strftime("%-m/%-d")
                except Exception:
                    fired_str = str(a.fired_at)[:10]
            action = a.action or "WATCH"
            alert_rows += _row(
                a.ticker,
                f"{a.setup_name}  |  {action}  |  fired {fired_str}",
            )
    else:
        alert_rows = _row("", "No open LIVE alerts in the last 48h")
    alert_section = _section("Open Setup Alerts (last 48h)", alert_rows)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>TradeIQ daily digest</title>
</head>
<body style="margin:0;padding:0;background:#0f172a;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif">
  <div style="max-width:600px;margin:0 auto;padding:32px 16px">
    <div style="margin-bottom:28px">
      <h1 style="margin:0 0 4px;font-size:22px;font-weight:700;color:#f1f5f9">TradeIQ daily digest</h1>
      <p style="margin:0;font-size:12px;color:#475569">{now_str}</p>
    </div>
    {dir_section}
    {put_section}
    {alert_section}
    <p style="margin:32px 0 0;font-size:11px;color:#334155;text-align:center">
      Sent by TradeIQ scheduler. Candidates are for research only, not financial advice.
    </p>
  </div>
</body>
</html>"""


def send_daily_digest(db) -> bool:
    api_key = os.getenv("SENDGRID_API_KEY", "").strip()
    from_email = os.getenv("SENDGRID_FROM_EMAIL", "").strip()
    to_email = os.getenv("ALERT_EMAIL", "").strip()
    if not api_key or not from_email or not to_email:
        logger.warning("email_service: skipping digest -- env vars not set")
        return False

    directional = _top_directional(db)
    wheel_puts = _top_wheel_puts()
    alerts = _recent_alerts(db)
    html = _build_html(directional, wheel_puts, alerts)

    now_str = datetime.now(tz=timezone.utc).strftime("%b %-d")
    subject = f"TradeIQ daily digest -- {now_str}"
    payload = {
        "personalizations": [{"to": [{"email": to_email}]}],
        "from": {"email": from_email},
        "subject": subject,
        "content": [{"type": "text/html", "value": html}],
    }
    resp = requests.post(
        SENDGRID_URL,
        json=payload,
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=15,
    )
    if resp.status_code == 202:
        logger.info("email_service: daily digest sent to %s", to_email)
        return True
    logger.error(
        "email_service: SendGrid returned %s: %s",
        resp.status_code,
        resp.text[:200],
    )
    return False
