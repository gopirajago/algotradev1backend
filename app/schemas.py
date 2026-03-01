from pydantic import BaseModel, EmailStr
from typing import Optional, List, Dict, Any
from datetime import datetime, date
from enum import Enum


class MarketSegment(str, Enum):
    CASH = "CASH"
    FNO = "FNO"
    MCX = "MCX"


class OrderSide(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class SignalStatus(str, Enum):
    GENERATED = "GENERATED"
    ACTIVE = "ACTIVE"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"


class TradeStatus(str, Enum):
    OPEN = "OPEN"
    CLOSED = "CLOSED"
    PARTIAL = "PARTIAL"


class BotStatus(str, Enum):
    RUNNING = "RUNNING"
    STOPPED = "STOPPED"
    PAUSED = "PAUSED"


# --- Auth ---
class UserCreate(BaseModel):
    username: str
    email: EmailStr
    password: str
    full_name: Optional[str] = None


class UserLogin(BaseModel):
    username: str
    password: str


class UserOut(BaseModel):
    id: int
    username: str
    email: str
    full_name: Optional[str]
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True


class Token(BaseModel):
    access_token: str
    token_type: str
    user: UserOut


# --- API Keys ---
class ApiKeyUpdate(BaseModel):
    groww_api_key: Optional[str] = None
    groww_access_token: Optional[str] = None
    openai_api_key: Optional[str] = None
    gemini_api_key: Optional[str] = None


class ApiKeyOut(BaseModel):
    id: int
    groww_api_key: Optional[str]
    groww_access_token: Optional[str]
    openai_api_key: Optional[str]
    gemini_api_key: Optional[str]
    updated_at: Optional[datetime]

    class Config:
        from_attributes = True


# --- Bot Config ---
class BotConfigCreate(BaseModel):
    name: str
    segment: MarketSegment
    strategy_name: Optional[str] = None
    strategy_description: Optional[str] = None
    strategy_params: Optional[Dict[str, Any]] = {}
    symbols: Optional[List[str]] = []
    max_capital: Optional[float] = 100000.0
    risk_per_trade: Optional[float] = 1.0
    max_daily_loss: Optional[float] = 5.0
    max_open_positions: Optional[int] = 5
    stop_loss_pct: Optional[float] = 2.0
    target_pct: Optional[float] = 4.0
    trailing_stop: Optional[bool] = False
    use_news_filter: Optional[bool] = True


class BotConfigUpdate(BotConfigCreate):
    name: Optional[str] = None
    segment: Optional[MarketSegment] = None


class BotConfigOut(BaseModel):
    id: int
    user_id: int
    name: str
    segment: MarketSegment
    strategy_name: Optional[str]
    strategy_description: Optional[str]
    strategy_params: Optional[Dict[str, Any]]
    symbols: Optional[List[str]]
    status: BotStatus
    max_capital: float
    risk_per_trade: float
    max_daily_loss: float
    max_open_positions: int
    stop_loss_pct: float
    target_pct: float
    trailing_stop: bool
    use_news_filter: bool
    is_active: bool
    created_at: datetime
    updated_at: Optional[datetime]

    class Config:
        from_attributes = True


# --- Signal ---
class SignalOut(BaseModel):
    id: int
    user_id: int
    bot_config_id: Optional[int]
    symbol: str
    exchange: Optional[str]
    segment: MarketSegment
    side: OrderSide
    signal_price: Optional[float]
    target_price: Optional[float]
    stop_loss_price: Optional[float]
    quantity: int
    strategy_used: Optional[str]
    reasoning: Optional[str]
    confidence_score: Optional[float]
    news_context: Optional[str]
    technical_indicators: Optional[Dict[str, Any]]
    status: SignalStatus
    generated_at: datetime
    expires_at: Optional[datetime]
    signal_date: Optional[date]

    class Config:
        from_attributes = True


# --- Trade ---
class TradeOut(BaseModel):
    id: int
    user_id: int
    signal_id: Optional[int]
    symbol: str
    exchange: Optional[str]
    segment: MarketSegment
    side: OrderSide
    quantity: int
    entry_price: Optional[float]
    exit_price: Optional[float]
    stop_loss: Optional[float]
    target: Optional[float]
    current_price: Optional[float]
    pnl: float
    pnl_pct: float
    charges: float
    net_pnl: float
    status: TradeStatus
    entry_time: datetime
    exit_time: Optional[datetime]
    trade_date: Optional[date]
    notes: Optional[str]
    groww_order_id: Optional[str]
    bot_managed: bool

    class Config:
        from_attributes = True


# --- PnL ---
class PnLRecordOut(BaseModel):
    id: int
    user_id: int
    record_date: date
    year: int
    month: int
    segment: Optional[MarketSegment]
    total_trades: int
    winning_trades: int
    losing_trades: int
    gross_pnl: float
    total_charges: float
    net_pnl: float
    win_rate: float
    avg_profit: float
    avg_loss: float
    max_profit: float
    max_loss: float

    class Config:
        from_attributes = True


# --- News ---
class NewsEventOut(BaseModel):
    id: int
    title: str
    summary: Optional[str]
    source: Optional[str]
    url: Optional[str]
    sentiment: Optional[str]
    impact_score: Optional[float]
    affected_symbols: Optional[List[str]]
    affected_segments: Optional[List[str]]
    event_type: Optional[str]
    fetched_at: datetime
    event_date: Optional[date]

    class Config:
        from_attributes = True


# --- Market Data ---
class MarketDataOut(BaseModel):
    symbol: str
    exchange: Optional[str]
    segment: MarketSegment
    ltp: Optional[float]
    open_price: Optional[float]
    high_price: Optional[float]
    low_price: Optional[float]
    close_price: Optional[float]
    volume: Optional[int]
    change: Optional[float]
    change_pct: Optional[float]
    bid: Optional[float]
    ask: Optional[float]
    oi: Optional[int]
    snapshot_time: Optional[datetime]

    class Config:
        from_attributes = True


# --- Strategy Generation ---
class StrategyRequest(BaseModel):
    segment: MarketSegment
    symbols: List[str]
    market_condition: Optional[str] = None
    risk_appetite: Optional[str] = "moderate"
    capital: Optional[float] = 100000.0


class StrategyResponse(BaseModel):
    strategy_name: str
    description: str
    entry_rules: List[str]
    exit_rules: List[str]
    risk_management: Dict[str, Any]
    suggested_symbols: List[str]
    timeframe: str
    indicators: List[str]
    params: Dict[str, Any]


# --- Bot Control ---
class BotActionResponse(BaseModel):
    success: bool
    message: str
    bot_id: int
    status: BotStatus


# --- Dashboard ---
class DashboardStats(BaseModel):
    total_capital: float
    deployed_capital: float
    available_capital: float
    today_pnl: float
    today_pnl_pct: float
    month_pnl: float
    total_trades_today: int
    open_positions: int
    active_bots: int
    total_signals_today: int
    win_rate_month: float


# --- Bot Log ---
class BotLogOut(BaseModel):
    id: int
    level: str
    message: str
    details: Optional[Dict[str, Any]]
    created_at: datetime

    class Config:
        from_attributes = True
