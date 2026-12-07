"""Settings for the Kakao login module.

Non-secret values come from auth_config.json next to this file.
Secrets come from environment variables only and are read on every call
(so tests and the launcher can change them without re-importing).
"""
import json
import os
from dataclasses import dataclass
from typing import Optional

_CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "auth_config.json")

ENV_REST_API_KEY = "KAKAO_REST_API_KEY"
ENV_CLIENT_SECRET = "KAKAO_CLIENT_SECRET"
ENV_REDIRECT_URI = "KAKAO_REDIRECT_URI"
ENV_SESSION_SECRET = "HOMEFARM_SESSION_SECRET"
REQUIRED_ENV = (ENV_REST_API_KEY, ENV_CLIENT_SECRET, ENV_REDIRECT_URI, ENV_SESSION_SECRET)


def load_config() -> dict:
    with open(_CONFIG_PATH, encoding="utf-8") as f:
        cfg = json.load(f)
    for path_key in ("after_login_path", "login_page_path"):
        if not is_local_path(cfg[path_key]):
            raise ValueError(f"auth_config.json: {path_key} must be a path inside the app")
    return cfg


def is_local_path(p: str) -> bool:
    """True only for absolute paths inside this app ("/x"), never "//host" or "/\\host"."""
    return isinstance(p, str) and p.startswith("/") and not p.startswith("//") and "\\" not in p


@dataclass(frozen=True)
class Secrets:
    rest_api_key: str
    client_secret: str
    redirect_uri: str
    session_secret: str


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def missing_env() -> list:
    """Names of required environment variables that are not set (names only, never values)."""
    return [n for n in REQUIRED_ENV if not _env(n)]


def get_secrets() -> Optional[Secrets]:
    if missing_env():
        return None
    return Secrets(_env(ENV_REST_API_KEY), _env(ENV_CLIENT_SECRET),
                   _env(ENV_REDIRECT_URI), _env(ENV_SESSION_SECRET))


def session_secret() -> str:
    return _env(ENV_SESSION_SECRET)


def db_path(cfg: dict) -> str:
    """Same setting the app uses for its SQLite file (D6): FARM_DB, else the D default."""
    return os.environ.get(cfg["db_env_var"], "").strip() or cfg["db_path_default"]
