"""Market Pulse screen. Runs in GitHub Actions, writes data/screen.json.

Same measures and timing rules as the market-pulse skill (v4):
completed daily closes only, SMA20/50/150, 150-day slope over 20 sessions,
RSI(14) Wilder, CCI(20), reclaim of the 150-day, 3-month strength vs SPY.
The skill adds estimates, valuation and news on top of this.
"""
import json, math
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf

U = json.load(open("universe.json"))
NY, TLV = ZoneInfo("America/New_York"), ZoneInfo("Asia/Jerusalem")


def completed(df: pd.DataFrame, sym: str) -> pd.DataFrame:
    """Drop today's bar while that market is still open."""
    df = df.dropna(subset=["Close"])
    if df.empty:
        return df
    now = datetime.now(timezone.utc)
    tz, close_hm = (TLV, (17, 30)) if sym.endswith(".TA") else (NY, (16, 15))
    local = now.astimezone(tz)
    last = df.index[-1].date()
    if last == local.date() and (local.hour, local.minute) < close_hm:
        df = df.iloc[:-1]
    return df


def rsi(c: pd.Series, n=14) -> pd.Series:
    d = c.diff()
    g = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    l = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + g / l)


def cci(h, l, c, n=20) -> pd.Series:
    tp = (h + l + c) / 3
    m = tp.rolling(n).mean()
    md = tp.rolling(n).apply(lambda x: abs(x - x.mean()).mean(), raw=True)
    return (tp - m) / (0.015 * md)


r2 = lambda x: None if x is None or (isinstance(x, float) and math.isnan(x)) else round(float(x), 2)


def verdict(sym, row):
    """Technical verdict before estimates/valuation (the skill applies those)."""
    tol = 8 if sym in U["high_vol"] else 5
    trend = row["slope_150"] >= -0.3 and row["vs_150"] >= -tol
    reclaim_ok = row["reclaim"] and row["s20"] > row["s50"]
    if row["off_high"] > -3 and row["rsi"] >= 65:
        return "at_peak"
    if trend and row["rsi"] <= 40 and row["off_high"] <= -3:
        return "buy" if sym in U["broad_tolerance"] else "buy_small"
    if reclaim_ok:
        return "buy_small"
    if row["vs_150"] < 0 and row["slope_150"] <= -0.3:
        return "avoid"
    if row["reclaim"]:
        return "near"
    return "watch"


def measure(sym, df, spy):
    c, h, l, v = df["Close"], df["High"], df["Low"], df["Volume"].fillna(0)
    if len(c) < 260:
        return None
    s20, s50, s150 = c.rolling(20).mean(), c.rolling(50).mean(), c.rolling(150).mean()
    rs, cc = rsi(c), cci(h, l, c)
    i = len(c) - 1
    reclaim = any(c.iloc[i - k] > s150.iloc[i - k] and c.iloc[i - k - 1] <= s150.iloc[i - k - 1] for k in range(10)) and c.iloc[i] > s150.iloc[i]
    hi = h.iloc[-252:].max()
    row = dict(
        symbol=sym, bar_date=str(c.index[-1].date()), px=r2(c.iloc[i]),
        chg_1d=r2((c.iloc[i] / c.iloc[i - 1] - 1) * 100), chg_5d=r2((c.iloc[i] / c.iloc[i - 5] - 1) * 100),
        off_high=r2((c.iloc[i] / hi - 1) * 100), vs_150=r2((c.iloc[i] / s150.iloc[i] - 1) * 100),
        slope_150=r2((s150.iloc[i] / s150.iloc[i - 20] - 1) * 100),
        s20=r2(s20.iloc[i]), s50=r2(s50.iloc[i]), s150=r2(s150.iloc[i]),
        rsi=r2(rs.iloc[i]), cci=round(float(cc.iloc[i])) if not math.isnan(cc.iloc[i]) else None,
        cci_max10=round(float(cc.iloc[-10:].max())) if not cc.iloc[-10:].isna().all() else None,
        reclaim=bool(reclaim),
        dollar_vol_m=r2((v.iloc[-60:] * c.iloc[-60:]).mean() / 1e6),
        bars=int(len(c)),
    )
    if spy is not None:
        sp = spy.reindex(c.index).ffill()
        row["rs3_vs_spy"] = r2(((c.iloc[i] / c.iloc[i - 63]) / (sp.iloc[i] / sp.iloc[i - 63]) - 1) * 100)
    row["verdict_tech"] = verdict(sym, row)
    return row


def main():
    groups = [g for g in U if g not in ("_note", "broad_tolerance", "high_vol")]
    syms = sorted({s for g in groups for s in U[g]})
    raw = yf.download(syms, period="2y", interval="1d", group_by="ticker", auto_adjust=False, progress=False, threads=True)
    frames = {s: completed(raw[s].copy(), s) for s in syms if s in raw.columns.get_level_values(0)}
    spy = frames["SPY"]["Close"] if "SPY" in frames else None
    out, missing = {}, []
    for g in groups:
        rows = []
        for s in U[g]:
            df = frames.get(s)
            try:
                if g == "macro":
                    c = df["Close"]
                    s150 = c.rolling(150).mean()
                    rows.append(dict(symbol=s, bar_date=str(c.index[-1].date()), px=r2(c.iloc[-1]), prev=r2(c.iloc[-2]),
                                     month=[r2(x) for x in c.iloc[-22:]], s150=r2(s150.iloc[-1]),
                                     hi52=r2(c.iloc[-252:].max()), lo52=r2(c.iloc[-252:].min())))
                    continue
                row = measure(s, df, spy)
            except Exception as e:  # noqa: BLE001
                row = None
            if row is None:
                missing.append(s)
            else:
                row["group"] = g
                rows.append(row)
        out[g] = rows
    now = datetime.now(timezone.utc)
    res = dict(version="4.0", as_of_utc=now.isoformat(timespec="seconds"),
               as_of_new_york=now.astimezone(NY).isoformat(timespec="minutes"),
               source="Yahoo Finance via yfinance, completed daily closes", missing=missing, groups=out)
    json.dump(res, open("data/screen.json", "w"), indent=1, ensure_ascii=False)
    print(sum(len(v) for v in out.values()), "rows,", len(missing), "missing:", missing)


if __name__ == "__main__":
    main()
