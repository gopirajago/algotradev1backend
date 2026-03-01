from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy.orm import Session
from typing import List, Optional
from datetime import date, timedelta
from ..database import get_db
from ..models import User, NewsEvent
from ..schemas import NewsEventOut
from ..auth import get_current_user
from ..services.gemini_service import fetch_market_news, save_news_to_db, get_market_events_calendar

router = APIRouter(prefix="/api/news", tags=["news"])


@router.get("/", response_model=List[NewsEventOut])
def get_news(
    from_date: Optional[date] = None,
    to_date: Optional[date] = None,
    sentiment: Optional[str] = None,
    segment: Optional[str] = None,
    limit: int = Query(50, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    query = db.query(NewsEvent)
    if from_date:
        query = query.filter(NewsEvent.event_date >= from_date)
    if to_date:
        query = query.filter(NewsEvent.event_date <= to_date)
    if sentiment:
        query = query.filter(NewsEvent.sentiment == sentiment.upper())
    return query.order_by(NewsEvent.fetched_at.desc()).limit(limit).all()


@router.get("/today", response_model=List[NewsEventOut])
def get_today_news(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    today = date.today()
    return db.query(NewsEvent).filter(
        NewsEvent.event_date == today
    ).order_by(NewsEvent.fetched_at.desc()).all()


@router.post("/fetch")
async def fetch_latest_news(
    segments: str = Query("CASH,FNO,MCX"),
    symbols: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    from ..services.groww_service import get_user_api_keys
    keys = get_user_api_keys(db, current_user.id)
    if not keys or not keys.gemini_api_key:
        raise HTTPException(status_code=400, detail="Gemini API key not configured")

    seg_list = [s.strip().upper() for s in segments.split(",")]
    sym_list = [s.strip().upper() for s in symbols.split(",")] if symbols else []

    news_items, market_summary, key_events, global_cues = await fetch_market_news(
        keys.gemini_api_key, seg_list, sym_list
    )
    saved = save_news_to_db(db, news_items)

    return {
        "success": True,
        "fetched": len(news_items),
        "saved": len(saved),
        "market_summary": market_summary,
        "key_events": key_events,
        "global_cues": global_cues,
        "news": news_items
    }


@router.get("/events-calendar")
async def get_events_calendar(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    from ..services.groww_service import get_user_api_keys
    keys = get_user_api_keys(db, current_user.id)
    if not keys or not keys.gemini_api_key:
        raise HTTPException(status_code=400, detail="Gemini API key not configured")
    return await get_market_events_calendar(keys.gemini_api_key)


@router.get("/high-impact")
def get_high_impact_news(
    days: int = Query(7),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    from_date = date.today() - timedelta(days=days)
    news = db.query(NewsEvent).filter(
        NewsEvent.event_date >= from_date,
        NewsEvent.impact_score >= 7
    ).order_by(NewsEvent.impact_score.desc(), NewsEvent.fetched_at.desc()).all()
    return news
