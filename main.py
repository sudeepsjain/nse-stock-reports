"""
Zirodha — Unified entry point.

Reads the securities list once and runs all pipelines:
  1. Authenticate with Kite
  2. Fetch historical OHLC data
  3. Fetch financial results from NSE
  4. Run trend-following analysis
"""

import argparse

from app.config import Config
from app.models.securities import SecuritiesList
from app.utils.kite_auth import KiteAuth
from app.services.historical_data import HistoricalDataService
from app.services.financials import FinancialsService
from app.services.trend_analysis import TrendAnalysisService


def main() -> None:
    args = _parse_args()
    config = Config.get()

    securities = SecuritiesList()
    tickers = securities.tickers
    print(f"Loaded {securities}\n")

    if args.step in ("all", "historical"):
        config.validate()
        auth = KiteAuth(config)
        kite = auth.get_authenticated_kite()

        svc = HistoricalDataService(kite, config)
        all_data = svc.fetch_all(tickers, from_date=args.from_date)
        svc.print_summary(all_data)

    if args.step in ("all", "financials"):
        svc = FinancialsService(config)
        svc.run(tickers)

    if args.step in ("all", "trend"):
        svc = TrendAnalysisService(config)
        svc.run(tickers)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Zirodha analysis pipeline")
    parser.add_argument(
        "--step",
        choices=["all", "historical", "financials", "trend"],
        default="all",
        help="Which pipeline step to run (default: all)",
    )
    parser.add_argument(
        "--from-date",
        default="2021-01-01",
        help="Start date for historical data (YYYY-MM-DD, default: 2021-01-01)",
    )
    return parser.parse_args()


if __name__ == "__main__":
    main()
