from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.orm import Session
from typing import List, Optional
from ..database import get_db
from ..models import User, BotConfig, BotStatus, BotLog
from ..schemas import BotConfigCreate, BotConfigUpdate, BotConfigOut, BotActionResponse, BotLogOut
from ..auth import get_current_user
from ..services.trading_engine import run_bot_cycle, update_open_trades, run_risk_check

router = APIRouter(prefix="/api/bots", tags=["bots"])


@router.get("/", response_model=List[BotConfigOut])
def list_bots(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    return db.query(BotConfig).filter(
        BotConfig.user_id == current_user.id,
        BotConfig.is_active == True
    ).all()


@router.post("/", response_model=BotConfigOut)
def create_bot(
    data: BotConfigCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    bot = BotConfig(user_id=current_user.id, **data.model_dump())
    db.add(bot)
    db.commit()
    db.refresh(bot)
    return bot


@router.get("/{bot_id}", response_model=BotConfigOut)
def get_bot(bot_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    bot = _get_bot(db, bot_id, current_user.id)
    return bot


@router.put("/{bot_id}", response_model=BotConfigOut)
def update_bot(
    bot_id: int,
    data: BotConfigUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    bot = _get_bot(db, bot_id, current_user.id)
    update_data = data.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(bot, key, value)
    db.commit()
    db.refresh(bot)
    return bot


@router.delete("/{bot_id}")
def delete_bot(bot_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    bot = _get_bot(db, bot_id, current_user.id)
    bot.is_active = False
    db.commit()
    return {"success": True, "message": "Bot deleted"}


@router.post("/{bot_id}/start", response_model=BotActionResponse)
def start_bot(bot_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    bot = _get_bot(db, bot_id, current_user.id)
    if bot.status == BotStatus.RUNNING:
        raise HTTPException(status_code=400, detail="Bot is already running")
    bot.status = BotStatus.RUNNING
    db.commit()
    return BotActionResponse(success=True, message="Bot started", bot_id=bot_id, status=BotStatus.RUNNING)


@router.post("/{bot_id}/stop", response_model=BotActionResponse)
def stop_bot(bot_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    bot = _get_bot(db, bot_id, current_user.id)
    bot.status = BotStatus.STOPPED
    db.commit()
    return BotActionResponse(success=True, message="Bot stopped", bot_id=bot_id, status=BotStatus.STOPPED)


@router.post("/{bot_id}/pause", response_model=BotActionResponse)
def pause_bot(bot_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    bot = _get_bot(db, bot_id, current_user.id)
    bot.status = BotStatus.PAUSED
    db.commit()
    return BotActionResponse(success=True, message="Bot paused", bot_id=bot_id, status=BotStatus.PAUSED)


@router.post("/{bot_id}/run-cycle")
async def trigger_bot_cycle(
    bot_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    bot = _get_bot(db, bot_id, current_user.id)
    if bot.status != BotStatus.RUNNING:
        raise HTTPException(status_code=400, detail="Bot must be running to trigger a cycle")
    results = await run_bot_cycle(db, bot)
    return {"success": True, "results": results}


@router.post("/{bot_id}/risk-check")
async def trigger_risk_check(
    bot_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    bot = _get_bot(db, bot_id, current_user.id)
    result = await run_risk_check(db, current_user.id, bot)
    return {"success": True, "risk_assessment": result}


@router.get("/{bot_id}/logs", response_model=List[BotLogOut])
def get_bot_logs(
    bot_id: int,
    limit: int = 50,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    _get_bot(db, bot_id, current_user.id)
    logs = db.query(BotLog).filter(
        BotLog.bot_config_id == bot_id
    ).order_by(BotLog.created_at.desc()).limit(limit).all()
    return logs


def _get_bot(db: Session, bot_id: int, user_id: int) -> BotConfig:
    bot = db.query(BotConfig).filter(
        BotConfig.id == bot_id,
        BotConfig.user_id == user_id,
        BotConfig.is_active == True
    ).first()
    if not bot:
        raise HTTPException(status_code=404, detail="Bot not found")
    return bot
