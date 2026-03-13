import os
from pathlib import Path
from dotenv import load_dotenv


class Config:
    """Central configuration loaded from .env at project root."""

    _instance: "Config | None" = None

    def __init__(self, env_path: str | Path | None = None):
        if env_path is None:
            env_path = Path(__file__).resolve().parent.parent / ".env"
        load_dotenv(env_path)

        self.api_key: str = os.getenv("KITE_API_KEY", "")
        self.api_secret: str = os.getenv("KITE_API_SECRET", "")

        project_root = Path(__file__).resolve().parent.parent
        self.access_token_file: Path = project_root / ".access_token"
        self.securities_csv_dir: Path = project_root
        self.historical_data_dir: Path = project_root / "historical_data"
        self.financial_results_dir: Path = project_root / "financial_results"
        self.trend_results_dir: Path = project_root / "trend_results"

    @classmethod
    def get(cls, env_path: str | Path | None = None) -> "Config":
        """Return a singleton Config instance."""
        if cls._instance is None:
            cls._instance = cls(env_path)
        return cls._instance

    def validate(self) -> None:
        missing = []
        if not self.api_key:
            missing.append("KITE_API_KEY")
        if not self.api_secret:
            missing.append("KITE_API_SECRET")
        if missing:
            raise EnvironmentError(
                f"Missing environment variables: {', '.join(missing)}. "
                "Check your .env file."
            )
