# A股量化回测系统 v3.0

基于 **Flask + ECharts** 的 A 股量化策略回测可视化系统。输入股票代码或名称，选择策略，一键回测，所有图表通过浏览器交互。

## 架构

```
浏览器 (ECharts) ←→ Flask API ←→ backtrader 回测引擎
                         ↓
              akshare / baostock / yfinance
                     (5 级数据源降级)
```

- **前端**: 原生 HTML + ECharts 5.x，Canvas 渲染，无框架依赖
- **后端**: Flask，单文件 API，JSON 数据交换
- **回测引擎**: backtrader，10 个内置策略
- **数据源**: baostock → 新浪 → 东方财富 → efinance → yfinance，自动降级

## 功能

- **股票搜索**: 代码/名称模糊搜索，下拉联想（5247 只 A 股）
- **日期自动修正**: 起始日期早于上市日 → 自动调整到上市日
- **10 个策略**: 双均线、MACD、RSI、布林带、KDJ、唐奇安通道、ATR 跟踪止损等
- **K 线图**: 带均线叠加、买卖点标记（可开关）
- **副图指标**: MACD / RSI / KDJ / 布林带 %B 实时切换
- **净值曲线**: 叠加回撤面积图
- **绩效面板**: 期末资金、总收益、年化收益、夏普比率、最大回撤、SQN、胜率、盈亏比
- **月度收益分布**: 柱状图
- **图表联动**: 缩放/平移同步
- **图表显隐**: 自由组合显示 K 线/成交量/副图/净值
- **请求限流**: API 冷却 + 前端按钮倒计时，防止数据源封 IP

## 快速开始

### 环境

- Python 3.9+
- Windows / macOS / Linux

### 安装

```bash
pip install flask akshare backtrader baostock yfinance efinance pandas numpy matplotlib
```

### 启动

```bash
# 方式 1：双击
启动.bat

# 方式 2：终端
python server.py
```

浏览器自动打开 `http://127.0.0.1:5000`。

## 使用流程

1. 顶栏搜索框输入股票代码或名称，下拉选择
2. 设置起始日期、结束日期（或"今天"）、初始资金
3. 下拉选择策略
4. 勾选「买卖点」开关
5. 点击「运行回测」
6. 左侧图表鼠标滚轮缩放，拖拽平移
7. 右侧切换副图指标、显隐图表

## 文件结构

```
量化1/
├── server.py           # Flask API 服务
├── templates/
│   └── index.html      # ECharts 前端 (单页面)
├── data_fetcher.py     # 数据获取 (5 源降级 + 缓存)
├── indicators.py       # 技术指标计算 (20+ 指标)
├── backtest_engine.py  # backtrader 回测封装
├── strategies.py       # 10 个交易策略
├── 启动.bat            # 一键启动脚本
├── data/               # 数据缓存目录
│   ├── *.parquet       # 股票日线缓存
│   └── stock_list.json # 股票列表缓存 (5247 只)
└── README.md
```

## 内置策略

| 策略 | 类型 | 核心逻辑 |
|------|------|----------|
| 双均线 SMA | 趋势 | 快慢 SMA 金叉/死叉 |
| 双均线 EMA | 趋势 | 快慢 EMA 金叉/死叉 |
| MACD | 趋势 | 零轴上金叉买，零轴下死叉卖 |
| RSI 均值回归 | 反转 | RSI < 30 买，> 70 卖 |
| 布林带 | 反转 | 触下轨买，触上轨卖 |
| KDJ | 反转 | 低位金叉买，高位死叉卖 |
| 唐奇安通道突破 | 突破 | N 日高点突破买，M 日低点跌破卖 |
| ATR 跟踪止损 | 趋势 | 均线上买入 + ATR 动态止损 |
| 量价共振 | 量价 | 价格突破均线 + 成交量放大 |
| MACD+RSI 双确认 | 复合 | MACD 金叉 + RSI 适中才买入 |

## 技术指标

- **趋势**: SMA, EMA, MACD, 布林带, SuperTrend
- **动量**: RSI, KDJ, CCI, Williams %R, ROC, StochRSI
- **波动率**: ATR, 历史波动率, Donchian Channel
- **成交量**: OBV, 量比 VR, MFI

## 数据源降级顺序

```
① baostock  (证券宝，独立服务器)
② 新浪      (finance.sina.com.cn)
③ 东方财富  (push2his.eastmoney.com)
④ efinance  (东方财富镜像)
⑤ yfinance  (Yahoo Finance，VPN 友好)
```

优先使用已验证可通的源。单个股票下载成功后缓存为 Parquet 文件，后续秒出。

## 性能

- ECharts Canvas 渲染，数万数据点无卡顿
- 图表显隐通过 DOM 切换，不重建画布
- 数据缓存为 Parquet，再次查询免网络请求
- 股票列表一次性缓存，搜索本地完成
- API 响应压缩，典型回测数据 < 2MB

## 关于 v2.x (matplotlib)

旧版基于 matplotlib 的 GUI 程序已删除。matplotlib 循环创建数千个独立 artist 对象导致严重卡顿，且 GUI 交互受限。Web 架构从根本上解决了这些问题。
