"""
策略库 - 10个策略，覆盖趋势/均值回归/突破/量价
"""

import backtrader as bt
import backtrader.indicators as btind


# ══════════════════════════════════════════════
# 1. 双均线
# ══════════════════════════════════════════════
class SMACrossStrategy(bt.Strategy):
    """快慢均线金叉买/死叉卖"""
    params = (("fast", 10), ("slow", 30), ("printlog", False))

    def __init__(self):
        self.cross = btind.CrossOver(
            btind.SMA(self.data.close, period=self.p.fast),
            btind.SMA(self.data.close, period=self.p.slow),
        )

    def next(self):
        if   self.cross > 0 and not self.position: self.buy()
        elif self.cross < 0 and     self.position: self.sell()


# ══════════════════════════════════════════════
# 2. EMA 双均线
# ══════════════════════════════════════════════
class EMACrossStrategy(bt.Strategy):
    """EMA 金叉/死叉，对趋势反应更快"""
    params = (("fast", 12), ("slow", 26), ("printlog", False))

    def __init__(self):
        self.cross = btind.CrossOver(
            btind.EMA(self.data.close, period=self.p.fast),
            btind.EMA(self.data.close, period=self.p.slow),
        )

    def next(self):
        if   self.cross > 0 and not self.position: self.buy()
        elif self.cross < 0 and     self.position: self.sell()


# ══════════════════════════════════════════════
# 3. MACD
# ══════════════════════════════════════════════
class MACDStrategy(bt.Strategy):
    """MACD 零轴上金叉买，零轴下死叉卖"""
    params = (("fast", 12), ("slow", 26), ("signal", 9))

    def __init__(self):
        m = btind.MACD(self.data.close,
                       period_me1=self.p.fast, period_me2=self.p.slow,
                       period_signal=self.p.signal)
        self.macd  = m.macd
        self.cross = btind.CrossOver(m.macd, m.signal)

    def next(self):
        if   self.cross > 0 and self.macd[0] > 0 and not self.position: self.buy()
        elif self.cross < 0 and self.macd[0] < 0 and     self.position: self.sell()


# ══════════════════════════════════════════════
# 4. RSI 均值回归
# ══════════════════════════════════════════════
class RSIStrategy(bt.Strategy):
    """RSI 超卖买入，超买卖出"""
    params = (("period", 14), ("oversold", 30), ("overbought", 70))

    def __init__(self):
        self.rsi = btind.RSI(self.data.close, period=self.p.period)

    def next(self):
        if   self.rsi[0] < self.p.oversold  and not self.position: self.buy()
        elif self.rsi[0] > self.p.overbought and     self.position: self.sell()


# ══════════════════════════════════════════════
# 5. 布林带
# ══════════════════════════════════════════════
class BollingerStrategy(bt.Strategy):
    """价格触及下轨买入，触及上轨卖出（均值回归）"""
    params = (("period", 20), ("devfactor", 2.0))

    def __init__(self):
        self.bb = btind.BollingerBands(self.data.close,
                                       period=self.p.period,
                                       devfactor=self.p.devfactor)

    def next(self):
        c = self.data.close[0]
        if   c < self.bb.lines.bot[0] and not self.position: self.buy()
        elif c > self.bb.lines.top[0] and     self.position: self.sell()


# ══════════════════════════════════════════════
# 6. KDJ
# ══════════════════════════════════════════════
class KDJStrategy(bt.Strategy):
    """KDJ 低位金叉买，高位死叉卖"""
    params = (("period", 9), ("k_smooth", 3), ("d_smooth", 3))

    def __init__(self):
        stoch = btind.Stochastic(self.data,
                                 period=self.p.period,
                                 period_dfast=self.p.k_smooth,
                                 period_dslow=self.p.d_smooth)
        self.K    = stoch.percK
        self.D    = stoch.percD
        self.cross = btind.CrossOver(self.K, self.D)

    def next(self):
        if   self.cross > 0 and self.K[0] < 50 and not self.position: self.buy()
        elif self.cross < 0 and self.K[0] > 50 and     self.position: self.sell()


# ══════════════════════════════════════════════
# 7. 唐奇安通道突破
# ══════════════════════════════════════════════
class DonchianBreakoutStrategy(bt.Strategy):
    """N日高点突破买入，M日低点跌破卖出（海龟策略变种）"""
    params = (("entry_period", 20), ("exit_period", 10))

    def __init__(self):
        self.entry_high = btind.Highest(self.data.high, period=self.p.entry_period)
        self.exit_low   = btind.Lowest(self.data.low,  period=self.p.exit_period)

    def next(self):
        if   self.data.close[0] >= self.entry_high[-1] and not self.position: self.buy()
        elif self.data.close[0] <= self.exit_low[-1]   and     self.position: self.sell()


# ══════════════════════════════════════════════
# 8. ATR 跟踪止损
# ══════════════════════════════════════════════
class ATRTrailingStopStrategy(bt.Strategy):
    """
    均线判断趋势买入，ATR 动态跟踪止损。
    止损线 = 最高价 - multiplier × ATR，只要持仓
    就不断上移止损线，保护利润。
    """
    params = (("ma_period", 20), ("atr_period", 14), ("multiplier", 2.5))

    def __init__(self):
        self.ma  = btind.SMA(self.data.close, period=self.p.ma_period)
        self.atr = btind.ATR(self.data, period=self.p.atr_period)
        self.stop_price = None

    def next(self):
        if not self.position:
            if self.data.close[0] > self.ma[0]:
                self.buy()
                self.stop_price = self.data.close[0] - self.p.multiplier * self.atr[0]
        else:
            new_stop = self.data.high[0] - self.p.multiplier * self.atr[0]
            self.stop_price = max(self.stop_price, new_stop)
            if self.data.close[0] < self.stop_price:
                self.sell()
                self.stop_price = None


# ══════════════════════════════════════════════
# 9. 量价共振
# ══════════════════════════════════════════════
class VolumePriceStrategy(bt.Strategy):
    """
    价格突破均线 且 成交量放大（>均量 N 倍）才买入，
    均线死叉或量能萎缩时卖出。
    """
    params = (("ma_period", 20), ("vol_period", 20), ("vol_ratio", 1.5))

    def __init__(self):
        self.ma     = btind.SMA(self.data.close,  period=self.p.ma_period)
        self.vol_ma = btind.SMA(self.data.volume, period=self.p.vol_period)
        self.cross  = btind.CrossOver(self.data.close, self.ma)

    def next(self):
        vol_ok = self.data.volume[0] > self.vol_ma[0] * self.p.vol_ratio
        if   self.cross > 0 and vol_ok and not self.position: self.buy()
        elif self.cross < 0 and          self.position:       self.sell()


# ══════════════════════════════════════════════
# 10. 双重确认策略（MACD + RSI）
# ══════════════════════════════════════════════
class DualConfirmStrategy(bt.Strategy):
    """
    MACD 金叉 + RSI 从超卖区回升，双重确认才买入，
    任意一个出现卖出信号则平仓。
    """
    params = (("fast", 12), ("slow", 26), ("signal", 9),
              ("rsi_period", 14), ("rsi_low", 35), ("rsi_high", 65))

    def __init__(self):
        m = btind.MACD(self.data.close,
                       period_me1=self.p.fast, period_me2=self.p.slow,
                       period_signal=self.p.signal)
        self.macd_cross = btind.CrossOver(m.macd, m.signal)
        self.rsi        = btind.RSI(self.data.close, period=self.p.rsi_period)

    def next(self):
        macd_buy  = self.macd_cross[0] > 0
        rsi_ok    = self.p.rsi_low < self.rsi[0] < self.p.rsi_high
        macd_sell = self.macd_cross[0] < 0
        rsi_sell  = self.rsi[0] > 75

        if   macd_buy and rsi_ok  and not self.position: self.buy()
        elif (macd_sell or rsi_sell) and self.position:  self.sell()


# ══════════════════════════════════════════════
# 策略注册表
# ══════════════════════════════════════════════
STRATEGY_REGISTRY = {
    "双均线 SMA":       SMACrossStrategy,
    "双均线 EMA":       EMACrossStrategy,
    "MACD":            MACDStrategy,
    "RSI 均值回归":     RSIStrategy,
    "布林带":           BollingerStrategy,
    "KDJ":             KDJStrategy,
    "唐奇安通道突破":    DonchianBreakoutStrategy,
    "ATR 跟踪止损":     ATRTrailingStopStrategy,
    "量价共振":         VolumePriceStrategy,
    "MACD+RSI 双确认": DualConfirmStrategy,
}

# 每个策略的默认参数（供 UI 显示）
STRATEGY_DEFAULTS = {
    "双均线 SMA":       {"fast": 10,  "slow": 30},
    "双均线 EMA":       {"fast": 12,  "slow": 26},
    "MACD":            {"fast": 12,  "slow": 26,  "signal": 9},
    "RSI 均值回归":     {"period": 14, "oversold": 30, "overbought": 70},
    "布林带":           {"period": 20, "devfactor": 2.0},
    "KDJ":             {"period": 9,  "k_smooth": 3, "d_smooth": 3},
    "唐奇安通道突破":    {"entry_period": 20, "exit_period": 10},
    "ATR 跟踪止损":     {"ma_period": 20, "atr_period": 14, "multiplier": 2.5},
    "量价共振":         {"ma_period": 20, "vol_period": 20, "vol_ratio": 1.5},
    "MACD+RSI 双确认": {"fast": 12, "slow": 26, "signal": 9, "rsi_period": 14},
}
