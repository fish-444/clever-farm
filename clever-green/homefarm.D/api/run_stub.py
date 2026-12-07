"""Start the scan stub on 127.0.0.1 for local development.

    python api/run_stub.py            (from homefarm.D; uses the analysis venv's FastAPI + uvicorn)

Settings: the Supabase project URL and publishable key are read from ``web/.env.local`` (both are publishable
values) unless SUPABASE_URL / SUPABASE_PUBLISHABLE_KEY are already in the environment. The port comes from
NEXT_PUBLIC_ANALYSIS_URL in the same file (default 8457). Allowed browser origins: CG_ALLOWED_ORIGINS
(default http://localhost:3000). The server binds to 127.0.0.1 only.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

DEFAULT_PORT = 8457
DEFAULT_ORIGINS = "http://localhost:3000"


def read_env_file(path: Path) -> dict:
    values = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip()
    return values


def main() -> None:
    import uvicorn

    from api.scan_stub import build_app
    from api.supabase_auth import AuthSettings

    web_env = read_env_file(ROOT / "web" / ".env.local")
    os.environ.setdefault("SUPABASE_URL", web_env.get("NEXT_PUBLIC_SUPABASE_URL", ""))
    os.environ.setdefault("SUPABASE_PUBLISHABLE_KEY", web_env.get("NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY", ""))
    os.environ.setdefault("CG_ALLOWED_ORIGINS", DEFAULT_ORIGINS)
    settings = AuthSettings.from_env()
    if not settings.configured:
        raise SystemExit("SUPABASE_URL / SUPABASE_PUBLISHABLE_KEY are missing (web/.env.local or environment).")
    port = urlparse(web_env.get("NEXT_PUBLIC_ANALYSIS_URL", "")).port or DEFAULT_PORT
    uvicorn.run(build_app(settings), host="127.0.0.1", port=port, log_level="info")


if __name__ == "__main__":
    main()
