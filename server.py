"""
A股量化回测系统 v3.0 — Flask + ECharts Web 版
运行：python server.py  然后浏览器打开 http://127.0.0.1:5000
"""

from flask import Flask, render_template, request, jsonify
import numpy as np
import pandas as pd
import time

from data_fetcher   import fetch_stock_daily, search_stocks
from indicators     import add_all_indicators
from backtest_engine import run_backtest
from strategies     import STRATEGY_REGISTRY, STRATEGY_DEFAULTS

app = Flask(__name__)

# ── API 全局限流 ──
_last_api_call = 0
API_COOLDOWN = 8  # 两次回测请求之间最少间隔（秒）


@app.route("/")
def index():
    return render_template("index.html",
                           strategies=list(STRATEGY_REGISTRY.keys()),
                           default_strategy=list(STRATEGY_REGISTRY.keys())[0])


@app.route("/api/search")
def api_search():
    q = request.args.get("q", "")
    try:
        results = search_stocks(q, limit=15)
        return jsonify(results)
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500


def _safe_val(x):
    """numpy 标量 → Python 原生类型，NaN → None"""
    if x is None:
        return None
    if isinstance(x, (np.floating,)):
        v = float(x)
        return v if np.isfinite(v) else None
    if isinstance(x, (np.integer,)):
        return int(x)
    return x


@app.route("/api/backtest", methods=["POST"])
def api_backtest():
    global _last_api_call

    # 冷却检查
    now = time.time()
    gap = now - _last_api_call
    if gap < API_COOLDOWN:
        remaining = int(API_COOLDOWN - gap)
        return jsonify({
            "success": False,
            "error": f"请求太频繁，请等待 {remaining} 秒后重试",
            "retry_after": remaining,
        }), 429

    _last_api_call = now
    p = request.json or {}
    symbol      = p.get("symbol", "000001")
    start_date  = p.get("start_date", "20200101")
    end_date    = p.get("end_date") or None
    strategy    = p.get("strategy", list(STRATEGY_REGISTRY.keys())[0])
    init_cash   = float(p.get("init_cash", 1_000_000))
    commission  = float(p.get("commission", 0.0003))

    try:
        df = fetch_stock_daily(symbol, start_date, end_date)
        df_ind = add_all_indicators(df)

        cls = STRATEGY_REGISTRY[strategy]
        sp  = STRATEGY_DEFAULTS.get(strategy, {})
        _, _, summary, returns, markers = run_backtest(
            cls, df_ind[["open", "high", "low", "close", "volume"]],
            init_cash, commission, strategy_params=sp)

        # ── K线数据 ──
        kline = []
        dates = df_ind.index.strftime("%Y-%m-%d").tolist()
        ov = df_ind["open"].values
        cv = df_ind["close"].values
        hv = df_ind["high"].values
        lv = df_ind["low"].values
        vol = df_ind["volume"].values
        for i, d in enumerate(dates):
            kline.append([
                d,
                _safe_val(ov[i]), _safe_val(cv[i]),
                _safe_val(lv[i]), _safe_val(hv[i]),
                _safe_val(vol[i]),
            ])

        # ── 指标序列 ──
        def col_vals(name):
            if name not in df_ind.columns:
                return None
            vals = df_ind[name].values
            return [[dates[i], _safe_val(vals[i])] for i in range(len(dates))
                    if not (isinstance(vals[i], float) and np.isnan(vals[i]))]

        indicators = {
            "ma5":    col_vals("ma5"),
            "ma20":   col_vals("ma20"),
            "ma60":   col_vals("ma60"),
            "macd":   col_vals("macd"),
            "macd_signal": col_vals("macd_signal"),
            "macd_hist":   col_vals("macd_hist"),
            "rsi6":   col_vals("rsi6"),
            "rsi14":  col_vals("rsi14"),
            "K":      col_vals("K"),
            "D":      col_vals("D"),
            "J":      col_vals("J"),
            "bb_upper": col_vals("bb_upper"),
            "bb_mid":   col_vals("bb_mid"),
            "bb_lower": col_vals("bb_lower"),
            "bb_pct":   col_vals("bb_pct"),
            "vr":      col_vals("vr"),
        }

        # ── 净值 ──
        nav_data = None
        if returns is not None and len(returns) > 0:
            cum = (1 + returns).cumprod()
            dd  = (cum - cum.cummax()) / cum.cummax()
            nav_dates = returns.index.strftime("%Y-%m-%d").tolist()
            nav_data = {
                "dates":  nav_dates,
                "nav":    [[nav_dates[i], _safe_val(cum.values[i])]
                           for i in range(len(nav_dates))],
                "dd":     [[nav_dates[i], _safe_val(dd.values[i] * 100)]
                           for i in range(len(nav_dates))],
            }

        # ── 摘要 ──
        summary_clean = {k: _safe_val(v) for k, v in summary.items()} if summary else None

        return jsonify({
            "success":    True,
            "symbol":     symbol,
            "kline":      kline,
            "indicators": indicators,
            "nav":        nav_data,
            "summary":    summary_clean,
            "markers":    markers,
        })

    except Exception as e:
        import traceback
        traceback.print_exc()
        err_str = str(e)
        if "Connection" in err_str or "RemoteDisconnected" in err_str:
            msg = "数据源拒绝连接（请求过于频繁触发反爬）\n建议等待 30-60 秒后重试"
            retry_after = 40
        elif "所有数据源均失败" in err_str:
            msg = f"数据获取失败: {err_str}\n建议等待 1-2 分钟后再试，或检查股票代码是否正确"
            retry_after = 60
        elif "date" in err_str.lower():
            msg = f"日期范围错误: {err_str}\n该股票可能在此区间内无数据"
            retry_after = 0
        else:
            msg = f"回测失败: {err_str}"
            retry_after = 0
        return jsonify({"success": False, "error": msg, "retry_after": retry_after})


if __name__ == "__main__":
    print("╔══════════════════════════════════════════╗")
    print("║   A股量化回测系统  v3.0  Web版           ║")
    print("╠══════════════════════════════════════════╣")
    print("║  打开浏览器 → http://127.0.0.1:5000      ║")
    print("╚══════════════════════════════════════════╝")
    app.run(debug=False, host="127.0.0.1", port=5000)
