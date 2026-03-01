from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from typing import List, Optional
from datetime import date, datetime, timedelta
from ..database import get_db
from ..models import User, Signal, SignalStatus, MarketSegment
from ..schemas import SignalOut
from ..auth import get_current_user

router = APIRouter(prefix="/api/signals", tags=["signals"])


@router.get("/", response_model=List[SignalOut])
def list_signals(
    segment: Optional[str] = None,
    status: Optional[str] = None,
    symbol: Optional[str] = None,
    from_date: Optional[date] = None,
    to_date: Optional[date] = None,
    limit: int = Query(50, le=200),
    offset: int = 0,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    query = db.query(Signal).filter(Signal.user_id == current_user.id)

    if segment:
        query = query.filter(Signal.segment == MarketSegment(segment.upper()))
    if status:
        query = query.filter(Signal.status == SignalStatus(status.upper()))
    if symbol:
        query = query.filter(Signal.symbol.ilike(f"%{symbol}%"))
    if from_date:
        query = query.filter(Signal.signal_date >= from_date)
    if to_date:
        query = query.filter(Signal.signal_date <= to_date)

    return query.order_by(Signal.generated_at.desc()).offset(offset).limit(limit).all()


@router.get("/today", response_model=List[SignalOut])
def get_today_signals(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    today = date.today()
    return db.query(Signal).filter(
        Signal.user_id == current_user.id,
        Signal.signal_date == today
    ).order_by(Signal.generated_at.desc()).all()


@router.get("/active", response_model=List[SignalOut])
def get_active_signals(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    return db.query(Signal).filter(
        Signal.user_id == current_user.id,
        Signal.status == SignalStatus.ACTIVE
    ).order_by(Signal.generated_at.desc()).all()


@router.get("/{signal_id}", response_model=SignalOut)
def get_signal(
    signal_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    from fastapi import HTTPException
    signal = db.query(Signal).filter(
        Signal.id == signal_id,
        Signal.user_id == current_user.id
    ).first()
    if not signal:
        raise HTTPException(status_code=404, detail="Signal not found")
    return signal


@router.get("/stats/summary")
def signals_summary(
    days: int = Query(30),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    from_date = date.today() - timedelta(days=days)
    signals = db.query(Signal).filter(
        Signal.user_id == current_user.id,
        Signal.signal_date >= from_date
    ).all()

    total = len(signals)
    by_segment = {}
    by_side = {"BUY": 0, "SELL": 0}
    by_status = {}

    for s in signals:
        seg = s.segment.value if s.segment else "UNKNOWN"
        by_segment[seg] = by_segment.get(seg, 0) + 1
        side = s.side.value if s.side else "UNKNOWN"
        by_side[side] = by_side.get(side, 0) + 1
        st = s.status.value if s.status else "UNKNOWN"
        by_status[st] = by_status.get(st, 0) + 1

    avg_confidence = sum(s.confidence_score or 0 for s in signals) / total if total else 0

    return {
        "total_signals": total,
        "by_segment": by_segment,
        "by_side": by_side,
        "by_status": by_status,
        "avg_confidence": round(avg_confidence, 2),
        "period_days": days
    }
