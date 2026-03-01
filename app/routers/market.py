from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from typing import List, Optional
from ..database import get_db
from ..models import User, MarketSegment
from ..schemas import MarketDataOut, StrategyRequest, StrategyResponse
from ..auth import get_current_user
from ..services.groww_service import (
    get_market_data, get_portfolio, get_historical_data,
    NSE_CASH_SYMBOLS, FNO_SYMBOLS, MCX_SYMBOLS, get_user_api_keys
)
from ..services.chatgpt_service import generate_strategy
from ..services.technical_analysis import calculate_indicators

router = APIRouter(prefix="/api/market", tags=["market"])


@router.get("/symbols/{segment}")
def get_symbols(segment: str):
    segment_upper = segment.upper()
    if segment_upper == "CASH":
        return {"segment": "CASH", "symbols": NSE_CASH_SYMBOLS}
    elif segment_upper == "FNO":
        return {"segment": "FNO", "symbols": FNO_SYMBOLS}
    elif segment_upper == "MCX":
        return {"segment": "MCX", "symbols": MCX_SYMBOLS}
    return {"segment": segment_upper, "symbols": []}


@router.get("/quotes/{segment}")
async def get_quotes(
    segment: str,
    symbols: Optional[str] = Query(None, description="Comma-separated symbols"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    seg = MarketSegment(segment.upper())
    if symbols:
        sym_list = [s.strip().upper() for s in symbols.split(",")]
    else:
        if seg == MarketSegment.CASH:
            sym_list = NSE_CASH_SYMBOLS[:15]
        elif seg == MarketSegment.FNO:
            sym_list = FNO_SYMBOLS[:10]
        else:
            sym_list = MCX_SYMBOLS[:10]

    quotes = await get_market_data(db, current_user.id, sym_list, seg)
    return {"segment": segment.upper(), "quotes": quotes, "count": len(quotes)}


@router.get("/portfolio")
async def get_user_portfolio(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    portfolio = await get_portfolio(current_user.id, db)
    return portfolio


@router.get("/historical/{symbol}")
async def get_historical(
    symbol: str,
    segment: str = Query("CASH"),
    interval: str = Query("15min"),
    days: int = Query(30),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    from datetime import datetime, timedelta
    from_date = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    to_date = datetime.now().strftime("%Y-%m-%d")
    keys = get_user_api_keys(db, current_user.id)
    candles = await get_historical_data(
        symbol.upper(), segment.upper(), interval, from_date, to_date,
        keys.groww_api_key if keys else "",
        keys.groww_access_token if keys else ""
    )
    return {"symbol": symbol.upper(), "segment": segment.upper(), "interval": interval, "candles": candles}


@router.get("/indicators/{symbol}")
async def get_technical_indicators(
    symbol: str,
    segment: str = Query("CASH"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    from datetime import datetime, timedelta
    keys = get_user_api_keys(db, current_user.id)
    from_date = (datetime.now() - timedelta(days=60)).strftime("%Y-%m-%d")
    to_date = datetime.now().strftime("%Y-%m-%d")
    candles = await get_historical_data(
        symbol.upper(), segment.upper(), "15min", from_date, to_date,
        keys.groww_api_key if keys else "",
        keys.groww_access_token if keys else ""
    )
    indicators = calculate_indicators(candles)
    return {"symbol": symbol.upper(), "segment": segment.upper(), "indicators": indicators}


@router.post("/generate-strategy", response_model=StrategyResponse)
async def generate_trading_strategy(
    request: StrategyRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    from ..services.groww_service import get_user_api_keys
    keys = get_user_api_keys(db, current_user.id)
    if not keys or not keys.openai_api_key:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="OpenAI API key not configured")

    strategy = await generate_strategy(
        keys.openai_api_key,
        request.segment.value,
        request.symbols,
        request.market_condition or "neutral",
        request.risk_appetite or "moderate",
        request.capital or 100000.0
    )
    return strategy


@router.get("/indices")
async def get_indices(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    indices = ["NIFTY", "BANKNIFTY", "FINNIFTY"]
    quotes = await get_market_data(db, current_user.id, indices, MarketSegment.FNO)
    return {"indices": quotes}


@router.post("/backtest")
async def run_backtest(
    request: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    from ..services.groww_service import get_user_api_keys
    from ..services.technical_analysis import calculate_indicators, evaluate_strategy_signal
    from ..services.chatgpt_service import analyze_signal
    from datetime import datetime, timedelta
    import random

    symbol = request.get("symbol", "").upper()
    segment = request.get("segment", "CASH").upper()
    timeframe = request.get("timeframe", "15m")
    strategy_type = request.get("strategy_type", "EMA Crossover")
    initial_capital = float(request.get("initial_capital", 100000))
    risk_pct = float(request.get("risk_pct", 2))
    stop_loss_pct = float(request.get("stop_loss_pct", 1.5))
    target_pct = float(request.get("target_pct", 3))
    days = int(request.get("days", 90))

    keys = get_user_api_keys(db, current_user.id)

    # Map timeframe to interval
    interval_map = {"1m": "1min", "5m": "5min", "15m": "15min", "30m": "30min", "1h": "60min", "1d": "1day"}
    interval = interval_map.get(timeframe, "15min")

    from_date = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    to_date = datetime.now().strftime("%Y-%m-%d")

    candles = await get_historical_data(
        symbol, segment, interval, from_date, to_date,
        keys.groww_api_key if keys else "",
        keys.groww_access_token if keys else ""
    )

    if not candles or len(candles) < 20:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="Insufficient historical data. Check Groww API key or try a more liquid symbol.")

    # Run backtest simulation
    capital = initial_capital
    trades = []
    equity_curve = []
    peak_equity = initial_capital
    max_drawdown = 0.0

    in_trade = False
    entry_price = 0.0
    entry_date = ""
    entry_bar = 0
    trade_side = "BUY"
    trade_qty = 0
    sl_price = 0.0
    target_price_val = 0.0

    for i in range(20, len(candles)):
        bar = candles[i]
        close = float(bar.get("close", bar.get("ltp", 0)))
        date_str = bar.get("date", bar.get("timestamp", str(i)))
        if isinstance(date_str, (int, float)):
            date_str = str(datetime.fromtimestamp(date_str / 1000).strftime("%Y-%m-%d %H:%M") if date_str > 1e9 else datetime.now().strftime("%Y-%m-%d"))

        if close <= 0:
            continue

        # Calculate indicators on recent window
        window = candles[max(0, i - 50):i + 1]
        indicators = calculate_indicators(window)
        signal_info = evaluate_strategy_signal(indicators, {"strategy_type": strategy_type})

        if in_trade:
            exit_reason = None
            exit_price = close

            # Check SL / Target
            if trade_side == "BUY":
                if close <= sl_price:
                    exit_reason = "Stop Loss"
                elif close >= target_price_val:
                    exit_reason = "Target Hit"
            else:
                if close >= sl_price:
                    exit_reason = "Stop Loss"
                elif close <= target_price_val:
                    exit_reason = "Target Hit"

            # Exit on opposing signal
            if not exit_reason:
                sig = signal_info.get("action", "HOLD")
                if trade_side == "BUY" and sig == "SELL":
                    exit_reason = "Signal Exit"
                elif trade_side == "SELL" and sig == "BUY":
                    exit_reason = "Signal Exit"

            if exit_reason:
                pnl_raw = (exit_price - entry_price) * trade_qty if trade_side == "BUY" else (entry_price - exit_price) * trade_qty
                charges = abs(pnl_raw) * 0.002  # ~0.2% brokerage estimate
                net_pnl = pnl_raw - charges
                capital += net_pnl
                pnl_pct = ((exit_price - entry_price) / entry_price * 100) if trade_side == "BUY" else ((entry_price - exit_price) / entry_price * 100)

                trades.append({
                    "date": entry_date,
                    "side": trade_side,
                    "entry": round(entry_price, 2),
                    "exit": round(exit_price, 2),
                    "qty": trade_qty,
                    "pnl": round(net_pnl, 2),
                    "pnl_pct": round(pnl_pct, 2),
                    "exit_reason": exit_reason,
                    "bars_held": i - entry_bar
                })
                in_trade = False

                if capital > peak_equity:
                    peak_equity = capital
                dd = peak_equity - capital
                if dd > max_drawdown:
                    max_drawdown = dd

        elif not in_trade:
            sig = signal_info.get("action", "HOLD")
            if sig in ("BUY", "SELL"):
                # Position sizing
                risk_amount = capital * (risk_pct / 100)
                sl_dist = close * (stop_loss_pct / 100)
                qty = max(1, int(risk_amount / sl_dist))

                trade_side = sig
                entry_price = close
                entry_date = date_str
                entry_bar = i
                trade_qty = qty

                if sig == "BUY":
                    sl_price = close * (1 - stop_loss_pct / 100)
                    target_price_val = close * (1 + target_pct / 100)
                else:
                    sl_price = close * (1 + stop_loss_pct / 100)
                    target_price_val = close * (1 - target_pct / 100)

                in_trade = True

        equity_curve.append({"date": date_str, "equity": round(capital, 2), "drawdown": round((peak_equity - capital) / peak_equity * 100, 2) if peak_equity > 0 else 0})

    # Close any open trade at last price
    if in_trade and candles:
        last = candles[-1]
        exit_price = float(last.get("close", last.get("ltp", entry_price)))
        pnl_raw = (exit_price - entry_price) * trade_qty if trade_side == "BUY" else (entry_price - exit_price) * trade_qty
        charges = abs(pnl_raw) * 0.002
        net_pnl = pnl_raw - charges
        capital += net_pnl
        trades.append({
            "date": entry_date,
            "side": trade_side,
            "entry": round(entry_price, 2),
            "exit": round(exit_price, 2),
            "qty": trade_qty,
            "pnl": round(net_pnl, 2),
            "pnl_pct": round(((exit_price - entry_price) / entry_price * 100), 2),
            "exit_reason": "End of Data",
            "bars_held": len(candles) - 1 - entry_bar
        })

    # Compute stats
    total_trades = len(trades)
    winning = [t for t in trades if t["pnl"] > 0]
    losing = [t for t in trades if t["pnl"] <= 0]
    winning_trades = len(winning)
    losing_trades = len(losing)
    win_rate = (winning_trades / total_trades * 100) if total_trades > 0 else 0
    avg_win = sum(t["pnl"] for t in winning) / winning_trades if winning_trades > 0 else 0
    avg_loss = sum(t["pnl"] for t in losing) / losing_trades if losing_trades > 0 else 0
    total_pnl = capital - initial_capital
    gross_win = sum(t["pnl"] for t in winning) if winning else 0
    gross_loss = abs(sum(t["pnl"] for t in losing)) if losing else 1
    profit_factor = round(gross_win / gross_loss, 2) if gross_loss > 0 else 0
    max_dd_pct = (max_drawdown / peak_equity * 100) if peak_equity > 0 else 0

    # Monthly P&L grouping
    monthly: dict = {}
    for t in trades:
        m = str(t["date"])[:7]
        monthly[m] = monthly.get(m, 0) + t["pnl"]
    monthly_pnl = [{"month": k, "pnl": round(v, 2)} for k, v in sorted(monthly.items())]

    # Trim equity curve to max 200 points
    step = max(1, len(equity_curve) // 200)
    equity_curve_trimmed = equity_curve[::step]

    # AI analysis
    ai_analysis = ""
    if keys and keys.openai_api_key and total_trades > 0:
        try:
            summary_text = (
                f"Backtest of {strategy_type} on {symbol} ({segment}) for {days} days. "
                f"Total trades: {total_trades}, Win rate: {win_rate:.1f}%, "
                f"Net P&L: ₹{total_pnl:.0f} ({(total_pnl/initial_capital*100):.1f}%), "
                f"Profit Factor: {profit_factor}, Max Drawdown: {max_dd_pct:.1f}%. "
                f"Avg win: ₹{avg_win:.0f}, Avg loss: ₹{avg_loss:.0f}."
            )
            analysis = await analyze_signal(keys.openai_api_key, {
                "summary": summary_text,
                "strategy": strategy_type,
                "symbol": symbol,
                "win_rate": win_rate,
                "profit_factor": profit_factor,
                "max_drawdown_pct": max_dd_pct,
            })
            ai_analysis = analysis.get("analysis") or analysis.get("recommendation") or str(analysis)
        except Exception:
            ai_analysis = ""

    return {
        "symbol": symbol,
        "segment": segment,
        "strategy": strategy_type,
        "timeframe": timeframe,
        "from_date": from_date,
        "to_date": to_date,
        "initial_capital": initial_capital,
        "final_capital": round(capital, 2),
        "total_pnl": round(total_pnl, 2),
        "total_pnl_pct": round(total_pnl / initial_capital * 100, 2),
        "total_trades": total_trades,
        "winning_trades": winning_trades,
        "losing_trades": losing_trades,
        "win_rate": round(win_rate, 1),
        "avg_win": round(avg_win, 2),
        "avg_loss": round(avg_loss, 2),
        "max_drawdown": round(max_drawdown, 2),
        "max_drawdown_pct": round(max_dd_pct, 2),
        "profit_factor": profit_factor,
        "sharpe_ratio": round((total_pnl / initial_capital) / max(0.01, max_dd_pct / 100), 2),
        "trades": trades[-100:],  # last 100 trades
        "equity_curve": equity_curve_trimmed,
        "monthly_pnl": monthly_pnl,
        "ai_analysis": ai_analysis,
    }
