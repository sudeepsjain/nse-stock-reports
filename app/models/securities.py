import glob
from pathlib import Path

import pandas as pd

from app.config import Config


class SecuritiesList:
    """Loads and manages the list of securities from a NIFTY 50 CSV."""

    CSV_PATTERN = "NIFTY50_Securities_*.csv"

    def __init__(self, csv_path: str | Path | None = None, exchange: str = "NSE"):
        self._config = Config.get()
        self._exchange = exchange
        self._csv_path = self._resolve_csv(csv_path)
        self._df: pd.DataFrame = pd.read_csv(self._csv_path)

    def _resolve_csv(self, csv_path: str | Path | None) -> Path:
        if csv_path is not None:
            return Path(csv_path)

        search_dir = self._config.securities_csv_dir
        matches = sorted(glob.glob(str(search_dir / self.CSV_PATTERN)))
        if not matches:
            raise FileNotFoundError(
                f"No file matching {self.CSV_PATTERN} found in {search_dir}. "
                "Pass csv_path explicitly."
            )
        return Path(matches[-1])

    @property
    def symbols(self) -> list[str]:
        """Raw symbol names, e.g. ['RELIANCE', 'INFY', ...]."""
        return self._df["SYMBOL"].tolist()

    @property
    def tickers(self) -> list[str]:
        """Fully qualified tickers, e.g. ['NSE:RELIANCE', 'NSE:INFY', ...]."""
        return [f"{self._exchange}:{s}" for s in self.symbols]

    @property
    def dataframe(self) -> pd.DataFrame:
        return self._df.copy()

    def __len__(self) -> int:
        return len(self._df)

    def __repr__(self) -> str:
        return f"SecuritiesList({len(self)} securities from {self._csv_path.name})"
