"""Service for fetching historical OHLC data via Kite Connect."""

import time
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
from kiteconnect import KiteConnect

from app.config import Config


class HistoricalDataService:
    """Fetches and persists historical price data from Zerodha Kite."""

    def __init__(self, kite: KiteConnect, config: Config | None = None):
        self._kite = kite
        self._config = config or Config.get()
        self._output_dir = self._config.historical_data_dir

    def resolve_instrument_tokens(
        self, tickers: list[str], batch_size: int = 20
    ) -> dict[str, int]:
        token_map: dict[str, int] = {}
        for i in range(0, len(tickers), batch_size):
            batch = tickers[i : i + batch_size]
            ltp_data = self._kite.ltp(batch)
            for ticker, info in ltp_data.items():
                token_map[ticker] = info["instrument_token"]
        return token_map

    def fetch_one(
        self,
        instrument_token: int,
        from_date: datetime,
        to_date: datetime,
        interval: str = "day",
    ) -> pd.DataFrame:
        records = self._kite.historical_data(
            instrument_token, from_date, to_date, interval
        )
        df = pd.DataFrame(records)
        if not df.empty:
            df["date"] = pd.to_datetime(df["date"]).dt.tz_localize(None)
        return df

    def fetch_all(
        self,
        tickers: list[str],
        from_date: str | datetime | None = None,
        to_date: str | datetime | None = None,
        interval: str = "day",
    ) -> dict[str, pd.DataFrame]:
        self._output_dir.mkdir(parents=True, exist_ok=True)

        to_date = self._parse_date(to_date) or datetime.now()
        from_date = self._parse_date(from_date) or (to_date - timedelta(days=5 * 365))

        print(f"Fetching {interval} data from {from_date.date()} to {to_date.date()}\n")

        token_map = self.resolve_instrument_tokens(tickers)
        all_data: dict[str, pd.DataFrame] = {}

        for ticker, token in token_map.items():
            symbol = ticker.split(":")[-1]
            print(f"  {ticker} (token {token}) ... ", end="", flush=True)

            df = self.fetch_one(token, from_date, to_date, interval)
            csv_path = self._output_dir / f"{symbol}_{interval}.csv"
            df.to_csv(csv_path, index=False)
            all_data[ticker] = df

            print(f"{len(df)} candles -> {csv_path}")
            time.sleep(0.35)

        return all_data

    def print_summary(self, all_data: dict[str, pd.DataFrame]) -> None:
        print(f"\n{'Ticker':<20} {'Candles':>8} {'From':>12} {'To':>12} {'Last Close':>12}")
        print("-" * 66)
        for ticker, df in all_data.items():
            if df.empty:
                print(f"{ticker:<20} {'no data':>8}")
                continue
            print(
                f"{ticker:<20} "
                f"{len(df):>8} "
                f"{df['date'].iloc[0].strftime('%Y-%m-%d'):>12} "
                f"{df['date'].iloc[-1].strftime('%Y-%m-%d'):>12} "
                f"{df['close'].iloc[-1]:>12.2f}"
            )

    @staticmethod
    def _parse_date(value: str | datetime | None) -> datetime | None:
        if value is None:
            return None
        if isinstance(value, datetime):
            return value
        return datetime.strptime(value, "%Y-%m-%d")
