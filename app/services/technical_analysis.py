import numpy as np
import pandas as pd
from typing import List, Dict, Any, Optional


def calculate_indicators(candles: List[Dict[str, Any]], params: Dict[str, Any] = {}) -> Dict[str, Any]:
    """Calculate technical indicators from OHLCV candle data."""
    if len(candles) < 30:
        return {}

    df = pd.DataFrame(candles)
    df['close'] = pd.to_numeric(df['close'], errors='coerce')
    df['open'] = pd.to_numeric(df['open'], errors='coerce')
    df['high'] = pd.to_numeric(df['high'], errors='coerce')
    df['low'] = pd.to_numeric(df['low'], errors='coerce')
    df['volume'] = pd.to_numeric(df['volume'], errors='coerce')
    df = df.dropna()

    if len(df) < 20:
        return {}

    rsi_period = params.get("rsi_period", 14)
    ma_fast = params.get("ma_fast", 9)
    ma_slow = params.get("ma_slow", 21)
    ma_200 = 200

    indicators = {}

    # EMAs
    indicators[f"ema_{ma_fast}"] = _ema(df['close'], ma_fast)
    indicators[f"ema_{ma_slow}"] = _ema(df['close'], ma_slow)
    if len(df) >= ma_200:
        indicators["ema_200"] = _ema(df['close'], ma_200)

    # SMA
    indicators["sma_50"] = float(df['close'].rolling(50).mean().iloc[-1]) if len(df) >= 50 else None
    indicators["sma_200"] = float(df['close'].rolling(200).mean().iloc[-1]) if len(df) >= 200 else None

    # RSI
    indicators[f"rsi_{rsi_period}"] = _rsi(df['close'], rsi_period)

    # MACD
    macd_line, signal_line, histogram = _macd(df['close'])
    indicators["macd"] = macd_line
    indicators["macd_signal"] = signal_line
    indicators["macd_histogram"] = histogram

    # Bollinger Bands
    bb_upper, bb_middle, bb_lower = _bollinger_bands(df['close'])
    indicators["bb_upper"] = bb_upper
    indicators["bb_middle"] = bb_middle
    indicators["bb_lower"] = bb_lower

    # ATR
    indicators["atr_14"] = _atr(df, 14)

    # Volume analysis
    indicators["volume_avg_20"] = float(df['volume'].rolling(20).mean().iloc[-1])
    indicators["volume_ratio"] = float(df['volume'].iloc[-1] / indicators["volume_avg_20"]) if indicators["volume_avg_20"] else 1.0

    # Stochastic
    k, d = _stochastic(df)
    indicators["stoch_k"] = k
    indicators["stoch_d"] = d

    # Trend signals
    fast_ema = indicators[f"ema_{ma_fast}"]
    slow_ema = indicators[f"ema_{ma_slow}"]
    rsi = indicators[f"rsi_{rsi_period}"]
    current_price = float(df['close'].iloc[-1])

    indicators["trend"] = "BULLISH" if fast_ema > slow_ema else "BEARISH"
    indicators["ema_crossover"] = "GOLDEN" if fast_ema > slow_ema else "DEATH"
    indicators["rsi_signal"] = "OVERSOLD" if rsi < 30 else ("OVERBOUGHT" if rsi > 70 else "NEUTRAL")
    indicators["price_vs_ema20"] = "ABOVE" if current_price > _ema(df['close'], 20) else "BELOW"
    indicators["current_price"] = current_price
    indicators["prev_close"] = float(df['close'].iloc[-2])
    indicators["price_change_pct"] = ((current_price - indicators["prev_close"]) / indicators["prev_close"]) * 100

    # Support/Resistance
    indicators["resistance"] = float(df['high'].rolling(20).max().iloc[-1])
    indicators["support"] = float(df['low'].rolling(20).min().iloc[-1])

    return {k: (round(v, 4) if isinstance(v, float) else v) for k, v in indicators.items() if v is not None}


def _ema(series: pd.Series, period: int) -> float:
    if len(series) < period:
        return float(series.mean())
    ema = series.ewm(span=period, adjust=False).mean()
    return float(ema.iloc[-1])


def _rsi(series: pd.Series, period: int = 14) -> float:
    delta = series.diff()
    gain = delta.where(delta > 0, 0.0)
    loss = -delta.where(delta < 0, 0.0)
    avg_gain = gain.rolling(window=period).mean()
    avg_loss = loss.rolling(window=period).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    rsi = 100 - (100 / (1 + rs))
    return float(rsi.iloc[-1]) if not pd.isna(rsi.iloc[-1]) else 50.0


def _macd(series: pd.Series, fast=12, slow=26, signal=9):
    ema_fast = series.ewm(span=fast, adjust=False).mean()
    ema_slow = series.ewm(span=slow, adjust=False).mean()
    macd_line = ema_fast - ema_slow
    signal_line = macd_line.ewm(span=signal, adjust=False).mean()
    histogram = macd_line - signal_line
    return float(macd_line.iloc[-1]), float(signal_line.iloc[-1]), float(histogram.iloc[-1])


def _bollinger_bands(series: pd.Series, period=20, std_dev=2):
    sma = series.rolling(period).mean()
    std = series.rolling(period).std()
    upper = sma + (std * std_dev)
    lower = sma - (std * std_dev)
    return float(upper.iloc[-1]), float(sma.iloc[-1]), float(lower.iloc[-1])


def _atr(df: pd.DataFrame, period=14) -> float:
    high_low = df['high'] - df['low']
    high_close = (df['high'] - df['close'].shift()).abs()
    low_close = (df['low'] - df['close'].shift()).abs()
    true_range = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    atr = true_range.rolling(period).mean()
    return float(atr.iloc[-1]) if not pd.isna(atr.iloc[-1]) else 0.0


def _stochastic(df: pd.DataFrame, k_period=14, d_period=3):
    low_min = df['low'].rolling(k_period).min()
    high_max = df['high'].rolling(k_period).max()
    k = 100 * (df['close'] - low_min) / (high_max - low_min).replace(0, np.nan)
    d = k.rolling(d_period).mean()
    return float(k.iloc[-1]) if not pd.isna(k.iloc[-1]) else 50.0, float(d.iloc[-1]) if not pd.isna(d.iloc[-1]) else 50.0


def evaluate_strategy_signal(indicators: Dict[str, Any], strategy_params: Dict[str, Any]) -> Dict[str, Any]:
    """Evaluate technical signal based on strategy parameters."""
    if not indicators:
        return {"action": "HOLD", "reason": "Insufficient data", "score": 0}

    score = 0
    reasons = []
    ma_fast_key = f"ema_{strategy_params.get('ma_fast', 9)}"
    ma_slow_key = f"ema_{strategy_params.get('ma_slow', 21)}"
    rsi_key = f"rsi_{strategy_params.get('rsi_period', 14)}"

    fast_ema = indicators.get(ma_fast_key, 0)
    slow_ema = indicators.get(ma_slow_key, 0)
    rsi = indicators.get(rsi_key, 50)
    volume_ratio = indicators.get("volume_ratio", 1.0)
    macd = indicators.get("macd", 0)
    macd_signal = indicators.get("macd_signal", 0)
    current_price = indicators.get("current_price", 0)

    # EMA crossover
    if fast_ema > slow_ema:
        score += 25
        reasons.append("EMA bullish crossover")
    else:
        score -= 25
        reasons.append("EMA bearish crossover")

    # RSI
    if 40 <= rsi <= 60:
        score += 15
        reasons.append(f"RSI neutral ({rsi:.1f})")
    elif rsi < 30:
        score += 20
        reasons.append(f"RSI oversold ({rsi:.1f}) - buy signal")
    elif rsi > 70:
        score -= 20
        reasons.append(f"RSI overbought ({rsi:.1f}) - sell signal")

    # MACD
    if macd > macd_signal:
        score += 20
        reasons.append("MACD above signal line")
    else:
        score -= 20
        reasons.append("MACD below signal line")

    # Volume
    vol_threshold = strategy_params.get("volume_threshold", 1.5)
    if volume_ratio >= vol_threshold:
        score += 15
        reasons.append(f"High volume ({volume_ratio:.1f}x avg)")
    else:
        score -= 5
        reasons.append(f"Low volume ({volume_ratio:.1f}x avg)")

    # Bollinger Bands
    bb_upper = indicators.get("bb_upper", 0)
    bb_lower = indicators.get("bb_lower", 0)
    if current_price and bb_lower and current_price <= bb_lower:
        score += 15
        reasons.append("Price at lower Bollinger Band")
    elif current_price and bb_upper and current_price >= bb_upper:
        score -= 15
        reasons.append("Price at upper Bollinger Band")

    action = "HOLD"
    if score >= 50:
        action = "BUY"
    elif score <= -50:
        action = "SELL"

    return {
        "action": action,
        "score": score,
        "reasons": reasons,
        "rsi": rsi,
        "trend": indicators.get("trend", "NEUTRAL"),
        "volume_ratio": volume_ratio
    }
