"""Service for fetching quarterly/annual financial results from NSE India."""

import json
import time
from pathlib import Path

import cloudscraper
import pandas as pd

from app.config import Config

NSE_BASE = "https://www.nseindia.com"
RESULTS_API = f"{NSE_BASE}/api/results-comparision"
MAX_RETRIES = 3
REQUEST_DELAY = 1.5

FIELD_MAP = {
    "re_from_dt": "from_date",
    "re_to_dt": "to_date",
    "re_create_dt": "filing_date",
    "re_res_type": "result_type",
    "re_net_sale": "revenue",
    "re_total_inc": "total_income",
    "re_oth_inc_new": "other_income",
    "re_oth_tot_exp": "total_expenses",
    "re_rawmat_consump": "raw_material_cost",
    "re_pur_trd_goods": "purchase_traded_goods",
    "re_staff_cost": "employee_cost",
    "re_depr_und_exp": "depreciation",
    "re_oth_exp": "other_expenses",
    "re_pro_loss_bef_tax": "profit_before_tax",
    "re_tax": "tax_expense",
    "re_curr_tax": "current_tax",
    "re_deff_tax": "deferred_tax",
    "re_net_profit": "net_profit",
    "re_con_pro_loss": "consolidated_profit",
    "re_basic_eps_for_cont_dic_opr": "basic_eps",
    "re_dilut_eps_for_cont_dic_opr": "diluted_eps",
    "re_pdup": "paid_up_capital",
    "re_face_val": "face_value",
    "re_debt_eqt_rat": "debt_equity_ratio",
    "re_int_ser_cov": "interest_service_coverage",
    "re_debt_ser_cov": "debt_service_coverage",
    "re_int_new": "interest_expense",
}


class NSESession:
    """HTTP session that handles NSE's anti-bot protection via cloudscraper."""

    def __init__(self):
        self._scraper = cloudscraper.create_scraper()
        self._warm_up()

    def _warm_up(self) -> None:
        print("Initializing NSE session ...")
        self._scraper.get(NSE_BASE, timeout=15)
        print("  Session ready.\n")

    def get_json(self, url: str, params: dict | None = None) -> dict | None:
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                resp = self._scraper.get(url, params=params, timeout=15)
                if resp.status_code in (401, 403):
                    self._warm_up()
                    continue
                resp.raise_for_status()
                return resp.json()
            except Exception as e:
                if attempt == MAX_RETRIES:
                    print(f"    FAILED: {e}")
                    return None
                time.sleep(2 * attempt)
                self._warm_up()
        return None


class FinancialsService:
    """Fetches and persists financial results from NSE for a list of securities."""

    def __init__(self, config: Config | None = None):
        self._config = config or Config.get()
        self._output_dir = self._config.financial_results_dir
        self._nse: NSESession | None = None

    def _get_session(self) -> NSESession:
        if self._nse is None:
            self._nse = NSESession()
        return self._nse

    @staticmethod
    def _parse_results(raw: dict, symbol: str) -> pd.DataFrame:
        records = raw.get("resCmpData", [])
        if not records:
            return pd.DataFrame()

        df = pd.DataFrame(records)
        rename = {k: v for k, v in FIELD_MAP.items() if k in df.columns}
        df = df.rename(columns=rename)

        keep = [v for v in FIELD_MAP.values() if v in df.columns]
        df = df[keep].copy()
        df.insert(0, "symbol", symbol)

        non_text = {"symbol", "from_date", "to_date", "filing_date", "result_type"}
        for col in df.columns:
            if col not in non_text:
                df[col] = pd.to_numeric(df[col], errors="coerce")

        return df

    def run(self, tickers: list[str]) -> dict[str, pd.DataFrame]:
        """Fetch financial results for all given tickers and save to disk."""
        self._output_dir.mkdir(parents=True, exist_ok=True)
        nse = self._get_session()
        symbols = [t.split(":")[-1] for t in tickers]

        all_frames: dict[str, pd.DataFrame] = {}
        print(f"Fetching financial results for {len(symbols)} companies ...\n")

        for i, symbol in enumerate(symbols, 1):
            print(f"  [{i:2d}/{len(symbols)}] {symbol:<15s} ... ", end="", flush=True)

            raw = nse.get_json(RESULTS_API, params={"symbol": symbol})
            if raw is None:
                print("no data")
                time.sleep(REQUEST_DELAY)
                continue

            df = self._parse_results(raw, symbol)
            if df.empty:
                json_path = self._output_dir / f"{symbol}_raw.json"
                json_path.write_text(json.dumps(raw, indent=2))
                print(f"unexpected format (raw -> {json_path})")
            else:
                csv_path = self._output_dir / f"{symbol}_financials.csv"
                df.to_csv(csv_path, index=False)
                all_frames[symbol] = df
                quarters = df["to_date"].tolist()
                print(f"{len(df)} quarters  [{quarters[-1]} -> {quarters[0]}]")

            time.sleep(REQUEST_DELAY)

        if all_frames:
            self._save_combined(all_frames)

        print(f"\nDone. {len(all_frames)}/{len(symbols)} companies fetched.")
        return all_frames

    def _save_combined(self, all_frames: dict[str, pd.DataFrame]) -> None:
        combined = pd.concat(all_frames.values(), ignore_index=True)
        combined.to_csv(self._output_dir / "all_financials.csv", index=False)

        combined["_to_dt"] = pd.to_datetime(
            combined["to_date"], format="%d-%b-%Y", errors="coerce"
        )
        latest = (
            combined.sort_values("_to_dt", ascending=False)
            .groupby("symbol")
            .first()
            .reset_index()
        )
        combined = combined.drop(columns=["_to_dt"])

        summary_cols = ["symbol", "to_date", "revenue", "net_profit", "basic_eps", "diluted_eps"]
        summary = latest[[c for c in summary_cols if c in latest.columns]]

        print(f"\n{'=' * 70}")
        print("LATEST QUARTER SNAPSHOT")
        print("=" * 70)
        print(summary.to_string(index=False))

        try:
            excel_path = self._output_dir / "financial_results.xlsx"
            with pd.ExcelWriter(excel_path, engine="openpyxl") as writer:
                summary.to_excel(writer, sheet_name="summary", index=False)
                combined.to_excel(writer, sheet_name="all_quarters", index=False)
                for symbol, df in all_frames.items():
                    df.to_excel(writer, sheet_name=symbol[:31], index=False)
            print(f"\n  Excel workbook -> {excel_path}")
        except Exception as e:
            print(f"\n  (Excel export skipped: {e})")
