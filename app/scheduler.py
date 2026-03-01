import asyncio
import logging
from datetime import datetime
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from apscheduler.triggers.cron import CronTrigger
from .database import SessionLocal
from .models import BotConfig, BotStatus, Trade, TradeStatus
from .services.trading_engine import run_bot_cycle, update_open_trades, update_daily_pnl, is_market_open
from .services.gemini_service import fetch_market_news, save_news_to_db
from .services.groww_service import get_user_api_keys
import pytz

logger = logging.getLogger(__name__)
IST = pytz.timezone("Asia/Kolkata")
scheduler = AsyncIOScheduler(timezone=IST)


async def run_all_active_bots():
    """Run all active trading bots."""
    db = SessionLocal()
    try:
        active_bots = db.query(BotConfig).filter(
            BotConfig.status == BotStatus.RUNNING,
            BotConfig.is_active == True
        ).all()

        if not active_bots:
            return

        logger.info(f"Running {len(active_bots)} active bots")
        for bot in active_bots:
            if is_market_open(bot.segment.value):
                try:
                    results = await run_bot_cycle(db, bot)
                    logger.info(f"Bot {bot.id} ({bot.name}): {results['signals_generated']} signals generated")
                except Exception as e:
                    logger.error(f"Bot {bot.id} cycle failed: {e}")
    finally:
        db.close()


async def update_all_trades():
    """Update prices for all open trades."""
    db = SessionLocal()
    try:
        open_trades = db.query(Trade).filter(Trade.status == TradeStatus.OPEN).all()
        if not open_trades:
            return

        user_ids = list(set(t.user_id for t in open_trades))
        for user_id in user_ids:
            try:
                await update_open_trades(db, user_id)
            except Exception as e:
                logger.error(f"Trade update failed for user {user_id}: {e}")
    finally:
        db.close()


async def refresh_market_news():
    """Fetch fresh market news for all active users."""
    db = SessionLocal()
    try:
        active_bots = db.query(BotConfig).filter(
            BotConfig.status == BotStatus.RUNNING,
            BotConfig.is_active == True,
            BotConfig.use_news_filter == True
        ).all()

        user_ids = list(set(b.user_id for b in active_bots))
        for user_id in user_ids:
            keys = get_user_api_keys(db, user_id)
            if keys and keys.gemini_api_key:
                try:
                    user_bots = [b for b in active_bots if b.user_id == user_id]
                    segments = list(set(b.segment.value for b in user_bots))
                    symbols = []
                    for b in user_bots:
                        symbols.extend(b.symbols or [])
                    symbols = list(set(symbols))[:10]

                    news_items, _, _, _ = await fetch_market_news(keys.gemini_api_key, segments, symbols)
                    save_news_to_db(db, news_items)
                    logger.info(f"Refreshed {len(news_items)} news items for user {user_id}")
                except Exception as e:
                    logger.error(f"News refresh failed for user {user_id}: {e}")
    finally:
        db.close()


async def calculate_eod_pnl():
    """End-of-day P&L calculation for all users."""
    db = SessionLocal()
    try:
        from datetime import date
        from sqlalchemy import distinct
        user_ids = [r[0] for r in db.query(Trade.user_id).distinct().all()]
        for user_id in user_ids:
            try:
                update_daily_pnl(db, user_id, date.today())
                logger.info(f"EOD P&L calculated for user {user_id}")
            except Exception as e:
                logger.error(f"EOD P&L failed for user {user_id}: {e}")
    finally:
        db.close()


def start_scheduler():
    """Start all scheduled jobs."""
    # Run bot cycles every 15 minutes during market hours
    scheduler.add_job(
        run_all_active_bots,
        IntervalTrigger(minutes=15),
        id="bot_cycles",
        name="Run Active Bot Cycles",
        replace_existing=True
    )

    # Update trade prices every 2 minutes
    scheduler.add_job(
        update_all_trades,
        IntervalTrigger(minutes=2),
        id="trade_price_update",
        name="Update Open Trade Prices",
        replace_existing=True
    )

    # Refresh news every 30 minutes
    scheduler.add_job(
        refresh_market_news,
        IntervalTrigger(minutes=30),
        id="news_refresh",
        name="Refresh Market News",
        replace_existing=True
    )

    # EOD P&L calculation at 4 PM IST Mon-Fri
    scheduler.add_job(
        calculate_eod_pnl,
        CronTrigger(hour=16, minute=0, day_of_week="mon-fri", timezone=IST),
        id="eod_pnl",
        name="End of Day P&L Calculation",
        replace_existing=True
    )

    scheduler.start()
    logger.info("Scheduler started with all jobs")


def stop_scheduler():
    if scheduler.running:
        scheduler.shutdown()
        logger.info("Scheduler stopped")
