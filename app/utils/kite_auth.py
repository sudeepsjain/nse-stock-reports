from kiteconnect import KiteConnect

from app.config import Config


class KiteAuth:
    """Handles Zerodha Kite authentication: login URL, token generation, and session loading."""

    def __init__(self, config: Config | None = None):
        self._config = config or Config.get()
        self._config.validate()
        self._kite: KiteConnect | None = None

    @property
    def kite(self) -> KiteConnect:
        if self._kite is None:
            self._kite = KiteConnect(api_key=self._config.api_key)
        return self._kite

    @property
    def login_url(self) -> str:
        return self.kite.login_url()

    def _save_token(self, token: str) -> None:
        self._config.access_token_file.write_text(token)

    def _load_token(self) -> str | None:
        path = self._config.access_token_file
        if path.exists():
            token = path.read_text().strip()
            return token if token else None
        return None

    def generate_access_token(self, request_token: str) -> str:
        data = self.kite.generate_session(
            request_token, api_secret=self._config.api_secret
        )
        token = data["access_token"]
        self._save_token(token)
        print(f"Access token saved to {self._config.access_token_file}")
        return token

    def get_authenticated_kite(self) -> KiteConnect:
        """Return a KiteConnect instance with a valid access token.

        Loads a stored token if available; otherwise, triggers the
        interactive login flow.
        """
        token = self._load_token()
        if token:
            self.kite.set_access_token(token)
            return self.kite

        print("Open this URL in your browser to log in:")
        print(self.login_url)
        request_token = input(
            "\nPaste the request_token from the redirect URL: "
        ).strip()
        self.generate_access_token(request_token)
        return self.kite
