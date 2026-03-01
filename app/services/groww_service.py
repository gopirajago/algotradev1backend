import httpx
import asyncio
from typing import Optional, List, Dict, Any
from sqlalchemy.orm import Session
from ..models import UserApiKey, MarketSnapshot, MarketSegment
from datetime import datetime
import logging

logger = logging.getLogger(__name__)

NSE_CASH_SYMBOLS = [
    "RELIANCE", "TCS", "HDFCBANK", "INFY", "ICICIBANK", "HINDUNILVR",
    "SBIN", "BAJFINANCE", "BHARTIARTL", "KOTAKBANK", "LT", "AXISBANK",
    "ASIANPAINT", "MARUTI", "WIPRO", "ULTRACEMCO", "ONGC", "NTPC",
    "POWERGRID", "SUNPHARMA", "TITAN", "NESTLEIND", "TECHM", "HCLTECH",
    "M&M", "TATAMOTORS", "TATASTEEL", "JSWSTEEL", "COALINDIA", "ADANIENT"
]

MCX_SYMBOLS = [
    "GOLD", "SILVER", "CRUDEOIL", "NATURALGAS", "COPPER", "ALUMINUM",
    "ZINC", "LEAD", "NICKEL", "MENTHAOIL", "COTTON", "CARDAMOM"
]

FNO_SYMBOLS = [
    "NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY",
    "RELIANCE", "TCS", "HDFCBANK", "INFY", "ICICIBANK",
    "SBIN", "BAJFINANCE", "AXISBANK", "LT", "WIPRO"
]

SEGMENT_EXCHANGES = {
    MarketSegment.CASH: "NSE",
    MarketSegment.FNO: "NFO",
    MarketSegment.MCX: "MCX",
}


def get_user_api_keys(db: Session, user_id: int) -> Optional[UserApiKey]:
    return db.query(UserApiKey).filter(UserApiKey.user_id == user_id).first()


async def fetch_market_quote(symbol: str, segment: str, api_key: str, access_token: str) -> Dict[str, Any]:
    """
    Fetch real-time quote from Groww API.
    Falls back to simulated data if API is unavailable.
    """
    try:
        headers = {
            "Authorization": f"Bearer {access_token}",
            "x-api-key": api_key,
            "Content-Type": "application/json"
        }
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(
                f"https://api.groww.in/v1/marketdata/quote",
                params={"symbol": symbol, "segment": segment},
                headers=headers
            )
            if resp.status_code == 200:
                return resp.json()
    except Exception as e:
        logger.warning(f"Groww API error for {symbol}: {e}")
    return _simulate_quote(symbol, segment)


def _simulate_quote(symbol: str, segment: str) -> Dict[str, Any]:
    """Simulate market data for development/testing when API is unavailable."""
    import random
    base_prices = {
        "RELIANCE": 2850.0, "TCS": 3920.0, "HDFCBANK": 1680.0,
        "INFY": 1580.0, "ICICIBANK": 1220.0, "SBIN": 780.0,
        "NIFTY": 22500.0, "BANKNIFTY": 47800.0,
        "GOLD": 72500.0, "SILVER": 88000.0, "CRUDEOIL": 6800.0,
        "NATURALGAS": 180.0, "COPPER": 825.0,
    }
    base = base_prices.get(symbol, 1000.0)
    change_pct = random.uniform(-3.0, 3.0)
    ltp = round(base * (1 + change_pct / 100), 2)
    return {
        "symbol": symbol,
        "ltp": ltp,
        "open": round(base * (1 + random.uniform(-1, 1) / 100), 2),
        "high": round(ltp * (1 + random.uniform(0, 1.5) / 100), 2),
        "low": round(ltp * (1 - random.uniform(0, 1.5) / 100), 2),
        "close": base,
        "volume": random.randint(100000, 5000000),
        "change": round(ltp - base, 2),
        "change_pct": round(change_pct, 2),
        "bid": round(ltp - 0.5, 2),
        "ask": round(ltp + 0.5, 2),
        "oi": random.randint(50000, 2000000) if segment in ["FNO", "MCX"] else 0,
        "segment": segment,
        "exchange": SEGMENT_EXCHANGES.get(segment, "NSE"),
    }


async def get_market_data(
    db: Session,
    user_id: int,
    symbols: List[str],
    segment: MarketSegment
) -> List[Dict[str, Any]]:
    keys = get_user_api_keys(db, user_id)
    api_key = keys.groww_api_key if keys else ""
    access_token = keys.groww_access_token if keys else ""

    tasks = [
        fetch_market_quote(sym, segment.value, api_key or "", access_token or "")
        for sym in symbols
    ]
    results = await asyncio.gather(*tasks)

    quotes = []
    for i, result in enumerate(results):
        quotes.append({
            "symbol": symbols[i],
            "exchange": SEGMENT_EXCHANGES.get(segment, "NSE"),
            "segment": segment.value,
            **result
        })
    return quotes


async def get_portfolio(user_id: int, db: Session) -> Dict[str, Any]:
    keys = get_user_api_keys(db, user_id)
    if not keys or not keys.groww_access_token:
        return _simulate_portfolio()

    try:
        headers = {
            "Authorization": f"Bearer {keys.groww_access_token}",
            "x-api-key": keys.groww_api_key or "",
        }
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get("https://api.groww.in/v1/portfolio", headers=headers)
            if resp.status_code == 200:
                return resp.json()
    except Exception as e:
        logger.warning(f"Portfolio fetch error: {e}")
    return _simulate_portfolio()


def _simulate_portfolio() -> Dict[str, Any]:
    return {
        "total_value": 500000.0,
        "invested_value": 450000.0,
        "current_value": 512000.0,
        "total_pnl": 62000.0,
        "total_pnl_pct": 13.78,
        "available_margin": 200000.0,
        "used_margin": 250000.0,
        "positions": []
    }


async def get_historical_data(
    symbol: str,
    segment: str,
    interval: str,
    from_date: str,
    to_date: str,
    api_key: str = "",
    access_token: str = ""
) -> List[Dict[str, Any]]:
    """Fetch OHLCV historical data for technical analysis."""
    try:
        headers = {
            "Authorization": f"Bearer {access_token}",
            "x-api-key": api_key,
        }
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get(
                "https://api.groww.in/v1/marketdata/candles",
                params={
                    "symbol": symbol,
                    "segment": segment,
                    "interval": interval,
                    "from": from_date,
                    "to": to_date
                },
                headers=headers
            )
            if resp.status_code == 200:
                return resp.json().get("candles", [])
    except Exception as e:
        logger.warning(f"Historical data error for {symbol}: {e}")
    return _simulate_historical_data(symbol, 100)


def _simulate_historical_data(symbol: str, count: int = 100) -> List[Dict[str, Any]]:
    import random
    from datetime import timedelta
    base_prices = {"NIFTY": 22500, "BANKNIFTY": 47800, "GOLD": 72500}
    base = base_prices.get(symbol, 1000.0)
    candles = []
    current_price = base
    now = datetime.now()
    for i in range(count, 0, -1):
        change = random.uniform(-0.02, 0.02)
        open_p = current_price
        close_p = round(open_p * (1 + change), 2)
        high_p = round(max(open_p, close_p) * (1 + random.uniform(0, 0.01)), 2)
        low_p = round(min(open_p, close_p) * (1 - random.uniform(0, 0.01)), 2)
        candles.append({
            "timestamp": (now - timedelta(days=i)).isoformat(),
            "open": open_p,
            "high": high_p,
            "low": low_p,
            "close": close_p,
            "volume": random.randint(100000, 5000000)
        })
        current_price = close_p
    return candles
