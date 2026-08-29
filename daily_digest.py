#!/usr/bin/env python3
"""
Daily Crypto/Stock Digest Agent
--------------------------------
Fetches price + 24h change for a custom list of cryptos and stocks,
pulls a couple of recent headlines per asset, and emails you a digest.

ASSETS TRACKED (edit below):
  Crypto: BTC, ETH, AAVE   (via CoinGecko, free, no API key)
  Stocks: SPCX, CRCL       (via Yahoo Finance, free, no API key)

REQUIREMENTS:
  pip install requests yfinance feedparser resend --break-system-packages

SETUP:
  1. Sign up at https://resend.com (free tier: 100 emails/day, 3000/month)
  2. Get your API key from the Resend dashboard
  3. Set environment variables (see bottom of this file / README) or
     just fill in RESEND_API_KEY, FROM_EMAIL, TO_EMAIL below.
  4. For FROM_EMAIL: Resend gives you a free "onboarding@resend.dev"
     sender for testing that can send to your own verified email
     with zero setup. For a custom domain, verify it in their dashboard.

RUN MANUALLY:
  python3 daily_digest.py

SCHEDULE IT (see SETUP.md for full instructions):
  - Mac/Linux: cron job, e.g. `0 8 * * * /usr/bin/python3 /path/to/daily_digest.py`
  - Anywhere: GitHub Actions scheduled workflow (free, no server needed)
"""

import os
import sys
from datetime import datetime, timedelta

import requests

# ---------------------------------------------------------------------------
# CONFIG — edit this section
# ---------------------------------------------------------------------------

CRYPTO_IDS = {
    "BTC": "bitcoin",
    "ETH": "ethereum",
    "AAVE": "aave",
}

STOCK_TICKERS = ["SPCX", "CRCL"]

# Pull these from environment variables by default (recommended — keeps
# secrets out of the script). You can hardcode them here instead for
# quick local testing, but don't commit real keys to version control.
RESEND_API_KEY = os.environ.get("RESEND_API_KEY", "")
FROM_EMAIL = os.environ.get("DIGEST_FROM_EMAIL", "onboarding@resend.dev")
TO_EMAIL = os.environ.get("DIGEST_TO_EMAIL", "")

NEWS_HEADLINES_PER_ASSET = 2

# Only send an email if at least one asset moved (up or down) by this much.
# When triggered, the LLM writes a one-line "why" for each mover using
# the pulled headlines. Set to 0 to always send / always include a take.
MOVE_THRESHOLD_PCT = 5.0

# Needed only for the "why" take-generation step below.
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")

# ---------------------------------------------------------------------------
# DATA FETCHING
# ---------------------------------------------------------------------------

def _closest_price(prices, target_ts_ms):
    """Given CoinGecko [[timestamp_ms, price], ...] pairs, return the price
    closest to a target timestamp (ms)."""
    if not prices:
        return None
    return min(prices, key=lambda p: abs(p[0] - target_ts_ms))[1]


def get_crypto_historical(coingecko_id):
    """Fetch price ~7 days ago and ~30 days ago for a CoinGecko coin id.
    Returns (week_ago_price, month_ago_price) — either may be None on failure."""
    url = f"https://api.coingecko.com/api/v3/coins/{coingecko_id}/market_chart"
    params = {"vs_currency": "usd", "days": 31}
    try:
        resp = requests.get(url, params=params, timeout=15)
        resp.raise_for_status()
        prices = resp.json().get("prices", [])
    except Exception:
        return None, None

    now_ms = datetime.now().timestamp() * 1000
    week_ago_price = _closest_price(prices, now_ms - 7 * 86400 * 1000)
    month_ago_price = _closest_price(prices, now_ms - 30 * 86400 * 1000)
    return week_ago_price, month_ago_price


def get_crypto_prices():
    """Fetch price + 24h/7d/30d % change for configured cryptos from CoinGecko."""
    ids = ",".join(CRYPTO_IDS.values())
    url = "https://api.coingecko.com/api/v3/coins/markets"
    params = {
        "vs_currency": "usd",
        "ids": ids,
        "price_change_percentage": "24h",
    }
    resp = requests.get(url, params=params, timeout=15)
    resp.raise_for_status()
    data = resp.json()

    by_id = {coin["id"]: coin for coin in data}
    results = {}
    for ticker, coingecko_id in CRYPTO_IDS.items():
        coin = by_id.get(coingecko_id)
        if not coin:
            results[ticker] = {"error": "not found"}
            continue
        price = coin.get("current_price")
        week_ago_price, month_ago_price = get_crypto_historical(coingecko_id)
        week_change_pct = (
            (price - week_ago_price) / week_ago_price * 100
            if price is not None and week_ago_price else None
        )
        month_change_pct = (
            (price - month_ago_price) / month_ago_price * 100
            if price is not None and month_ago_price else None
        )
        results[ticker] = {
            "price": price,
            "change_pct": coin.get("price_change_percentage_24h"),
            "week_ago_price": round(week_ago_price, 2) if week_ago_price else None,
            "week_change_pct": round(week_change_pct, 2) if week_change_pct is not None else None,
            "month_ago_price": round(month_ago_price, 2) if month_ago_price else None,
            "month_change_pct": round(month_change_pct, 2) if month_change_pct is not None else None,
        }
    return results


def _closest_close(hist, target_date):
    """Return the Close price whose trading day is nearest target_date
    (a naive datetime), from a yfinance history DataFrame."""
    dates = hist.index.tz_localize(None) if hist.index.tz is not None else hist.index
    diffs = abs(dates - target_date)
    pos = diffs.argmin()
    return hist["Close"].iloc[pos]


def get_stock_prices():
    """Fetch price + day/week/month change for configured stocks via yfinance."""
    try:
        import yfinance as yf
    except ImportError:
        print("yfinance not installed. Run: pip install yfinance --break-system-packages")
        sys.exit(1)

    results = {}
    for ticker in STOCK_TICKERS:
        try:
            t = yf.Ticker(ticker)
            hist = t.history(period="35d")
            if hist.empty:
                results[ticker] = {"error": "no data"}
                continue

            last_close = hist["Close"].iloc[-1]
            last_date = (
                hist.index[-1].tz_localize(None)
                if hist.index.tz is not None else hist.index[-1]
            )

            change_pct = None
            if len(hist) >= 2:
                prev_close = hist["Close"].iloc[-2]
                change_pct = ((last_close - prev_close) / prev_close) * 100

            week_ago_price = _closest_close(hist, last_date - timedelta(days=7))
            month_ago_price = _closest_close(hist, last_date - timedelta(days=30))

            results[ticker] = {
                "price": round(last_close, 2),
                "change_pct": round(change_pct, 2) if change_pct is not None else None,
                "week_ago_price": round(week_ago_price, 2),
                "week_change_pct": round((last_close - week_ago_price) / week_ago_price * 100, 2),
                "month_ago_price": round(month_ago_price, 2),
                "month_change_pct": round((last_close - month_ago_price) / month_ago_price * 100, 2),
            }
        except Exception as e:
            results[ticker] = {"error": str(e)}
    return results


def get_headlines(query, max_items=NEWS_HEADLINES_PER_ASSET):
    """Pull recent headlines for a query via Google News RSS (no API key needed)."""
    try:
        import feedparser
    except ImportError:
        print("feedparser not installed. Run: pip install feedparser --break-system-packages")
        sys.exit(1)

    url = f"https://news.google.com/rss/search?q={requests.utils.quote(query)}&hl=en-US&gl=US&ceid=US:en"
    feed = feedparser.parse(url)
    headlines = []
    for entry in feed.entries[:max_items]:
        headlines.append({"title": entry.title, "link": entry.link})
    return headlines


# ---------------------------------------------------------------------------
# LLM REASONING — the "why did this move" step
# ---------------------------------------------------------------------------

def get_move_explanation(ticker, change_pct, headlines):
    """
    Ask Claude for a one-line, grounded explanation of why an asset moved,
    based only on the headlines we actually pulled. Returns None if no
    API key is set or the call fails — the digest still works without it,
    just without the "why" line.
    """
    if not ANTHROPIC_API_KEY:
        return None
    if not headlines:
        return None

    try:
        import anthropic
    except ImportError:
        print("anthropic not installed. Run: pip install anthropic --break-system-packages")
        return None

    headline_text = "\n".join(f"- {h['title']}" for h in headlines)
    direction = "up" if change_pct >= 0 else "down"

    prompt = f"""{ticker} moved {direction} {abs(change_pct):.1f}% today.

Recent headlines about it:
{headline_text}

In ONE short sentence (under 20 words), state the most likely reason for
this move based only on these headlines. If the headlines don't clearly
explain a {abs(change_pct):.1f}% move, say that plainly instead of guessing.
Do not use hedging phrases like "it appears" — be direct and concise."""

    try:
        client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
        response = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=100,
            messages=[{"role": "user", "content": prompt}],
        )
        return response.content[0].text.strip()
    except Exception as e:
        print(f"LLM explanation failed for {ticker}: {e}")
        return None


# ---------------------------------------------------------------------------
# DIGEST COMPOSITION
# ---------------------------------------------------------------------------

ASSET_NEWS_QUERY = {
    "BTC": "Bitcoin",
    "ETH": "Ethereum",
    "AAVE": "Aave crypto",
    "SPCX": "SpaceX stock",
    "CRCL": "Circle CRCL stock",
}


def format_change(change_pct):
    if change_pct is None:
        return "n/a"
    arrow = "\u25b2" if change_pct >= 0 else "\u25bc"
    return f"{arrow} {change_pct:+.2f}%"


def build_digest_html(crypto_data, stock_data):
    today = datetime.now().strftime("%A, %B %d, %Y")
    sections = []

    def asset_block(ticker, data):
        if "error" in data:
            price_line = f"<p style='color:#888'>Data unavailable: {data['error']}</p>"
            return f"""
            <div style='margin-bottom:20px;padding:14px;border:1px solid #eee;border-radius:8px'>
              <h3 style='margin:0 0 4px 0'>{ticker}</h3>
              {price_line}
            </div>
            """

        change_pct = data.get("change_pct")
        is_mover = change_pct is not None and abs(change_pct) >= MOVE_THRESHOLD_PCT

        mover_badge = (
            "&nbsp;<span style='background:#fff3cd;color:#7a5b00;padding:2px 6px;"
            "border-radius:4px;font-size:11px'>MOVER</span>"
            if is_mover else ""
        )
        price_line = (
            f"<p style='font-size:18px;margin:4px 0'>"
            f"${data['price']:,} &nbsp; "
            f"<span style='color:{'#1a7f37' if (change_pct or 0) >= 0 else '#cf222e'}'>"
            f"{format_change(change_pct)}</span>"
            f"{mover_badge}"
            f"</p>"
        )

        def history_item(label, ago_price, change_pct_val):
            if ago_price is None or change_pct_val is None:
                return f"{label}: n/a"
            color = "#1a7f37" if change_pct_val >= 0 else "#cf222e"
            return (
                f"{label}: ${ago_price:,} "
                f"(<span style='color:{color}'>{format_change(change_pct_val)}</span>)"
            )

        history_line = (
            f"<p style='font-size:12px;color:#666;margin:2px 0 8px 0'>"
            f"{history_item('7d ago', data.get('week_ago_price'), data.get('week_change_pct'))}"
            f"&nbsp;&nbsp;|&nbsp;&nbsp;"
            f"{history_item('30d ago', data.get('month_ago_price'), data.get('month_change_pct'))}"
            f"</p>"
        )

        headlines = get_headlines(ASSET_NEWS_QUERY.get(ticker, ticker))

        why_html = ""
        if is_mover:
            explanation = get_move_explanation(ticker, change_pct, headlines)
            if explanation:
                why_html = (
                    f"<p style='font-size:13px;font-style:italic;color:#333;"
                    f"margin:6px 0;padding:8px;background:#fafafa;border-left:3px solid #999'>"
                    f"{explanation}</p>"
                )

        news_html = ""
        if headlines:
            items = "".join(
                f"<li><a href='{h['link']}' style='color:#555'>{h['title']}</a></li>"
                for h in headlines
            )
            news_html = f"<ul style='margin:6px 0;padding-left:18px;font-size:13px;color:#555'>{items}</ul>"
        else:
            news_html = "<p style='font-size:13px;color:#999'>No recent headlines found.</p>"

        return f"""
        <div style='margin-bottom:20px;padding:14px;border:1px solid {'#f0c96b' if is_mover else '#eee'};border-radius:8px'>
          <h3 style='margin:0 0 4px 0'>{ticker}</h3>
          {price_line}
          {history_line}
          {why_html}
          {news_html}
        </div>
        """

    for ticker, data in crypto_data.items():
        sections.append(asset_block(ticker, data))
    for ticker, data in stock_data.items():
        sections.append(asset_block(ticker, data))

    html = f"""
    <html>
      <body style='font-family:-apple-system,Helvetica,Arial,sans-serif;max-width:600px;margin:0 auto;padding:20px'>
        <h2 style='margin-bottom:0'>Daily Market Digest</h2>
        <p style='color:#888;margin-top:4px'>{today}</p>
        {''.join(sections)}
        <p style='font-size:11px;color:#aaa;margin-top:24px'>
          Automated digest. Not financial advice — data may be delayed or incomplete.
        </p>
      </body>
    </html>
    """
    return html


# ---------------------------------------------------------------------------
# EMAIL SENDING
# ---------------------------------------------------------------------------

def send_email(html_body):
    try:
        import resend
    except ImportError:
        print("resend not installed. Run: pip install resend --break-system-packages")
        sys.exit(1)

    if not RESEND_API_KEY:
        print("ERROR: RESEND_API_KEY not set. Set it as an environment variable.")
        sys.exit(1)
    if not TO_EMAIL:
        print("ERROR: DIGEST_TO_EMAIL not set. Set it as an environment variable.")
        sys.exit(1)

    resend.api_key = RESEND_API_KEY
    params = {
        "from": FROM_EMAIL,
        "to": [TO_EMAIL],
        "subject": f"Market Digest — {datetime.now().strftime('%b %d, %Y')}",
        "html": html_body,
    }
    result = resend.Emails.send(params)
    print(f"Email sent: {result}")


# ---------------------------------------------------------------------------
# MAIN
# ---------------------------------------------------------------------------

def has_mover(data_dict):
    return any(
        (d.get("change_pct") is not None and abs(d["change_pct"]) >= MOVE_THRESHOLD_PCT)
        for d in data_dict.values()
        if "error" not in d
    )


def main():
    print("Fetching crypto prices...")
    crypto_data = get_crypto_prices()

    print("Fetching stock prices...")
    stock_data = get_stock_prices()

    if MOVE_THRESHOLD_PCT > 0 and not (has_mover(crypto_data) or has_mover(stock_data)):
        print(
            f"No asset moved more than {MOVE_THRESHOLD_PCT}% — skipping email. "
            f"(Set MOVE_THRESHOLD_PCT = 0 to always send.)"
        )
        return

    print("Building digest and pulling headlines...")
    html = build_digest_html(crypto_data, stock_data)

    print("Sending email...")
    send_email(html)

    print("Done.")


if __name__ == "__main__":
    main()
