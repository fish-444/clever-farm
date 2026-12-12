"""Start the shelf-scan server on 127.0.0.1 for local development.

    python api/run_server.py      (from homefarm.D, with the analysis venv)

It also answers POST /v1/measure (one plant photo -> per-plant values, R1 WP1) with the shared homefarm.C code
(HOMEFARM_C_PATH, default ../homefarm.C). ``CG_RELEASE`` = full (default) | registration (no /v1/measure; shapes stay). ``SCAN_FINDER`` = plant_finder (default, D116) |
v14, ``SCAN_LEAF_COUNT`` = on | off (default: on for full, off for registration, D120). ``CG_SHAPES_PRELOAD`` = off | background | block. ``CG_SCAN_ENGINE`` chooses the engine: ``real`` (default, the models above from ``CG_MODELS_DIR``) or ``stub``
(the test answer of api/scan_stub.py). If the real models are missing the server still starts, prints why, reports
it in ``/health`` and answers scans with 503: it never falls back to fake answers.
Other settings as in api/run_stub.py (web/.env.local for the Supabase URL / publishable key and the port,
CG_ALLOWED_ORIGINS for CORS). Requests, tokens and photos are not logged (uvicorn access log is off).
"""

from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from api.run_stub import DEFAULT_ORIGINS, DEFAULT_PORT, read_env_file  # noqa: E402


def real_app(settings):
    """The real engine app for CG_RELEASE / SCAN_FINDER / SCAN_LEAF_COUNT / CG_MODELS_DIR (no server started)."""
    from api.scan_engine import RELEASES, build_app, load_engine
    from api.shape_route import Shapes

    release = os.environ.get("CG_RELEASE", "full")
    if release not in RELEASES:
        raise SystemExit(f"CG_RELEASE must be one of {RELEASES}, not {release!r}")
    finder = os.environ.get("SCAN_FINDER", "plant_finder")
    # D120: the registration release does not count leaves unless asked (the leaf model is Alocasia-only)
    leaf_count = os.environ.get("SCAN_LEAF_COUNT", "on" if release == "full" else "off") != "off"
    engine, error, seconds = load_engine(os.environ.get("CG_MODELS_DIR"), finder, leaf_count)
    if engine is None:
        print(f"scan engine: real - NOT READY: {error}. /v1/scan answers 503 until this is fixed.", flush=True)
    else:
        print(f"scan engine: real - models loaded in {seconds:.1f} s: {engine.describe()}", flush=True)
    measurer, measure_error = None, "not in the registration release"
    if release == "full":  # registration: the measure code (SAM, Roboflow) is never imported
        from api.measure_route import load_measurer

        measurer, measure_error = load_measurer()
        print("measure: " + ("ready" if measurer is not None else f"NOT READY: {measure_error}. /v1/measure answers 503."),
              flush=True)
    else:
        print("release: registration - /v1/measure is not mounted", flush=True)
    shapes = Shapes(os.environ.get("CG_MODELS_DIR"))
    # CG_SHAPES_PRELOAD: off (default, loads on the first /shapes call) | background (a thread right after start)
    # | block (before the port opens: for Cloud Run, where CPU is throttled between requests).
    preload = os.environ.get("CG_SHAPES_PRELOAD", "off")
    if preload not in ("off", "background", "block"):
        raise SystemExit(f"CG_SHAPES_PRELOAD must be off, background or block, not {preload!r}")
    if preload == "block":
        started = time.perf_counter()
        shapes.ready()
        print(f"shapes: {shapes.describe()} after {time.perf_counter() - started:.1f} s", flush=True)
    elif preload == "background":
        threading.Thread(target=shapes.ready, daemon=True).start()
    return build_app(settings, engine=engine, engine_error=error, measurer=measurer, measurer_error=measure_error,
                    shapes=shapes, release=release)


def main() -> None:
    import uvicorn

    from api.supabase_auth import AuthSettings

    web_env = read_env_file(ROOT / "web" / ".env.local")
    os.environ.setdefault("SUPABASE_URL", web_env.get("NEXT_PUBLIC_SUPABASE_URL", ""))
    os.environ.setdefault("SUPABASE_PUBLISHABLE_KEY", web_env.get("NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY", ""))
    os.environ.setdefault("CG_ALLOWED_ORIGINS", DEFAULT_ORIGINS)
    settings = AuthSettings.from_env()
    if not settings.configured:
        raise SystemExit("SUPABASE_URL / SUPABASE_PUBLISHABLE_KEY are missing (web/.env.local or environment).")
    port = int(os.environ.get("PORT") or urlparse(web_env.get("NEXT_PUBLIC_ANALYSIS_URL", "")).port or DEFAULT_PORT)
    host = os.environ.get("CG_HOST", "127.0.0.1")

    kind = os.environ.get("CG_SCAN_ENGINE", "real")
    if kind == "stub":
        from api.scan_stub import build_app

        app = build_app(settings)
        print("scan engine: stub (test answers, not a model)", flush=True)
    elif kind == "real":
        app = real_app(settings)
    else:
        raise SystemExit(f"CG_SCAN_ENGINE must be 'real' or 'stub', not {kind!r}")
    uvicorn.run(app, host=host, port=port, log_level="info", access_log=False)


if __name__ == "__main__":
    main()
