from sqlalchemy import (
    Column, Integer, String, Float, Boolean, DateTime, Text,
    Enum, ForeignKey, Date, JSON, BigInteger
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from .database import Base
import enum


class MarketSegment(str, enum.Enum):
    CASH = "CASH"
    FNO = "FNO"
    MCX = "MCX"


class OrderSide(str, enum.Enum):
    BUY = "BUY"
    SELL = "SELL"


class SignalStatus(str, enum.Enum):
    GENERATED = "GENERATED"
    ACTIVE = "ACTIVE"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"


class TradeStatus(str, enum.Enum):
    OPEN = "OPEN"
    CLOSED = "CLOSED"
    PARTIAL = "PARTIAL"


class BotStatus(str, enum.Enum):
    RUNNING = "RUNNING"
    STOPPED = "STOPPED"
    PAUSED = "PAUSED"


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(100), unique=True, index=True, nullable=False)
    email = Column(String(200), unique=True, index=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    full_name = Column(String(200))
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    api_keys = relationship("UserApiKey", back_populates="user", cascade="all, delete-orphan")
    bot_configs = relationship("BotConfig", back_populates="user", cascade="all, delete-orphan")
    signals = relationship("Signal", back_populates="user")
    trades = relationship("Trade", back_populates="user")
    pnl_records = relationship("PnLRecord", back_populates="user")


class UserApiKey(Base):
    __tablename__ = "user_api_keys"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    groww_api_key = Column(Text)
    groww_access_token = Column(Text)
    openai_api_key = Column(Text)
    gemini_api_key = Column(Text)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    user = relationship("User", back_populates="api_keys")


class BotConfig(Base):
    __tablename__ = "bot_configs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    name = Column(String(200), nullable=False)
    segment = Column(Enum(MarketSegment), nullable=False)
    strategy_name = Column(String(200))
    strategy_description = Column(Text)
    strategy_params = Column(JSON, default={})
    symbols = Column(JSON, default=[])
    status = Column(Enum(BotStatus), default=BotStatus.STOPPED)
    max_capital = Column(Float, default=100000.0)
    risk_per_trade = Column(Float, default=1.0)
    max_daily_loss = Column(Float, default=5.0)
    max_open_positions = Column(Integer, default=5)
    stop_loss_pct = Column(Float, default=2.0)
    target_pct = Column(Float, default=4.0)
    trailing_stop = Column(Boolean, default=False)
    use_news_filter = Column(Boolean, default=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    user = relationship("User", back_populates="bot_configs")
    signals = relationship("Signal", back_populates="bot_config")


class Signal(Base):
    __tablename__ = "signals"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    bot_config_id = Column(Integer, ForeignKey("bot_configs.id"), nullable=True)
    symbol = Column(String(100), nullable=False)
    exchange = Column(String(50))
    segment = Column(Enum(MarketSegment), nullable=False)
    side = Column(Enum(OrderSide), nullable=False)
    signal_price = Column(Float)
    target_price = Column(Float)
    stop_loss_price = Column(Float)
    quantity = Column(Integer, default=1)
    strategy_used = Column(String(200))
    reasoning = Column(Text)
    confidence_score = Column(Float)
    news_context = Column(Text)
    technical_indicators = Column(JSON, default={})
    status = Column(Enum(SignalStatus), default=SignalStatus.GENERATED)
    generated_at = Column(DateTime(timezone=True), server_default=func.now())
    expires_at = Column(DateTime(timezone=True))
    signal_date = Column(Date, server_default=func.current_date())

    user = relationship("User", back_populates="signals")
    bot_config = relationship("BotConfig", back_populates="signals")
    trade = relationship("Trade", back_populates="signal", uselist=False)


class Trade(Base):
    __tablename__ = "trades"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    signal_id = Column(Integer, ForeignKey("signals.id"), nullable=True)
    symbol = Column(String(100), nullable=False)
    exchange = Column(String(50))
    segment = Column(Enum(MarketSegment), nullable=False)
    side = Column(Enum(OrderSide), nullable=False)
    quantity = Column(Integer, nullable=False)
    entry_price = Column(Float)
    exit_price = Column(Float)
    stop_loss = Column(Float)
    target = Column(Float)
    current_price = Column(Float)
    pnl = Column(Float, default=0.0)
    pnl_pct = Column(Float, default=0.0)
    charges = Column(Float, default=0.0)
    net_pnl = Column(Float, default=0.0)
    status = Column(Enum(TradeStatus), default=TradeStatus.OPEN)
    entry_time = Column(DateTime(timezone=True), server_default=func.now())
    exit_time = Column(DateTime(timezone=True))
    trade_date = Column(Date, server_default=func.current_date())
    notes = Column(Text)
    groww_order_id = Column(String(200))
    bot_managed = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    user = relationship("User", back_populates="trades")
    signal = relationship("Signal", back_populates="trade")


class PnLRecord(Base):
    __tablename__ = "pnl_records"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    record_date = Column(Date, nullable=False)
    year = Column(Integer, nullable=False)
    month = Column(Integer, nullable=False)
    segment = Column(Enum(MarketSegment))
    total_trades = Column(Integer, default=0)
    winning_trades = Column(Integer, default=0)
    losing_trades = Column(Integer, default=0)
    gross_pnl = Column(Float, default=0.0)
    total_charges = Column(Float, default=0.0)
    net_pnl = Column(Float, default=0.0)
    win_rate = Column(Float, default=0.0)
    avg_profit = Column(Float, default=0.0)
    avg_loss = Column(Float, default=0.0)
    max_profit = Column(Float, default=0.0)
    max_loss = Column(Float, default=0.0)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    user = relationship("User", back_populates="pnl_records")


class NewsEvent(Base):
    __tablename__ = "news_events"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(Text, nullable=False)
    summary = Column(Text)
    source = Column(String(200))
    url = Column(Text)
    sentiment = Column(String(20))
    impact_score = Column(Float)
    affected_symbols = Column(JSON, default=[])
    affected_segments = Column(JSON, default=[])
    event_type = Column(String(100))
    fetched_at = Column(DateTime(timezone=True), server_default=func.now())
    event_date = Column(Date, server_default=func.current_date())


class MarketSnapshot(Base):
    __tablename__ = "market_snapshots"

    id = Column(Integer, primary_key=True, index=True)
    symbol = Column(String(100), nullable=False)
    exchange = Column(String(50))
    segment = Column(Enum(MarketSegment), nullable=False)
    ltp = Column(Float)
    open_price = Column(Float)
    high_price = Column(Float)
    low_price = Column(Float)
    close_price = Column(Float)
    volume = Column(BigInteger)
    change = Column(Float)
    change_pct = Column(Float)
    bid = Column(Float)
    ask = Column(Float)
    oi = Column(BigInteger)
    snapshot_time = Column(DateTime(timezone=True), server_default=func.now())


class BotLog(Base):
    __tablename__ = "bot_logs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    bot_config_id = Column(Integer, ForeignKey("bot_configs.id"), nullable=True)
    level = Column(String(20), default="INFO")
    message = Column(Text, nullable=False)
    details = Column(JSON, default={})
    created_at = Column(DateTime(timezone=True), server_default=func.now())
