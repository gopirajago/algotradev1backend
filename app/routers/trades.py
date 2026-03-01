from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy.orm import Session
from typing import List, Optional
from datetime import date, timedelta
from ..database import get_db
from ..models import User, Trade, TradeStatus, MarketSegment
from ..schemas import TradeOut
from ..auth import get_current_user
from ..services.trading_engine import update_open_trades, update_daily_pnl

router = APIRouter(prefix="/api/trades", tags=["trades"])


@router.get("/", response_model=List[TradeOut])
def list_trades(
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
    query = db.query(Trade).filter(Trade.user_id == current_user.id)

    if segment:
        query = query.filter(Trade.segment == MarketSegment(segment.upper()))
    if status:
        query = query.filter(Trade.status == TradeStatus(status.upper()))
    if symbol:
        query = query.filter(Trade.symbol.ilike(f"%{symbol}%"))
    if from_date:
        query = query.filter(Trade.trade_date >= from_date)
    if to_date:
        query = query.filter(Trade.trade_date <= to_date)

    return query.order_by(Trade.entry_time.desc()).offset(offset).limit(limit).all()


@router.get("/open", response_model=List[TradeOut])
def get_open_trades(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    return db.query(Trade).filter(
        Trade.user_id == current_user.id,
        Trade.status == TradeStatus.OPEN
    ).order_by(Trade.entry_time.desc()).all()


@router.get("/today", response_model=List[TradeOut])
def get_today_trades(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    today = date.today()
    return db.query(Trade).filter(
        Trade.user_id == current_user.id,
        Trade.trade_date == today
    ).order_by(Trade.entry_time.desc()).all()


@router.get("/{trade_id}", response_model=TradeOut)
def get_trade(trade_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    trade = db.query(Trade).filter(
        Trade.id == trade_id,
        Trade.user_id == current_user.id
    ).first()
    if not trade:
        raise HTTPException(status_code=404, detail="Trade not found")
    return trade


@router.post("/{trade_id}/close")
def close_trade(
    trade_id: int,
    exit_price: float = Query(...),
    notes: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    from datetime import datetime
    import pytz
    IST = pytz.timezone("Asia/Kolkata")
    from ..models import OrderSide
    from ..services.trading_engine import calculate_charges

    trade = db.query(Trade).filter(
        Trade.id == trade_id,
        Trade.user_id == current_user.id
    ).first()
    if not trade:
        raise HTTPException(status_code=404, detail="Trade not found")
    if trade.status != TradeStatus.OPEN:
        raise HTTPException(status_code=400, detail="Trade is not open")

    trade.exit_price = exit_price
    trade.exit_time = datetime.now(IST)
    trade.status = TradeStatus.CLOSED
    if notes:
        trade.notes = notes

    if trade.entry_price:
        if trade.side == OrderSide.BUY:
            trade.pnl = (exit_price - trade.entry_price) * trade.quantity
        else:
            trade.pnl = (trade.entry_price - exit_price) * trade.quantity
        trade.pnl_pct = (trade.pnl / (trade.entry_price * trade.quantity)) * 100

    exit_charges = calculate_charges(
        trade.segment.value, trade.quantity, exit_price,
        "SELL" if trade.side == OrderSide.BUY else "BUY"
    )
    trade.charges = (trade.charges or 0) + exit_charges
    trade.net_pnl = trade.pnl - trade.charges

    db.commit()
    update_daily_pnl(db, current_user.id, trade.trade_date)
    db.refresh(trade)
    return {"success": True, "trade": TradeOut.model_validate(trade)}


@router.post("/refresh-prices")
async def refresh_trade_prices(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    await update_open_trades(db, current_user.id)
    return {"success": True, "message": "Trade prices refreshed"}


@router.get("/stats/summary")
def trades_summary(
    days: int = Query(30),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    from_date = date.today() - timedelta(days=days)
    trades = db.query(Trade).filter(
        Trade.user_id == current_user.id,
        Trade.trade_date >= from_date,
        Trade.status == TradeStatus.CLOSED
    ).all()

    total = len(trades)
    winning = [t for t in trades if (t.net_pnl or 0) > 0]
    losing = [t for t in trades if (t.net_pnl or 0) <= 0]
    total_pnl = sum(t.net_pnl or 0 for t in trades)
    by_segment = {}

    for t in trades:
        seg = t.segment.value if t.segment else "UNKNOWN"
        if seg not in by_segment:
            by_segment[seg] = {"total": 0, "pnl": 0.0, "winning": 0}
        by_segment[seg]["total"] += 1
        by_segment[seg]["pnl"] += t.net_pnl or 0
        if (t.net_pnl or 0) > 0:
            by_segment[seg]["winning"] += 1

    return {
        "total_trades": total,
        "winning_trades": len(winning),
        "losing_trades": len(losing),
        "win_rate": round(len(winning) / total * 100, 2) if total else 0,
        "total_pnl": round(total_pnl, 2),
        "avg_pnl": round(total_pnl / total, 2) if total else 0,
        "by_segment": by_segment,
        "period_days": days
    }
