import asyncio
import logging
from datetime import datetime, date, timedelta
from typing import List, Dict, Any, Optional
from sqlalchemy.orm import Session
from ..models import (
    BotConfig, Signal, Trade, PnLRecord, BotLog, UserApiKey,
    MarketSegment, OrderSide, SignalStatus, TradeStatus, BotStatus
)
from .groww_service import get_historical_data, fetch_market_quote, get_user_api_keys
from .technical_analysis import calculate_indicators, evaluate_strategy_signal
from .chatgpt_service import analyze_signal, analyze_risk, monitor_trade
from .gemini_service import get_symbol_news, fetch_market_news, save_news_to_db
import pytz

logger = logging.getLogger(__name__)
IST = pytz.timezone("Asia/Kolkata")


def log_bot_event(db: Session, user_id: int, bot_config_id: int, level: str, message: str, details: dict = {}):
    log = BotLog(
        user_id=user_id,
        bot_config_id=bot_config_id,
        level=level,
        message=message,
        details=details
    )
    db.add(log)
    db.commit()


def is_market_open(segment: str) -> bool:
    """Check if the market is open for the given segment."""
    now = datetime.now(IST)
    weekday = now.weekday()
    if weekday >= 5:
        return False

    hour = now.hour
    minute = now.minute
    current_minutes = hour * 60 + minute

    if segment in ["CASH", "FNO"]:
        market_open = 9 * 60 + 15
        market_close = 15 * 60 + 30
    elif segment == "MCX":
        market_open = 9 * 60
        market_close = 23 * 60 + 30
    else:
        return False

    return market_open <= current_minutes <= market_close


def calculate_position_size(capital: float, risk_pct: float, entry: float, stop_loss: float) -> int:
    """Calculate position size based on risk management rules."""
    if entry <= 0 or stop_loss <= 0 or entry == stop_loss:
        return 1
    risk_amount = capital * (risk_pct / 100)
    risk_per_unit = abs(entry - stop_loss)
    qty = int(risk_amount / risk_per_unit)
    return max(1, qty)


def calculate_charges(segment: str, quantity: int, price: float, side: str) -> float:
    """Calculate approximate brokerage and statutory charges."""
    trade_value = quantity * price

    if segment == "CASH":
        brokerage = min(20.0, trade_value * 0.0003)
        stt = trade_value * 0.001 if side == "SELL" else 0
        exchange_charges = trade_value * 0.0000345
        sebi_charges = trade_value * 0.000001
        gst = (brokerage + exchange_charges) * 0.18
        stamp_duty = trade_value * 0.00015 if side == "BUY" else 0
        return round(brokerage + stt + exchange_charges + sebi_charges + gst + stamp_duty, 2)
    elif segment == "FNO":
        brokerage = 20.0
        stt = trade_value * 0.0001 if side == "SELL" else 0
        exchange_charges = trade_value * 0.0000500
        sebi_charges = trade_value * 0.000001
        gst = (brokerage + exchange_charges) * 0.18
        stamp_duty = trade_value * 0.00002 if side == "BUY" else 0
        return round(brokerage + stt + exchange_charges + sebi_charges + gst + stamp_duty, 2)
    elif segment == "MCX":
        brokerage = 20.0
        ctt = trade_value * 0.0001 if side == "SELL" else 0
        exchange_charges = trade_value * 0.0000260
        sebi_charges = trade_value * 0.000001
        gst = (brokerage + exchange_charges) * 0.18
        return round(brokerage + ctt + exchange_charges + sebi_charges + gst, 2)
    return 20.0


async def run_bot_cycle(db: Session, bot_config: BotConfig) -> Dict[str, Any]:
    """Run one cycle of the trading bot - analyze + generate signals."""
    results = {"signals_generated": 0, "errors": [], "processed_symbols": []}

    if not is_market_open(bot_config.segment.value):
        log_bot_event(db, bot_config.user_id, bot_config.id, "INFO",
                      f"Market closed for {bot_config.segment.value}, skipping cycle")
        return results

    keys = get_user_api_keys(db, bot_config.user_id)
    if not keys:
        log_bot_event(db, bot_config.user_id, bot_config.id, "ERROR", "No API keys configured")
        return results

    symbols = bot_config.symbols or []
    if not symbols:
        log_bot_event(db, bot_config.user_id, bot_config.id, "WARNING", "No symbols configured for bot")
        return results

    open_trades = db.query(Trade).filter(
        Trade.user_id == bot_config.user_id,
        Trade.status == TradeStatus.OPEN,
        Trade.bot_managed == True
    ).count()

    if open_trades >= bot_config.max_open_positions:
        log_bot_event(db, bot_config.user_id, bot_config.id, "INFO",
                      f"Max positions ({bot_config.max_open_positions}) reached, skipping new signals")
        return results

    today_pnl = _get_today_pnl(db, bot_config.user_id)
    max_loss = bot_config.max_capital * (bot_config.max_daily_loss / 100)
    if today_pnl <= -max_loss:
        log_bot_event(db, bot_config.user_id, bot_config.id, "WARNING",
                      f"Daily loss limit reached: ₹{today_pnl:.2f}", {"max_loss": max_loss})
        bot_config.status = BotStatus.PAUSED
        db.commit()
        return results

    news_context = ""
    if bot_config.use_news_filter and keys.gemini_api_key:
        try:
            news_items, market_summary, _, _ = await fetch_market_news(
                keys.gemini_api_key, [bot_config.segment.value], symbols[:5]
            )
            save_news_to_db(db, news_items)
            negative_news = [n for n in news_items if n.get("sentiment") == "NEGATIVE" and n.get("impact_score", 0) >= 8]
            if negative_news:
                news_context = f"HIGH IMPACT NEGATIVE NEWS: {negative_news[0].get('title')}. {market_summary}"
                log_bot_event(db, bot_config.user_id, bot_config.id, "WARNING",
                              "High impact negative news detected", {"news": negative_news[0]})
            else:
                news_context = market_summary
        except Exception as e:
            logger.warning(f"News fetch failed: {e}")

    for symbol in symbols:
        try:
            from_date = (datetime.now() - timedelta(days=60)).strftime("%Y-%m-%d")
            to_date = datetime.now().strftime("%Y-%m-%d")
            candles = await get_historical_data(
                symbol, bot_config.segment.value, "15min", from_date, to_date,
                keys.groww_api_key or "", keys.groww_access_token or ""
            )

            indicators = calculate_indicators(candles, bot_config.strategy_params or {})
            tech_signal = evaluate_strategy_signal(indicators, bot_config.strategy_params or {})

            if tech_signal["action"] == "HOLD" and abs(tech_signal.get("score", 0)) < 30:
                continue

            quote = await fetch_market_quote(
                symbol, bot_config.segment.value,
                keys.groww_api_key or "", keys.groww_access_token or ""
            )
            current_price = quote.get("ltp", 0)

            if keys.openai_api_key:
                symbol_news = ""
                if keys.gemini_api_key:
                    sym_news_data = await get_symbol_news(keys.gemini_api_key, symbol, bot_config.segment.value)
                    symbol_news = sym_news_data.get("market_context", "")

                gpt_signal = await analyze_signal(
                    keys.openai_api_key, symbol, bot_config.segment.value,
                    quote, indicators, symbol_news or news_context,
                    bot_config.strategy_params or {}
                )

                action = gpt_signal.get("action", "HOLD")
                confidence = gpt_signal.get("confidence", 0)
                reasoning = gpt_signal.get("reasoning", "")
                entry_price = gpt_signal.get("entry_price", current_price)
                target_price = gpt_signal.get("target_price", 0)
                stop_loss_price = gpt_signal.get("stop_loss", 0)
            else:
                action = tech_signal["action"]
                confidence = min(abs(tech_signal.get("score", 0)), 100)
                reasoning = "; ".join(tech_signal.get("reasons", []))
                entry_price = current_price
                stop_loss_pct = bot_config.stop_loss_pct / 100
                target_pct = bot_config.target_pct / 100
                if action == "BUY":
                    stop_loss_price = round(current_price * (1 - stop_loss_pct), 2)
                    target_price = round(current_price * (1 + target_pct), 2)
                else:
                    stop_loss_price = round(current_price * (1 + stop_loss_pct), 2)
                    target_price = round(current_price * (1 - target_pct), 2)

            if action == "HOLD":
                continue

            if confidence < 55:
                log_bot_event(db, bot_config.user_id, bot_config.id, "INFO",
                              f"Signal for {symbol} skipped - low confidence ({confidence}%)")
                continue

            qty = calculate_position_size(
                bot_config.max_capital,
                bot_config.risk_per_trade,
                entry_price,
                stop_loss_price
            )

            signal = Signal(
                user_id=bot_config.user_id,
                bot_config_id=bot_config.id,
                symbol=symbol,
                exchange="NSE" if bot_config.segment == MarketSegment.CASH else bot_config.segment.value,
                segment=bot_config.segment,
                side=OrderSide.BUY if action == "BUY" else OrderSide.SELL,
                signal_price=entry_price,
                target_price=target_price,
                stop_loss_price=stop_loss_price,
                quantity=qty,
                strategy_used=bot_config.strategy_name or "AI Strategy",
                reasoning=reasoning,
                confidence_score=confidence,
                news_context=news_context[:1000] if news_context else "",
                technical_indicators=indicators,
                status=SignalStatus.ACTIVE,
                expires_at=datetime.now(IST) + timedelta(hours=4),
                signal_date=date.today()
            )
            db.add(signal)
            db.flush()

            trade = Trade(
                user_id=bot_config.user_id,
                signal_id=signal.id,
                symbol=symbol,
                exchange=signal.exchange,
                segment=bot_config.segment,
                side=signal.side,
                quantity=qty,
                entry_price=entry_price,
                stop_loss=stop_loss_price,
                target=target_price,
                current_price=current_price,
                status=TradeStatus.OPEN,
                charges=calculate_charges(bot_config.segment.value, qty, entry_price, action),
                bot_managed=True,
                trade_date=date.today()
            )
            db.add(trade)
            db.commit()

            results["signals_generated"] += 1
            results["processed_symbols"].append(symbol)
            log_bot_event(db, bot_config.user_id, bot_config.id, "INFO",
                          f"Signal generated: {action} {symbol} @ ₹{entry_price} | SL: ₹{stop_loss_price} | Target: ₹{target_price}",
                          {"signal_id": signal.id, "confidence": confidence})

        except Exception as e:
            logger.error(f"Error processing {symbol}: {e}")
            results["errors"].append(f"{symbol}: {str(e)}")
            log_bot_event(db, bot_config.user_id, bot_config.id, "ERROR",
                          f"Error processing {symbol}: {str(e)}")

    return results


async def update_open_trades(db: Session, user_id: int):
    """Update open trades with current prices and check SL/Target."""
    keys = get_user_api_keys(db, user_id)
    if not keys:
        return

    open_trades = db.query(Trade).filter(
        Trade.user_id == user_id,
        Trade.status == TradeStatus.OPEN
    ).all()

    for trade in open_trades:
        try:
            quote = await fetch_market_quote(
                trade.symbol, trade.segment.value,
                keys.groww_api_key or "", keys.groww_access_token or ""
            )
            current_price = quote.get("ltp", trade.current_price or trade.entry_price)
            trade.current_price = current_price

            if trade.entry_price:
                if trade.side == OrderSide.BUY:
                    trade.pnl = (current_price - trade.entry_price) * trade.quantity
                else:
                    trade.pnl = (trade.entry_price - current_price) * trade.quantity
                trade.pnl_pct = (trade.pnl / (trade.entry_price * trade.quantity)) * 100
                trade.net_pnl = trade.pnl - (trade.charges or 0)

            should_close = False
            close_reason = ""

            if trade.stop_loss and trade.side == OrderSide.BUY and current_price <= trade.stop_loss:
                should_close = True
                close_reason = "Stop loss hit"
            elif trade.stop_loss and trade.side == OrderSide.SELL and current_price >= trade.stop_loss:
                should_close = True
                close_reason = "Stop loss hit"
            elif trade.target and trade.side == OrderSide.BUY and current_price >= trade.target:
                should_close = True
                close_reason = "Target achieved"
            elif trade.target and trade.side == OrderSide.SELL and current_price <= trade.target:
                should_close = True
                close_reason = "Target achieved"

            if trade.entry_time and (datetime.now(IST) - trade.entry_time.replace(tzinfo=IST)).total_seconds() > 21600:
                should_close = True
                close_reason = "Position timeout (6hrs)"

            if should_close:
                trade.exit_price = current_price
                trade.exit_time = datetime.now(IST)
                trade.status = TradeStatus.CLOSED
                exit_charges = calculate_charges(trade.segment.value, trade.quantity, current_price, "SELL" if trade.side == OrderSide.BUY else "BUY")
                trade.charges = (trade.charges or 0) + exit_charges
                trade.net_pnl = trade.pnl - trade.charges
                trade.notes = close_reason

                if trade.signal_id:
                    signal = db.query(Signal).filter(Signal.id == trade.signal_id).first()
                    if signal:
                        signal.status = SignalStatus.COMPLETED

                logger.info(f"Trade closed: {trade.symbol} | {close_reason} | P&L: ₹{trade.pnl:.2f}")

            db.commit()

        except Exception as e:
            logger.error(f"Error updating trade {trade.id}: {e}")
            db.rollback()


async def run_risk_check(db: Session, user_id: int, bot_config: BotConfig):
    """Run AI-powered risk check on current portfolio."""
    keys = get_user_api_keys(db, user_id)
    if not keys or not keys.openai_api_key:
        return

    open_trades = db.query(Trade).filter(
        Trade.user_id == user_id,
        Trade.status == TradeStatus.OPEN
    ).all()

    positions = [
        {
            "symbol": t.symbol,
            "side": t.side.value,
            "entry_price": t.entry_price,
            "current_price": t.current_price,
            "pnl_pct": t.pnl_pct,
            "segment": t.segment.value
        }
        for t in open_trades
    ]

    today_pnl = _get_today_pnl(db, user_id)
    max_daily_loss = bot_config.max_capital * (bot_config.max_daily_loss / 100)

    risk_result = await analyze_risk(
        keys.openai_api_key, positions, today_pnl,
        max_daily_loss, bot_config.max_capital
    )

    if risk_result.get("should_stop_trading"):
        bot_config.status = BotStatus.PAUSED
        db.commit()
        log_bot_event(db, user_id, bot_config.id, "CRITICAL",
                      "Bot paused by risk management", risk_result)

    return risk_result


def _get_today_pnl(db: Session, user_id: int) -> float:
    today = date.today()
    trades = db.query(Trade).filter(
        Trade.user_id == user_id,
        Trade.trade_date == today,
        Trade.status == TradeStatus.CLOSED
    ).all()
    return sum(t.net_pnl or 0 for t in trades)


def update_daily_pnl(db: Session, user_id: int, record_date: date = None):
    """Recalculate and persist daily P&L record."""
    if not record_date:
        record_date = date.today()

    trades = db.query(Trade).filter(
        Trade.user_id == user_id,
        Trade.trade_date == record_date,
        Trade.status == TradeStatus.CLOSED
    ).all()

    if not trades:
        return

    for segment in [None] + list(MarketSegment):
        seg_trades = trades if segment is None else [t for t in trades if t.segment == segment]
        if not seg_trades and segment is not None:
            continue

        winning = [t for t in seg_trades if (t.net_pnl or 0) > 0]
        losing = [t for t in seg_trades if (t.net_pnl or 0) <= 0]
        profits = [t.net_pnl for t in winning]
        losses = [abs(t.net_pnl) for t in losing]

        record = db.query(PnLRecord).filter(
            PnLRecord.user_id == user_id,
            PnLRecord.record_date == record_date,
            PnLRecord.segment == segment
        ).first()

        if not record:
            record = PnLRecord(
                user_id=user_id,
                record_date=record_date,
                year=record_date.year,
                month=record_date.month,
                segment=segment
            )
            db.add(record)

        record.total_trades = len(seg_trades)
        record.winning_trades = len(winning)
        record.losing_trades = len(losing)
        record.gross_pnl = sum(t.pnl or 0 for t in seg_trades)
        record.total_charges = sum(t.charges or 0 for t in seg_trades)
        record.net_pnl = sum(t.net_pnl or 0 for t in seg_trades)
        record.win_rate = (len(winning) / len(seg_trades) * 100) if seg_trades else 0
        record.avg_profit = (sum(profits) / len(profits)) if profits else 0
        record.avg_loss = (sum(losses) / len(losses)) if losses else 0
        record.max_profit = max(profits) if profits else 0
        record.max_loss = max(losses) if losses else 0

    db.commit()
