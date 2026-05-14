"""
数据获取模块 - 基于 akshare（双数据源 + 智能退避）
"""

import akshare as ak
import pandas as pd
import numpy as np
import time
import random
import ssl
import json
from datetime import datetime
from pathlib import Path
from functools import wraps
from typing import Optional

# VPN/代理环境 SSL 兼容
ssl._create_default_https_context = ssl._create_unverified_context

DATA_DIR = Path("./data")
DATA_DIR.mkdir(exist_ok=True)

PRESET_STOCKS = {
    "平安银行 000001": "000001",
    "万科A 000002":   "000002",
    "贵州茅台 600519": "600519",
    "宁德时代 300750": "300750",
    "比亚迪 002594":  "002594",
    "招商银行 600036": "600036",
    "中国平安 601318": "601318",
    "隆基绿能 601012": "601012",
    "五粮液 000858":  "000858",
    "中芯国际 688981": "688981",
    "东方财富 300059": "300059",
    "迈瑞医疗 300760": "300760",
    "海天味业 603288": "603288",
    "恒瑞医药 600276": "600276",
    "中国建筑 601668": "601668",
}

PRESET_INDEX = {
    "沪深300 000300": "000300",
    "中证500 000905": "000905",
    "上证指数 000001": "000001",
    "创业板指 399006": "399006",
}


# ══════════════════════════════════════════════
# 工具函数
# ══════════════════════════════════════════════

def _retry(max_retries=5, base_delay=2.0):
    """带指数退避的重试装饰器"""
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            last_err = None
            for attempt in range(max_retries):
                try:
                    return func(*args, **kwargs)
                except Exception as e:
                    last_err = e
                    if attempt < max_retries - 1:
                        wait = base_delay * (2 ** attempt)
                        print(f"[重试] 第{attempt+1}次失败，{wait:.0f}秒后重试... ({e})")
                        time.sleep(wait)
            raise last_err
        return wrapper
    return decorator


def _parse_date(s: str) -> str:
    """YYYY-MM-DD 或 YYYYMMDD → YYYYMMDD"""
    s = s.strip().replace("-", "").replace("/", "")
    return s if len(s) == 8 and s.isdigit() else _today()


def _today() -> str:
    return datetime.today().strftime("%Y%m%d")


def _symbol_prefix(symbol: str) -> str:
    """给股票代码加交易所前缀"""
    if symbol.startswith(("6", "5", "9")):
        return f"sh{symbol}"
    return f"sz{symbol}"


def _random_delay():
    """请求前随机延迟，避免被识别为爬虫"""
    time.sleep(random.uniform(0.8, 2.0))


# ── 上市日期缓存 ──
_listing_date_cache = {}  # {symbol: "YYYYMMDD"}


def _get_listing_date(symbol: str) -> Optional[str]:
    """获取股票上市日期（带缓存），失败返回 None"""
    if symbol in _listing_date_cache:
        return _listing_date_cache[symbol]
    try:
        _rate_limit("eastmoney", min_interval=3.0)
        _random_delay()
        info = ak.stock_individual_info_em(symbol=symbol)
        # info 是 DataFrame，列名"item"/"value"，找"上市时间"
        row = info[info["item"] == "上市时间"]
        if not row.empty:
            date_str = row["value"].values[0]
            # 格式可能是 "2020-10-27" 或 "20201027"
            date_str = str(date_str).strip().replace("-", "")
            if len(date_str) == 8 and date_str.isdigit():
                _listing_date_cache[symbol] = date_str
                print(f"[上市日期] {symbol} → {date_str}")
                return date_str
    except Exception as e:
        print(f"[上市日期] {symbol} 查询失败: {e}")
    return None


def _fix_start_date(symbol: str, start_date: str, end_date: str) -> str:
    """如果起始日期早于上市日期，自动修正"""
    listing = _get_listing_date(symbol)
    if listing and start_date < listing <= end_date:
        print(f"[修正] {symbol} 上市于 {listing}，起始日期 {start_date}→{listing}")
        return listing
    return start_date


# ── 全局限流：每个数据源最少间隔 ──
_last_request = {}  # {source_name: timestamp}


def _rate_limit(source: str, min_interval: float = 3.0):
    """同一数据源两次请求之间至少间隔 min_interval 秒"""
    now = time.time()
    last = _last_request.get(source, 0)
    gap = now - last
    if gap < min_interval:
        wait = min_interval - gap + random.uniform(0, 1.0)
        print(f"[限流] {source} 冷却 {wait:.1f}秒...")
        time.sleep(wait)
    _last_request[source] = time.time()


def _rename_columns(df: pd.DataFrame) -> pd.DataFrame:
    """统一列名并设置日期索引"""
    df = df.rename(columns={
        "日期": "date", "开盘": "open", "最高": "high",
        "最低": "low",  "收盘": "close", "成交量": "volume",
        "成交额": "amount", "换手率": "turnover",
        "涨跌幅": "change_pct", "涨跌额": "change_amt", "振幅": "amplitude",
    })
    if "date" in df.columns:
        df["date"] = pd.to_datetime(df["date"])
        df = df.set_index("date")
    df = df.sort_index()
    return df


def _rename_sina_columns(df: pd.DataFrame) -> pd.DataFrame:
    """新浪数据源列名统一"""
    col_map = {}
    for c in df.columns:
        cl = c.lower()
        if cl == "date" or "日期" in c:
            col_map[c] = "date"
        elif "open" in cl or "开盘" in c:
            col_map[c] = "open"
        elif "high" in cl or "最高" in c:
            col_map[c] = "high"
        elif "low" in cl or "最低" in c:
            col_map[c] = "low"
        elif "close" in cl or "收盘" in c:
            col_map[c] = "close"
        elif "volume" in cl or "成交" in c:
            col_map[c] = "volume"
    if col_map:
        df = df.rename(columns=col_map)
    if "date" in df.columns:
        df["date"] = pd.to_datetime(df["date"])
        df = df.set_index("date")
    df = df.sort_index()
    return df


# ══════════════════════════════════════════════
# 数据获取（双源降级）
# ══════════════════════════════════════════════

def _fetch_eastmoney(symbol, start_date, end_date, adjust):
    """东方财富源（主）"""
    _rate_limit("eastmoney", min_interval=5.0)
    _random_delay()
    @_retry(max_retries=3, base_delay=3.0)
    def _do():
        return ak.stock_zh_a_hist(
            symbol=symbol, period="daily",
            start_date=start_date, end_date=end_date, adjust=adjust,
        )
    return _do()


def _fetch_baostock(symbol, start_date, end_date, adjust):
    """baostock 源（主数据源，独立服务器，稳定）"""
    import baostock as bs
    adjust_map = {"qfq": "2", "hfq": "1", "": "3"}
    adj = adjust_map.get(adjust, "2")

    # baostock 需要 YYYY-MM-DD 格式
    sd = f"{start_date[:4]}-{start_date[4:6]}-{start_date[6:8]}"
    ed = f"{end_date[:4]}-{end_date[4:6]}-{end_date[6:8]}"
    prefixed = _symbol_prefix(symbol).replace("sz", "sz.").replace("sh", "sh.")
    _random_delay()

    @_retry(max_retries=3, base_delay=2.0)
    def _do():
        bs.login()
        try:
            rs = bs.query_history_k_data_plus(
                prefixed,
                "date,open,high,low,close,volume,amount,turn",
                start_date=sd, end_date=ed,
                frequency="d", adjustflag=adj,
            )
            rows = []
            while rs.next():
                rows.append(rs.get_row_data())
            if not rows:
                raise RuntimeError(f"baostock 返回空数据: {prefixed}")
            df = pd.DataFrame(rows, columns=["date","open","high","low","close","volume","amount","turn"])
            for c in ["open","high","low","close","volume"]:
                df[c] = pd.to_numeric(df[c], errors="coerce")
            return df
        finally:
            bs.logout()
    return _do()


def _fetch_sina(symbol, start_date, end_date):
    """新浪源（备用）"""
    _rate_limit("sina", min_interval=5.0)
    _random_delay()
    prefixed = _symbol_prefix(symbol)
    @_retry(max_retries=2, base_delay=3.0)
    def _do():
        return ak.stock_zh_a_daily(
            symbol=prefixed, start_date=start_date, end_date=end_date,
            adjust="qfq",
        )
    return _do()


def _fetch_yfinance(symbol, start_date, end_date):
    """Yahoo Finance（国际线路，VPN 友好）"""
    import yfinance as yf
    suffix = ".SS" if symbol.startswith(("6", "5", "9")) else ".SZ"
    ticker_str = symbol + suffix
    sd = f"{start_date[:4]}-{start_date[4:6]}-{start_date[6:8]}"
    ed = f"{end_date[:4]}-{end_date[4:6]}-{end_date[6:8]}"
    _random_delay()
    @_retry(max_retries=3, base_delay=2.0)
    def _do():
        tk = yf.Ticker(ticker_str)
        df = tk.history(start=sd, end=ed)
        if df.empty:
            raise RuntimeError(f"Yahoo 无数据: {ticker_str}")
        df = df.reset_index()
        df = df.rename(columns={
            "Date": "date", "Open": "open", "High": "high",
            "Low": "low", "Close": "close", "Volume": "volume",
        })
        df["date"] = df["date"].dt.strftime("%Y%m%d")
        for c in ["open","high","low","close","volume"]:
            if c in df.columns:
                df[c] = pd.to_numeric(df[c], errors="coerce")
        return df
    return _do()


def _fetch_efinance(symbol, start_date, end_date):
    """efinance 源"""
    import efinance as ef
    _random_delay()
    @_retry(max_retries=2, base_delay=3.0)
    def _do():
        df = ef.stock.get_quote_history(symbol, beg=start_date, end=end_date)
        if df is None or df.empty:
            raise RuntimeError(f"efinance 无数据: {symbol}")
        df = df.rename(columns={
            "日期": "date", "开盘": "open", "最高": "high",
            "最低": "low", "收盘": "close", "成交量": "volume",
        })
        return df
    return _do()


def _normalize_df(df: pd.DataFrame) -> pd.DataFrame:
    """统一 DataFrame 为：日期 DatetimeIndex + 标准列名 open/high/low/close/volume"""
    # 找到日期列并设为索引
    date_col = None
    for c in df.columns:
        cl = str(c).lower()
        if cl == "date" or "日期" in str(c) or "time" in cl:
            date_col = c
            break
    if date_col:
        df[date_col] = pd.to_datetime(df[date_col])
        df = df.set_index(date_col)
    elif not isinstance(df.index, pd.DatetimeIndex):
        df.index = pd.to_datetime(df.index)

    # 统一列名
    col_map = {}
    for c in df.columns:
        cl = str(c).lower()
        if "open" in cl or "开盘" in str(c):   col_map[c] = "open"
        elif "high" in cl or "最高" in str(c): col_map[c] = "high"
        elif "low" in cl or "最低" in str(c):  col_map[c] = "low"
        elif "close" in cl or "收盘" in str(c): col_map[c] = "close"
        elif "volume" in cl or "成交" in str(c): col_map[c] = "volume"
    df = df.rename(columns=col_map)

    for col in ["open", "high", "low", "close", "volume"]:
        if col not in df.columns:
            df[col] = np.nan
        else:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    return df.sort_index()


def _download_with_fallback(symbol, start_date, end_date, adjust):
    """
    五级降级策略。按实测成功率排序：
    1. baostock ✅
    2. akshare 新浪 ✅
    3. akshare 东方财富
    4. efinance
    5. yfinance
    """
    sources = [
        ("baostock", lambda: _normalize_df(
            _fetch_baostock(symbol, start_date, end_date, adjust))),
        ("新浪",      lambda: _normalize_df(_rename_sina_columns(
            _fetch_sina(symbol, start_date, end_date)))),
        ("东方财富", lambda: _rename_columns(
            _fetch_eastmoney(symbol, start_date, end_date, adjust))),
        ("efinance", lambda: _normalize_df(
            _fetch_efinance(symbol, start_date, end_date))),
        ("yfinance", lambda: _normalize_df(
            _fetch_yfinance(symbol, start_date, end_date))),
    ]

    last_err = None
    for name, fn in sources:
        try:
            print(f"[下载] {name} {symbol} {start_date}→{end_date}")
            df = fn()
            if df is not None and len(df) > 0:
                return df, name
        except Exception as e:
            last_err = e
            print(f"[降级] {name} 失败: {e}")

    raise RuntimeError(f"全部 5 个数据源均失败 ({symbol}): {last_err}")


# ══════════════════════════════════════════════
# 主入口
# ══════════════════════════════════════════════

def fetch_stock_daily(
    symbol: str,
    start_date: str = "20200101",
    end_date: str = None,
    adjust: str = "qfq",
    use_cache: bool = True,
) -> pd.DataFrame:
    """
    获取单只A股日线行情。
    end_date=None 时自动取今天。
    """
    end_date   = _parse_date(end_date) if end_date else _today()
    start_date = _parse_date(start_date) if start_date else "20200101"
    start_date = _fix_start_date(symbol, start_date, end_date)

    cache_path = DATA_DIR / f"{symbol}_{adjust}.parquet"

    # ── 有缓存：增量更新 ──
    if use_cache and cache_path.exists():
        df = pd.read_parquet(cache_path)
        cached_end = df.index.max().strftime("%Y%m%d")
        if cached_end < end_date:
            print(f"[缓存] {symbol} 补充下载 {cached_end}→{end_date}")
            try:
                df_new, src = _download_with_fallback(symbol, cached_end, end_date, adjust)
                df = pd.concat([df, df_new])
                df = df[~df.index.duplicated(keep="last")].sort_index()
                df.to_parquet(cache_path)
                print(f"[更新] {symbol} 缓存已更新 (源:{src})")
            except Exception as e:
                print(f"[警告] 补充下载失败({e})，使用已有缓存")
        else:
            print(f"[缓存] {symbol} 共 {len(df)} 条")
        return df.loc[start_date:end_date]

    # ── 无缓存：全量下载 ──
    df, src = _download_with_fallback(symbol, start_date, end_date, adjust)
    df.to_parquet(cache_path)
    print(f"[保存] {cache_path} (源:{src})")
    return df.loc[start_date:end_date]


def fetch_index_daily(
    symbol: str = "000300",
    start_date: str = "20200101",
    end_date: str = None,
) -> pd.DataFrame:
    """获取指数日线，用于基准对比"""
    end_date   = end_date   or _today()
    start_date = start_date or "20200101"
    prefix = "sz" if symbol.startswith("3") else "sh"
    df = ak.stock_zh_index_daily(symbol=f"{prefix}{symbol}")
    df.columns = [c.lower() for c in df.columns]
    if "date" in df.columns:
        df["date"] = pd.to_datetime(df["date"])
        df = df.set_index("date")
    df = df.sort_index()
    return df.loc[start_date:end_date]


# ── 股票列表缓存 ──
STOCK_LIST_CACHE = DATA_DIR / "stock_list.json"


def _load_stock_list() -> list[dict]:
    """从 baostock 获取全部 A 股列表（带缓存）"""
    import baostock as bs
    import json

    # 读缓存
    if STOCK_LIST_CACHE.exists():
        try:
            data = json.loads(STOCK_LIST_CACHE.read_text(encoding="utf-8"))
            if len(data) > 4000:
                return data
        except Exception:
            pass

    print("[列表] 从 baostock 获取全部股票列表...")
    bs.login()
    try:
        rs = bs.query_stock_basic()
        rows = []
        while rs.next():
            rows.append(rs.get_row_data())
    finally:
        bs.logout()

    # 过滤：只要 A 股个股（排除指数、ETF、债券等）
    exclude = {"指数", "ETF", "债", "回购", "基金", "LOF", "申赎", "ST", "转"}
    stocks = []
    for r in rows:
        code = r[0]  # e.g. "sh.600519"
        name = r[1]
        # 只保留沪市深市个股代码
        parts = code.split(".")
        if len(parts) != 2:
            continue
        prefix, num = parts
        if prefix not in ("sh", "sz"):
            continue
        if len(num) != 6:
            continue
        # 深圳 000xxx/001xxx/002xxx/003xxx, 300xxx/301xxx, 创业板
        # 上海 600xxx/601xxx/603xxx/605xxx, 688xxx 科创板
        # 排除 000xxx 中的指数（000xxx 且 name 含指数）
        if num.startswith("000") or num.startswith("399"):
            if any(kw in name for kw in exclude):
                continue
        # 排除明显非个股
        if any(kw in name for kw in exclude):
            continue
        stocks.append({
            "code": num,
            "name": name,
        })

    # 去重 + 排序
    seen = set()
    uniq = []
    for s in stocks:
        key = s["code"]
        if key not in seen:
            seen.add(key)
            uniq.append(s)
    uniq.sort(key=lambda x: x["code"])

    print(f"[列表] 共 {len(uniq)} 只 A 股个股")
    STOCK_LIST_CACHE.write_text(json.dumps(uniq, ensure_ascii=False), encoding="utf-8")
    return uniq


def search_stocks(query: str, limit: int = 15) -> list[dict]:
    """搜索股票——代码或名称模糊匹配"""
    if not query.strip():
        return []
    q = query.strip().lower()
    stocks = _load_stock_list()
    results = []
    for s in stocks:
        if q in s["code"] or q in s["name"].lower():
            results.append(s)
            if len(results) >= limit:
                break
    return results


def fetch_stock_pool(symbols, start_date="20200101", end_date=None,
                     adjust="qfq", sleep_sec=0.3):
    end_date = end_date or _today()
    result = {}
    for i, sym in enumerate(symbols, 1):
        print(f"[{i}/{len(symbols)}] {sym}")
        try:
            result[sym] = fetch_stock_daily(sym, start_date, end_date, adjust)
        except Exception as e:
            print(f"  ✗ {e}")
        time.sleep(sleep_sec)
    return result
