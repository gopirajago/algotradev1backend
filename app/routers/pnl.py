from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from typing import List, Optional
from datetime import date, timedelta
from ..database import get_db
from ..models import User, PnLRecord, Trade, TradeStatus, MarketSegment
from ..schemas import PnLRecordOut
from ..auth import get_current_user
from ..services.trading_engine import update_daily_pnl

router = APIRouter(prefix="/api/pnl", tags=["pnl"])


@router.get("/daily", response_model=List[PnLRecordOut])
def get_daily_pnl(
    year: Optional[int] = None,
    month: Optional[int] = None,
    segment: Optional[str] = None,
    from_date: Optional[date] = None,
    to_date: Optional[date] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    query = db.query(PnLRecord).filter(
        PnLRecord.user_id == current_user.id,
        PnLRecord.segment == None
    )
    if year:
        query = query.filter(PnLRecord.year == year)
    if month:
        query = query.filter(PnLRecord.month == month)
    if segment:
        query = query.filter(PnLRecord.segment == MarketSegment(segment.upper()))
    if from_date:
        query = query.filter(PnLRecord.record_date >= from_date)
    if to_date:
        query = query.filter(PnLRecord.record_date <= to_date)
    return query.order_by(PnLRecord.record_date.desc()).all()


@router.get("/monthly")
def get_monthly_pnl(
    year: Optional[int] = None,
    segment: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    query = db.query(PnLRecord).filter(
        PnLRecord.user_id == current_user.id,
        PnLRecord.segment == None
    )
    if year:
        query = query.filter(PnLRecord.year == year)
    if segment:
        query = query.filter(PnLRecord.segment == MarketSegment(segment.upper()))

    records = query.all()

    monthly = {}
    for r in records:
        key = f"{r.year}-{r.month:02d}"
        if key not in monthly:
            monthly[key] = {
                "year": r.year, "month": r.month, "month_label": _month_label(r.year, r.month),
                "total_trades": 0, "winning_trades": 0, "losing_trades": 0,
                "gross_pnl": 0.0, "total_charges": 0.0, "net_pnl": 0.0,
                "win_rate": 0.0, "trading_days": 0
            }
        m = monthly[key]
        m["total_trades"] += r.total_trades
        m["winning_trades"] += r.winning_trades
        m["losing_trades"] += r.losing_trades
        m["gross_pnl"] += r.gross_pnl
        m["total_charges"] += r.total_charges
        m["net_pnl"] += r.net_pnl
        if r.total_trades > 0:
            m["trading_days"] += 1

    for key in monthly:
        m = monthly[key]
        m["win_rate"] = round(m["winning_trades"] / m["total_trades"] * 100, 2) if m["total_trades"] else 0
        m["gross_pnl"] = round(m["gross_pnl"], 2)
        m["total_charges"] = round(m["total_charges"], 2)
        m["net_pnl"] = round(m["net_pnl"], 2)

    return {"monthly_pnl": sorted(monthly.values(), key=lambda x: (x["year"], x["month"]), reverse=True)}


@router.get("/today")
def get_today_pnl(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    today = date.today()
    trades = db.query(Trade).filter(
        Trade.user_id == current_user.id,
        Trade.trade_date == today,
        Trade.status == TradeStatus.CLOSED
    ).all()

    open_trades = db.query(Trade).filter(
        Trade.user_id == current_user.id,
        Trade.status == TradeStatus.OPEN
    ).all()

    realized_pnl = sum(t.net_pnl or 0 for t in trades)
    unrealized_pnl = sum(t.pnl or 0 for t in open_trades)

    return {
        "date": today.isoformat(),
        "realized_pnl": round(realized_pnl, 2),
        "unrealized_pnl": round(unrealized_pnl, 2),
        "total_pnl": round(realized_pnl + unrealized_pnl, 2),
        "closed_trades": len(trades),
        "open_positions": len(open_trades),
        "winning_trades": len([t for t in trades if (t.net_pnl or 0) > 0]),
        "losing_trades": len([t for t in trades if (t.net_pnl or 0) <= 0]),
    }


@router.get("/segment-breakdown")
def get_segment_breakdown(
    from_date: Optional[date] = None,
    to_date: Optional[date] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    if not from_date:
        from_date = date.today() - timedelta(days=30)
    if not to_date:
        to_date = date.today()

    breakdown = {}
    for seg in MarketSegment:
        trades = db.query(Trade).filter(
            Trade.user_id == current_user.id,
            Trade.segment == seg,
            Trade.trade_date >= from_date,
            Trade.trade_date <= to_date,
            Trade.status == TradeStatus.CLOSED
        ).all()
        if trades:
            pnl = sum(t.net_pnl or 0 for t in trades)
            winning = [t for t in trades if (t.net_pnl or 0) > 0]
            breakdown[seg.value] = {
                "segment": seg.value,
                "total_trades": len(trades),
                "net_pnl": round(pnl, 2),
                "win_rate": round(len(winning) / len(trades) * 100, 2),
                "winning": len(winning),
                "losing": len(trades) - len(winning)
            }
    return {"breakdown": breakdown, "from_date": from_date.isoformat(), "to_date": to_date.isoformat()}


@router.post("/recalculate")
def recalculate_pnl(
    target_date: Optional[date] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    update_daily_pnl(db, current_user.id, target_date)
    return {"success": True, "message": "P&L recalculated"}


def _month_label(year: int, month: int) -> str:
    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
              "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    return f"{months[month-1]} {year}"
