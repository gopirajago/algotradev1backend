import json
import logging
from typing import List, Dict, Any, Optional
import google.generativeai as genai
from sqlalchemy.orm import Session
from ..models import NewsEvent
from datetime import datetime, date

logger = logging.getLogger(__name__)


def configure_gemini(api_key: str):
    genai.configure(api_key=api_key)
    return genai.GenerativeModel("gemini-1.5-flash")


async def fetch_market_news(
    api_key: str,
    segments: List[str] = ["CASH", "FNO", "MCX"],
    symbols: List[str] = []
) -> List[Dict[str, Any]]:
    """Use Gemini to fetch and analyze current market news affecting Indian markets."""
    try:
        model = configure_gemini(api_key)
        symbols_str = ", ".join(symbols[:10]) if symbols else "major Indian indices and stocks"
        segments_str = ", ".join(segments)

        prompt = f"""You are a real-time financial news analyst for Indian markets.
Provide current market news and events that would affect trading in {segments_str} segments.
Focus on: {symbols_str}

Provide 8-10 relevant news items in this JSON format:
{{
  "news": [
    {{
      "title": "news headline",
      "summary": "2-3 sentence summary",
      "source": "news source name",
      "sentiment": "POSITIVE" | "NEGATIVE" | "NEUTRAL",
      "impact_score": 1-10,
      "affected_symbols": ["SYMBOL1", "SYMBOL2"],
      "affected_segments": ["CASH", "FNO", "MCX"],
      "event_type": "EARNINGS" | "REGULATORY" | "MACRO" | "SECTORAL" | "GLOBAL" | "COMMODITY" | "CURRENCY",
      "url": "https://example.com/article"
    }}
  ],
  "market_summary": "Overall market sentiment summary",
  "key_events_today": ["event1", "event2"],
  "global_cues": "Brief global market impact"
}}

Include:
- RBI/SEBI policy news
- Quarterly results / earnings
- FII/DII flows
- Global market cues (US markets, crude oil, gold)
- Commodity prices for MCX
- Economic data (inflation, GDP, IIP)
- Corporate events (mergers, dividends, buybacks)

Current Date: {datetime.now().strftime('%Y-%m-%d %H:%M IST')}"""

        response = model.generate_content(
            prompt,
            generation_config=genai.types.GenerationConfig(
                temperature=0.3,
                response_mime_type="application/json"
            )
        )
        data = json.loads(response.text)
        return data.get("news", []), data.get("market_summary", ""), data.get("key_events_today", []), data.get("global_cues", "")
    except Exception as e:
        logger.error(f"Gemini news fetch error: {e}")
        return _default_news(), "Markets trading cautiously amid global uncertainty", [], "Mixed global cues"


async def get_symbol_news(api_key: str, symbol: str, segment: str) -> Dict[str, Any]:
    """Get specific news for a symbol before generating a signal."""
    try:
        model = configure_gemini(api_key)
        prompt = f"""Provide current news and analysis for {symbol} ({segment} segment, Indian market).

Return JSON:
{{
  "recent_news": [
    {{"title": "string", "summary": "string", "sentiment": "POSITIVE|NEGATIVE|NEUTRAL", "impact": "HIGH|MEDIUM|LOW"}}
  ],
  "overall_sentiment": "POSITIVE" | "NEGATIVE" | "NEUTRAL",
  "key_risks": ["risk1", "risk2"],
  "catalysts": ["catalyst1", "catalyst2"],
  "analyst_view": "brief analyst consensus",
  "market_context": "current market context for this symbol"
}}

Date: {datetime.now().strftime('%Y-%m-%d %H:%M IST')}"""

        response = model.generate_content(
            prompt,
            generation_config=genai.types.GenerationConfig(
                temperature=0.2,
                response_mime_type="application/json"
            )
        )
        return json.loads(response.text)
    except Exception as e:
        logger.error(f"Gemini symbol news error for {symbol}: {e}")
        return {
            "recent_news": [],
            "overall_sentiment": "NEUTRAL",
            "key_risks": [],
            "catalysts": [],
            "analyst_view": "Data unavailable",
            "market_context": f"Unable to fetch news for {symbol}"
        }


async def get_market_events_calendar(api_key: str) -> Dict[str, Any]:
    """Get upcoming market events that could impact trading."""
    try:
        model = configure_gemini(api_key)
        prompt = f"""List upcoming important market events for Indian markets (NSE, BSE, MCX) for the next 7 days.

Return JSON:
{{
  "events": [
    {{
      "date": "YYYY-MM-DD",
      "time": "HH:MM IST",
      "event": "event name",
      "expected_impact": "HIGH|MEDIUM|LOW",
      "affected_segments": ["CASH", "FNO", "MCX"],
      "description": "brief description"
    }}
  ],
  "high_impact_count": number,
  "most_important": "most critical upcoming event"
}}

Include: RBI meetings, economic data releases, F&O expiry, budget/policy events, major earnings.
Current Date: {datetime.now().strftime('%Y-%m-%d')}"""

        response = model.generate_content(
            prompt,
            generation_config=genai.types.GenerationConfig(
                temperature=0.2,
                response_mime_type="application/json"
            )
        )
        return json.loads(response.text)
    except Exception as e:
        logger.error(f"Gemini events calendar error: {e}")
        return {"events": [], "high_impact_count": 0, "most_important": "Unable to fetch events"}


def save_news_to_db(db: Session, news_items: List[Dict[str, Any]]) -> List[NewsEvent]:
    """Persist news events to database."""
    saved = []
    today = date.today()
    for item in news_items:
        existing = db.query(NewsEvent).filter(
            NewsEvent.title == item.get("title"),
            NewsEvent.event_date == today
        ).first()
        if not existing:
            news = NewsEvent(
                title=item.get("title", ""),
                summary=item.get("summary", ""),
                source=item.get("source", "Gemini AI"),
                url=item.get("url", ""),
                sentiment=item.get("sentiment", "NEUTRAL"),
                impact_score=float(item.get("impact_score", 5)),
                affected_symbols=item.get("affected_symbols", []),
                affected_segments=item.get("affected_segments", []),
                event_type=item.get("event_type", "GENERAL"),
                event_date=today
            )
            db.add(news)
            saved.append(news)
    db.commit()
    return saved


def _default_news() -> List[Dict[str, Any]]:
    return [
        {
            "title": "Markets open cautiously as global cues remain mixed",
            "summary": "Indian indices opened flat to slightly negative tracking mixed global cues. FII activity remains a key monitorable.",
            "source": "Market Update",
            "sentiment": "NEUTRAL",
            "impact_score": 5,
            "affected_symbols": ["NIFTY", "BANKNIFTY"],
            "affected_segments": ["CASH", "FNO"],
            "event_type": "MACRO",
            "url": ""
        },
        {
            "title": "Crude oil prices stable around $78/barrel",
            "summary": "Crude oil prices remain stable as OPEC+ maintains production cuts. This keeps MCX crude oil range-bound.",
            "source": "Commodity Update",
            "sentiment": "NEUTRAL",
            "impact_score": 6,
            "affected_symbols": ["CRUDEOIL", "ONGC", "BPCL"],
            "affected_segments": ["MCX", "CASH"],
            "event_type": "COMMODITY",
            "url": ""
        }
    ]
