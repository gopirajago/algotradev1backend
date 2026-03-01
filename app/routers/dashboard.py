from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from datetime import date, timedelta
from ..database import get_db
from ..models import User, Trade, Signal, BotConfig, TradeStatus, SignalStatus, BotStatus, PnLRecord
from ..schemas import DashboardStats
from ..auth import get_current_user

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("/stats", response_model=DashboardStats)
def get_dashboard_stats(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    today = date.today()
    month_start = today.replace(day=1)

    open_trades = db.query(Trade).filter(
        Trade.user_id == current_user.id,
        Trade.status == TradeStatus.OPEN
    ).all()

    today_closed = db.query(Trade).filter(
        Trade.user_id == current_user.id,
        Trade.trade_date == today,
        Trade.status == TradeStatus.CLOSED
    ).all()

    today_signals = db.query(Signal).filter(
        Signal.user_id == current_user.id,
        Signal.signal_date == today
    ).count()

    active_bots = db.query(BotConfig).filter(
        BotConfig.user_id == current_user.id,
        BotConfig.status == BotStatus.RUNNING,
        BotConfig.is_active == True
    ).count()

    bots = db.query(BotConfig).filter(
        BotConfig.user_id == current_user.id,
        BotConfig.is_active == True
    ).all()
    total_capital = sum(b.max_capital for b in bots) if bots else 100000.0

    today_pnl = sum(t.net_pnl or 0 for t in today_closed)
    unrealized_pnl = sum(t.pnl or 0 for t in open_trades)
    deployed_capital = sum((t.entry_price or 0) * t.quantity for t in open_trades)

    month_record = db.query(PnLRecord).filter(
        PnLRecord.user_id == current_user.id,
        PnLRecord.year == today.year,
        PnLRecord.month == today.month,
        PnLRecord.segment == None
    ).first()

    month_closed = db.query(Trade).filter(
        Trade.user_id == current_user.id,
        Trade.trade_date >= month_start,
        Trade.status == TradeStatus.CLOSED
    ).all()
    month_pnl = sum(t.net_pnl or 0 for t in month_closed)

    winning_month = [t for t in month_closed if (t.net_pnl or 0) > 0]
    win_rate = round(len(winning_month) / len(month_closed) * 100, 2) if month_closed else 0

    today_pnl_pct = round((today_pnl / total_capital) * 100, 2) if total_capital else 0

    return DashboardStats(
        total_capital=total_capital,
        deployed_capital=round(deployed_capital, 2),
        available_capital=round(total_capital - deployed_capital, 2),
        today_pnl=round(today_pnl + unrealized_pnl, 2),
        today_pnl_pct=today_pnl_pct,
        month_pnl=round(month_pnl, 2),
        total_trades_today=len(today_closed),
        open_positions=len(open_trades),
        active_bots=active_bots,
        total_signals_today=today_signals,
        win_rate_month=win_rate
    )


@router.get("/activity")
def get_recent_activity(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    from ..models import BotLog
    recent_signals = db.query(Signal).filter(
        Signal.user_id == current_user.id
    ).order_by(Signal.generated_at.desc()).limit(10).all()

    recent_trades = db.query(Trade).filter(
        Trade.user_id == current_user.id
    ).order_by(Trade.entry_time.desc()).limit(10).all()

    recent_logs = db.query(BotLog).filter(
        BotLog.user_id == current_user.id
    ).order_by(BotLog.created_at.desc()).limit(20).all()

    return {
        "recent_signals": [
            {
                "id": s.id, "symbol": s.symbol, "side": s.side.value,
                "segment": s.segment.value, "confidence": s.confidence_score,
                "status": s.status.value, "generated_at": s.generated_at.isoformat()
            } for s in recent_signals
        ],
        "recent_trades": [
            {
                "id": t.id, "symbol": t.symbol, "side": t.side.value,
                "segment": t.segment.value, "pnl": t.net_pnl,
                "status": t.status.value, "entry_time": t.entry_time.isoformat() if t.entry_time else None
            } for t in recent_trades
        ],
        "recent_logs": [
            {
                "id": l.id, "level": l.level, "message": l.message,
                "created_at": l.created_at.isoformat()
            } for l in recent_logs
        ]
    }


@router.get("/performance")
def get_performance_chart(
    days: int = 30,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    from_date = date.today() - timedelta(days=days)
    records = db.query(PnLRecord).filter(
        PnLRecord.user_id == current_user.id,
        PnLRecord.record_date >= from_date,
        PnLRecord.segment == None
    ).order_by(PnLRecord.record_date).all()

    cumulative = 0.0
    chart_data = []
    for r in records:
        cumulative += r.net_pnl
        chart_data.append({
            "date": r.record_date.isoformat(),
            "daily_pnl": round(r.net_pnl, 2),
            "cumulative_pnl": round(cumulative, 2),
            "trades": r.total_trades,
            "win_rate": round(r.win_rate, 2)
        })
    return {"chart_data": chart_data, "period_days": days}
