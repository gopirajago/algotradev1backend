import json
import logging
from typing import Optional, List, Dict, Any
from openai import AsyncOpenAI
from sqlalchemy.orm import Session
from ..models import UserApiKey

logger = logging.getLogger(__name__)


def get_openai_client(api_key: str) -> AsyncOpenAI:
    return AsyncOpenAI(api_key=api_key)


async def generate_strategy(
    api_key: str,
    segment: str,
    symbols: List[str],
    market_condition: str = "neutral",
    risk_appetite: str = "moderate",
    capital: float = 100000.0
) -> Dict[str, Any]:
    """Use ChatGPT to generate a trading strategy for given parameters."""
    try:
        client = get_openai_client(api_key)
        prompt = f"""You are an expert Indian stock market algorithmic trading strategist.
Generate a complete trading strategy for the following parameters:

- Market Segment: {segment} (Indian market - NSE/BSE for Cash, NFO for F&O, MCX for commodities)
- Symbols to trade: {', '.join(symbols)}
- Market Condition: {market_condition}
- Risk Appetite: {risk_appetite}
- Available Capital: ₹{capital:,.0f}

Provide a JSON response with this exact structure:
{{
  "strategy_name": "string",
  "description": "string",
  "entry_rules": ["rule1", "rule2", ...],
  "exit_rules": ["rule1", "rule2", ...],
  "risk_management": {{
    "stop_loss_pct": number,
    "target_pct": number,
    "max_risk_per_trade_pct": number,
    "max_daily_loss_pct": number,
    "position_sizing": "string"
  }},
  "suggested_symbols": ["symbol1", "symbol2", ...],
  "timeframe": "string (e.g., 15min, 1hour, daily)",
  "indicators": ["indicator1", "indicator2", ...],
  "params": {{
    "rsi_period": number,
    "ma_fast": number,
    "ma_slow": number,
    "volume_threshold": number
  }}
}}

Focus on practical, backtested approaches suitable for Indian markets with SEBI regulations in mind."""

        response = await client.chat.completions.create(
            model="gpt-4o",
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
            temperature=0.7
        )
        return json.loads(response.choices[0].message.content)
    except Exception as e:
        logger.error(f"ChatGPT strategy generation error: {e}")
        return _default_strategy(segment, symbols)


async def analyze_signal(
    api_key: str,
    symbol: str,
    segment: str,
    market_data: Dict[str, Any],
    technical_indicators: Dict[str, Any],
    news_context: str = "",
    strategy_params: Dict[str, Any] = {}
) -> Dict[str, Any]:
    """Use ChatGPT to analyze market data and generate a trading signal."""
    try:
        client = get_openai_client(api_key)
        prompt = f"""You are an expert Indian stock market analyst and algorithmic trading bot.
Analyze the following data and generate a trading signal.

Symbol: {symbol} ({segment})
Current Market Data:
- LTP: ₹{market_data.get('ltp', 0)}
- Open: ₹{market_data.get('open', 0)}
- High: ₹{market_data.get('high', 0)}
- Low: ₹{market_data.get('low', 0)}
- Volume: {market_data.get('volume', 0):,}
- Change: {market_data.get('change_pct', 0):.2f}%

Technical Indicators:
{json.dumps(technical_indicators, indent=2)}

Recent News Context:
{news_context if news_context else "No recent news available"}

Strategy Parameters:
{json.dumps(strategy_params, indent=2)}

Respond with a JSON object:
{{
  "action": "BUY" | "SELL" | "HOLD",
  "confidence": 0-100,
  "entry_price": number,
  "target_price": number,
  "stop_loss": number,
  "quantity_suggestion": number,
  "reasoning": "detailed explanation",
  "risk_level": "LOW" | "MEDIUM" | "HIGH",
  "timeframe": "intraday" | "swing" | "positional",
  "key_factors": ["factor1", "factor2", ...]
}}"""

        response = await client.chat.completions.create(
            model="gpt-4o",
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
            temperature=0.3
        )
        return json.loads(response.choices[0].message.content)
    except Exception as e:
        logger.error(f"ChatGPT signal analysis error: {e}")
        return {"action": "HOLD", "confidence": 0, "reasoning": f"Analysis failed: {str(e)}", "risk_level": "HIGH"}


async def analyze_risk(
    api_key: str,
    open_positions: List[Dict[str, Any]],
    daily_pnl: float,
    max_daily_loss: float,
    capital: float,
    market_news: str = ""
) -> Dict[str, Any]:
    """Use ChatGPT to assess portfolio risk and provide recommendations."""
    try:
        client = get_openai_client(api_key)
        prompt = f"""You are a risk management expert for Indian algorithmic trading.
Analyze the current portfolio risk:

Open Positions: {json.dumps(open_positions, indent=2)}
Today's P&L: ₹{daily_pnl:,.2f}
Max Allowed Daily Loss: ₹{max_daily_loss:,.2f} ({(max_daily_loss/capital*100):.1f}% of capital)
Total Capital: ₹{capital:,.2f}

Recent Market News:
{market_news if market_news else "No significant news"}

Provide risk assessment as JSON:
{{
  "risk_score": 0-100,
  "risk_level": "LOW" | "MEDIUM" | "HIGH" | "CRITICAL",
  "should_stop_trading": boolean,
  "recommendations": ["rec1", "rec2", ...],
  "positions_to_close": ["symbol1", ...],
  "alerts": ["alert1", "alert2", ...],
  "summary": "brief risk summary"
}}"""

        response = await client.chat.completions.create(
            model="gpt-4o",
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
            temperature=0.2
        )
        return json.loads(response.choices[0].message.content)
    except Exception as e:
        logger.error(f"Risk analysis error: {e}")
        return {
            "risk_score": 50,
            "risk_level": "MEDIUM",
            "should_stop_trading": False,
            "recommendations": ["Monitor positions closely"],
            "positions_to_close": [],
            "alerts": [f"Risk analysis unavailable: {str(e)}"],
            "summary": "Unable to perform risk analysis"
        }


async def monitor_trade(
    api_key: str,
    trade: Dict[str, Any],
    current_price: float,
    market_data: Dict[str, Any],
    news_context: str = ""
) -> Dict[str, Any]:
    """Use ChatGPT to monitor an active trade and suggest actions."""
    try:
        client = get_openai_client(api_key)
        entry_price = trade.get("entry_price", 0)
        pnl_pct = ((current_price - entry_price) / entry_price * 100) if entry_price else 0
        if trade.get("side") == "SELL":
            pnl_pct = -pnl_pct

        prompt = f"""Monitor this active trade and recommend action:

Trade Details:
- Symbol: {trade.get('symbol')}
- Side: {trade.get('side')}
- Entry Price: ₹{entry_price}
- Current Price: ₹{current_price}
- P&L: {pnl_pct:.2f}%
- Stop Loss: ₹{trade.get('stop_loss', 0)}
- Target: ₹{trade.get('target', 0)}
- Segment: {trade.get('segment')}

Current Market Data: {json.dumps(market_data)}
Recent News: {news_context if news_context else "None"}

Respond as JSON:
{{
  "action": "HOLD" | "EXIT" | "TRAIL_SL" | "PARTIAL_EXIT",
  "urgency": "LOW" | "MEDIUM" | "HIGH",
  "new_stop_loss": number or null,
  "reasoning": "explanation",
  "alerts": ["alert1", ...]
}}"""

        response = await client.chat.completions.create(
            model="gpt-4o",
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
            temperature=0.2
        )
        return json.loads(response.choices[0].message.content)
    except Exception as e:
        logger.error(f"Trade monitoring error: {e}")
        return {"action": "HOLD", "urgency": "LOW", "reasoning": f"Monitoring unavailable: {str(e)}", "alerts": []}


def _default_strategy(segment: str, symbols: List[str]) -> Dict[str, Any]:
    return {
        "strategy_name": f"{segment} Momentum Strategy",
        "description": "EMA crossover with RSI confirmation strategy",
        "entry_rules": [
            "EMA(9) crosses above EMA(21) for BUY",
            "RSI(14) between 40-60 at entry",
            "Volume above 1.5x 20-day average"
        ],
        "exit_rules": [
            "EMA(9) crosses below EMA(21) for exit",
            "Stop loss hit",
            "Target achieved"
        ],
        "risk_management": {
            "stop_loss_pct": 2.0,
            "target_pct": 4.0,
            "max_risk_per_trade_pct": 1.0,
            "max_daily_loss_pct": 5.0,
            "position_sizing": "Fixed risk 1% per trade"
        },
        "suggested_symbols": symbols[:5],
        "timeframe": "15min",
        "indicators": ["EMA9", "EMA21", "RSI14", "Volume"],
        "params": {
            "rsi_period": 14,
            "ma_fast": 9,
            "ma_slow": 21,
            "volume_threshold": 1.5
        }
    }
