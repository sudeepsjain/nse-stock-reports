"""
Trend-following analysis service.

Strategies (per ticker):
  SMA crossovers:  10/30, 30/100, 80/160
  EMA crossovers:  10/30, 30/100, 80/160
  Breakout:        30-day high/low

Portfolio level:
  - Equal-weight combo
  - Inverse-volatility-weighted combo
  - Sharpe ratio comparison across all strategies and tickers
  - Drawdown analysis
"""

from pathlib import Path

import numpy as np
import pandas as pd

from app.config import Config

TRADING_DAYS_PER_YEAR = 252

STRATEGY_COLS = [
    "ret_10_30", "ret_30_100", "ret_80_160",
    "ret_10_30e", "ret_30_100e", "ret_80_160e",
    "ret_brk30",
]

STRATEGY_LABELS = [
    "SMA 10/30", "SMA 30/100", "SMA 80/160",
    "EMA 10/30", "EMA 30/100", "EMA 80/160",
    "Breakout 30",
]

SMA_LABEL_TO_COL = {
    "SMA 10/30": "ret_10_30",
    "SMA 30/100": "ret_30_100",
    "SMA 80/160": "ret_80_160",
}


class TrendAnalysisService:
    """Runs trend-following backtests on historical price data."""

    def __init__(self, config: Config | None = None):
        self._config = config or Config.get()
        self._data_dir = self._config.historical_data_dir
        self._output_dir = self._config.trend_results_dir
        self._ticker_results: dict[str, pd.DataFrame] = {}

    # ------------------------------------------------------------------
    # Indicator helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _synthetic_price(pct_change: pd.Series, base: float = 100.0) -> pd.Series:
        return base * (1 + pct_change / 100).cumprod()

    @staticmethod
    def _sma(series: pd.Series, window: int) -> pd.Series:
        return series.rolling(window=window).mean()

    @staticmethod
    def _ema(series: pd.Series, span: int, multiplier: float | None = None) -> pd.Series:
        if multiplier is None:
            multiplier = 2.0 / (span + 1)
        return series.ewm(alpha=multiplier, adjust=False).mean()

    @staticmethod
    def _annualised_sharpe(returns: pd.Series) -> float:
        r = returns.dropna()
        if len(r) < 2 or r.std() == 0:
            return 0.0
        return float(np.sqrt(TRADING_DAYS_PER_YEAR) * r.mean() / r.std())

    @staticmethod
    def _drawdown_series(equity: pd.Series) -> pd.DataFrame:
        peak = equity.cummax()
        dd = equity - peak
        pct_dd = dd / peak
        return pd.DataFrame({
            "equity": equity, "peak": peak,
            "drawdown": dd, "pct_drawdown": pct_dd,
        })

    # ------------------------------------------------------------------
    # Per-ticker analysis
    # ------------------------------------------------------------------

    def analyse_ticker(self, df: pd.DataFrame) -> pd.DataFrame:
        """Compute all trend indicators and strategy returns for one ticker."""
        df = df.copy().sort_values("date").reset_index(drop=True)

        df["pct_change"] = df["close"].pct_change() * 100
        df.loc[0, "pct_change"] = 0.0
        df["syn"] = self._synthetic_price(df["pct_change"])

        df["ma10"]  = self._sma(df["syn"], 10)
        df["ma30"]  = self._sma(df["syn"], 30)
        df["ma80"]  = self._sma(df["syn"], 80)
        df["ma100"] = self._sma(df["syn"], 100)
        df["ma160"] = self._sma(df["syn"], 160)

        df["ema10"]  = self._ema(df["syn"], 10)
        df["ema30"]  = self._ema(df["syn"], 30)
        df["ema80"]  = self._ema(df["syn"], 80)
        df["ema100"] = self._ema(df["syn"], 100)
        df["ema160"] = self._ema(df["syn"], 160, multiplier=2.5 / 161)

        next_ret = df["pct_change"].shift(-1).fillna(0.0)

        # SMA crossover strategies
        df["ret_10_30"] = np.where(
            df["ma10"] > df["ma30"], next_ret,
            np.where(df["ma10"] < df["ma30"], -next_ret, 0.0),
        )
        df["ret_30_100"] = np.where(
            df["ma30"] > df["ma100"], next_ret,
            np.where(df["ma30"] < df["ma100"], -next_ret, 0.0),
        )
        df["ret_80_160"] = np.where(
            df["ma80"] > df["ma160"], next_ret,
            np.where(df["ma80"] < df["ma160"], -next_ret, 0.0),
        )

        # EMA crossover strategies
        df["ret_10_30e"] = np.where(
            df["ema10"] > df["ema30"], next_ret,
            np.where(df["ema10"] < df["ema30"], -next_ret, 0.0),
        )
        df["ret_30_100e"] = np.where(
            df["ema30"] > df["ema100"], next_ret,
            np.where(df["ema30"] < df["ema100"], -next_ret, 0.0),
        )
        df["ret_80_160e"] = np.where(
            df["ema80"] > df["ema160"], next_ret,
            np.where(df["ema80"] < df["ema160"], -next_ret, 0.0),
        )

        # 30-day breakout strategy
        hi30 = df["syn"].rolling(30).max()
        lo30 = df["syn"].rolling(30).min()

        action = np.where(
            df["syn"] > hi30.shift(1), 1,
            np.where(df["syn"] < lo30.shift(1), -1, 0),
        )
        position = pd.Series(action, index=df.index)
        for i in range(1, len(position)):
            if position.iloc[i] == 0:
                position.iloc[i] = position.iloc[i - 1]

        df["brk_position"] = position
        df["ret_brk30"] = position * next_ret

        return df

    # ------------------------------------------------------------------
    # Sharpe comparison
    # ------------------------------------------------------------------

    def _sharpe_table(self) -> pd.DataFrame:
        rows = []
        for ticker, df in self._ticker_results.items():
            row = {"Ticker": ticker}
            for col, label in zip(STRATEGY_COLS, STRATEGY_LABELS):
                row[label] = self._annualised_sharpe(df[col].dropna())
            rows.append(row)
        return pd.DataFrame(rows).set_index("Ticker")

    # ------------------------------------------------------------------
    # Portfolio combo
    # ------------------------------------------------------------------

    def _build_combo(self, strategy_map: dict[str, str]) -> pd.DataFrame:
        aligned = []
        tickers = list(strategy_map.keys())

        for t in tickers:
            s = self._ticker_results[t][["date", strategy_map[t]]].copy()
            s.columns = ["date", t]
            aligned.append(s.set_index("date"))

        combo = pd.concat(aligned, axis=1, join="inner")
        combo["eq_ret"] = combo[tickers].mean(axis=1)
        combo["eq_equity"] = 100 * (1 + combo["eq_ret"] / 100).cumprod()

        # Inverse-volatility weighting (20-day trailing vol)
        vols = combo[tickers].rolling(20).std()
        inv_vol = 1.0 / vols
        weights = inv_vol.div(inv_vol.sum(axis=1), axis=0).shift(1)

        combo["vol_wt_ret"] = (weights * combo[tickers]).sum(axis=1)
        combo["vol_wt_equity"] = 100 * (1 + combo["vol_wt_ret"] / 100).cumprod()

        for col, prefix in [("eq_equity", "eq"), ("vol_wt_equity", "vol")]:
            dd = self._drawdown_series(combo[col])
            combo[f"{prefix}_peak"] = dd["peak"]
            combo[f"{prefix}_dd"] = dd["drawdown"]
            combo[f"{prefix}_pct_dd"] = dd["pct_drawdown"]

        return combo

    # ------------------------------------------------------------------
    # Main run
    # ------------------------------------------------------------------

    def run(self, tickers: list[str]) -> dict[str, pd.DataFrame]:
        """Run the full trend analysis pipeline for the given tickers."""
        self._output_dir.mkdir(parents=True, exist_ok=True)
        self._ticker_results.clear()

        print("Analysing tickers ...\n")
        for ticker in tickers:
            symbol = ticker.split(":")[-1]
            csv_path = self._data_dir / f"{symbol}_day.csv"
            if not csv_path.exists():
                print(f"  {ticker}: CSV not found at {csv_path}, skipping")
                continue

            df = pd.read_csv(csv_path, parse_dates=["date"])
            result = self.analyse_ticker(df)
            self._ticker_results[ticker] = result

            out_path = self._output_dir / f"{symbol}_trend.csv"
            result.to_csv(out_path, index=False)
            print(f"  {ticker}: {len(result)} rows -> {out_path}")

        if not self._ticker_results:
            print("No ticker data found. Ensure historical_data/ has CSV files.")
            return self._ticker_results

        # Sharpe comparison
        sharpe = self._sharpe_table()
        sharpe.to_csv(self._output_dir / "sharpe_comparison.csv")

        print(f"\n{'=' * 90}")
        print("SHARPE RATIO COMPARISON (annualised)")
        print("=" * 90)
        print(sharpe.to_string(float_format="{:.3f}".format))

        best = sharpe.stack()
        best_idx = best.idxmax()
        print(f"\nBest overall: {best_idx[0]} / {best_idx[1]}  ->  Sharpe = {best.max():.3f}")

        # Combo portfolio using best SMA strategy per ticker
        best_sma_col = sharpe[["SMA 10/30", "SMA 30/100", "SMA 80/160"]].idxmax(axis=1)
        strategy_map = {
            t: SMA_LABEL_TO_COL[best_sma_col[t]] for t in self._ticker_results
        }

        combo = self._build_combo(strategy_map)
        combo.to_csv(self._output_dir / "combo_portfolio.csv")

        eq_sharpe = self._annualised_sharpe(combo["eq_ret"])
        vol_sharpe = self._annualised_sharpe(combo["vol_wt_ret"].dropna())
        eq_max_dd = combo["eq_pct_dd"].min() * 100
        vol_max_dd = combo["vol_pct_dd"].dropna().min() * 100

        print(f"\n{'=' * 90}")
        print("COMBO PORTFOLIO (best SMA strategy per ticker)")
        print("=" * 90)
        print(f"  Strategy allocation: {strategy_map}")
        print(f"  Equal-weight Sharpe:   {eq_sharpe:.3f}   |  Max Drawdown: {eq_max_dd:.2f}%")
        print(f"  Vol-weighted Sharpe:   {vol_sharpe:.3f}   |  Max Drawdown: {vol_max_dd:.2f}%")

        self._export_excel(sharpe, combo)

        return self._ticker_results

    def _export_excel(self, sharpe: pd.DataFrame, combo: pd.DataFrame) -> None:
        try:
            excel_path = self._output_dir / "trend_analysis.xlsx"
            with pd.ExcelWriter(excel_path, engine="openpyxl") as writer:
                sharpe.to_excel(writer, sheet_name="sharpe_comparison")
                combo.to_excel(writer, sheet_name="combo_portfolio")
                for ticker, df in self._ticker_results.items():
                    sheet = ticker.split(":")[-1][:31]
                    df.to_excel(writer, sheet_name=sheet, index=False)
            print(f"\n  Excel workbook saved to {excel_path}")
        except Exception as e:
            print(f"\n  (Excel export skipped: {e})")
