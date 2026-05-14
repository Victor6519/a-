"""
回测引擎 - backtrader 封装
"""

import backtrader as bt
import backtrader.analyzers as bta
import pandas as pd
import numpy as np


class AKShareData(bt.feeds.PandasData):
    params = (
        ("datetime", None),
        ("open",    "open"),
        ("high",    "high"),
        ("low",     "low"),
        ("close",   "close"),
        ("volume",  "volume"),
        ("openinterest", -1),
    )


class TradeMarker(bt.Analyzer):
    """记录每笔交易的买卖点（日期 + 价格）"""
    def create_analysis(self):
        self.rets = {"buys": [], "sells": []}

    def notify_order(self, order):
        if order.status == order.Completed:
            d = self.strategy.datetime.date().isoformat()
            p = round(order.executed.price, 2)
            if order.isbuy():
                self.rets["buys"].append([d, p])
            elif order.issell():
                self.rets["sells"].append([d, p])

    def get_analysis(self):
        return self.rets


ANALYZERS = [
    (bta.SharpeRatio,   {"_name": "sharpe",  "riskfreerate": 0.02, "annualize": True}),
    (bta.DrawDown,      {"_name": "drawdown"}),
    (bta.Returns,       {"_name": "returns", "tann": 252}),
    (bta.TradeAnalyzer, {"_name": "trades"}),
    (bta.SQN,           {"_name": "sqn"}),
    (bta.TimeReturn,    {"_name": "time_return", "timeframe": bt.TimeFrame.Days}),
    (TradeMarker,       {"_name": "trade_marker"}),
]


def run_backtest(
    strategy_class,
    data_df: pd.DataFrame,
    init_cash: float = 1_000_000,
    commission: float = 0.0003,
    sizer_pct: float = 0.95,
    strategy_params: dict = None,
) -> tuple:
    cerebro = bt.Cerebro()
    cerebro.adddata(AKShareData(dataname=data_df[["open","high","low","close","volume"]]))
    cerebro.addstrategy(strategy_class, **(strategy_params or {}))
    cerebro.broker.setcash(init_cash)
    cerebro.broker.setcommission(commission=commission)
    cerebro.addsizer(bt.sizers.PercentSizer, percents=sizer_pct * 100)
    for cls, params in ANALYZERS:
        cerebro.addanalyzer(cls, **params)

    results = cerebro.run()
    summary = _parse(cerebro, results, init_cash)
    returns = _extract_returns(results)
    markers = _extract_markers(results)
    return cerebro, results, summary, returns, markers


def _parse(cerebro, results, init_cash):
    s = results[0]
    final = cerebro.broker.getvalue()

    sharpe = s.analyzers.sharpe.get_analysis().get("sharperatio") or 0
    dd     = s.analyzers.drawdown.get_analysis()
    ret    = s.analyzers.returns.get_analysis()
    ta     = s.analyzers.trades.get_analysis()
    sqn    = s.analyzers.sqn.get_analysis().get("sqn") or 0

    total  = ta.get("total",  {}).get("closed", 0)
    won    = ta.get("won",    {}).get("total",  0)
    lost   = ta.get("lost",   {}).get("total",  0)
    aw     = ta.get("won",  {}).get("pnl", {}).get("average", 0)
    al     = ta.get("lost", {}).get("pnl", {}).get("average", 0)

    return {
        "init_cash":   init_cash,
        "final_value": final,
        "total_ret":   (final - init_cash) / init_cash * 100,
        "annual_ret":  ret.get("rnorm100", 0),
        "sharpe":      sharpe,
        "max_dd":      dd.get("max", {}).get("drawdown", 0),
        "max_dd_dur":  dd.get("max", {}).get("len", 0),
        "sqn":         sqn,
        "n_trades":    total,
        "n_win":       won,
        "n_loss":      lost,
        "win_rate":    won / total * 100 if total > 0 else 0,
        "pl_ratio":    abs(aw / al) if al != 0 else 0,
    }


def _extract_returns(results):
    tr = results[0].analyzers.time_return.get_analysis()
    s  = pd.Series(tr)
    s.index = pd.to_datetime(s.index)
    return s.sort_index()


def _extract_markers(results):
    """提取买卖点标记"""
    return results[0].analyzers.trade_marker.get_analysis()
