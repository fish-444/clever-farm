"""Shared parts of the calib tools: exit codes, CLI wrapper, config access, JSON output.

Every tool prints exactly one JSON object on stdout and returns one of the exit codes below.
Human-readable detail goes to a log file (see `calib.session.log`).
"""

import argparse
import hashlib
import json
from collections.abc import Callable
from pathlib import Path

from pi.config_loader import ConfigError, load_config, missing_values

EXIT_OK = 0
EXIT_GATE_FAILED = 1  # a gate failed, or a step (for example a capture) failed
EXIT_UNREACHABLE = 2
EXIT_REMOTE_MISSING = 3
EXIT_BAD_CONFIG = 4  # config, session or command-line error

REPO_ROOT = Path(__file__).resolve().parent.parent


class ToolError(Exception):
    """Stops a tool; becomes `{"ok": false, "error": ...}` and the given exit code."""

    def __init__(self, code: int, message: str, **fields: object) -> None:
        super().__init__(message)
        self.code = code
        self.fields = fields


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # argparse would print usage and exit with 2
        raise ToolError(EXIT_BAD_CONFIG, f"command line: {message}")


def make_parser(tool: str, description: str, session: str | None = None,
                host: bool = False) -> argparse.ArgumentParser:
    """Parser with the common options. `session`: None, "optional" or "required"."""
    parser = _Parser(prog=f"python -m calib.{tool}", description=description)
    parser.add_argument("--config", type=Path, default=Path("config/config.json"))
    if session:
        parser.add_argument("--session", required=session == "required", help="session id")
    if host:
        parser.add_argument("--host", help="IP address or name; overrides transfer.pi_host")
    return parser


def load(config_path: Path) -> dict:
    """Load and validate the config; the `calibration` block is required by the schema."""
    try:
        return load_config(config_path)
    except ConfigError as exc:
        raise ToolError(EXIT_BAD_CONFIG, f"config error: {exc}") from exc


def config_hash(config_path: Path) -> str:
    return hashlib.sha256(Path(config_path).read_bytes()).hexdigest()


def save_config(config_path: Path, config: dict) -> None:
    """Write the local config back (2-space indent, LF), after re-validating it."""
    text = json.dumps(config, indent=2, ensure_ascii=False) + "\n"
    Path(config_path).write_text(text, encoding="utf-8", newline="\n")
    load(config_path)


def require_values(config: dict, keys: list[str]) -> None:
    """Refuse to go on while any of the dotted config keys is null; name the keys to fill."""
    missing = missing_values(config, keys)
    if missing:
        raise ToolError(EXIT_BAD_CONFIG, "config value not set (null), fill: " + ", ".join(missing),
                        missing_keys=missing)


def read_calib(calib_dir: Path | None, calib_id: str | None, mode: str, key: str) -> dict:
    """The active calibration `calib/<calib_id>.json` of the given mode. `key`: its config key."""
    if calib_id is None:
        raise ToolError(EXIT_BAD_CONFIG, f"no active {mode} calibration: {key} is null; "
                                         f"run the {mode} calibration and calib.activate first",
                        missing_keys=[key])
    path = (calib_dir or REPO_ROOT / "calib") / f"{calib_id}.json"
    if not path.is_file():
        raise ToolError(EXIT_BAD_CONFIG, f"calibration file not found: {path}")
    result = json.loads(path.read_text(encoding="utf-8"))
    if result["mode"] != mode:
        raise ToolError(EXIT_BAD_CONFIG, f"{key} = {calib_id} is a {result['mode']} calibration; "
                                         f"a {mode} calibration is needed")
    return result


def active_stereo(config: dict, calib_dir: Path | None) -> dict:
    """Both cameras' intrinsics and the stereo geometry: the active stereo calibration."""
    return read_calib(calib_dir, config["calibration"]["current_id"], "stereo", "calibration.current_id")


def active_rail(config: dict, calib_dir: Path | None, stereo: dict) -> dict:
    """The active rail calibration; refused when it was made with another stereo calibration."""
    rail = read_calib(calib_dir, config["calibration"].get("rail_current_id"), "rail",
                      "calibration.rail_current_id")
    if rail["stereo_calib_id"] != stereo["calib_id"]:
        raise ToolError(EXIT_BAD_CONFIG, f"rail calibration {rail['calib_id']} was made with stereo "
                                         f"calibration {rail['stereo_calib_id']}, the active one is "
                                         f"{stereo['calib_id']}; run the rail calibration again")
    return rail


def emit(result: dict) -> None:
    print(json.dumps(result, ensure_ascii=False))


def run_cli(tool: str, parser: argparse.ArgumentParser,
            run: Callable[[argparse.Namespace], tuple[int, dict]],
            argv: list[str] | None) -> int:
    """Parse, run, print one JSON object, return the exit code. No traceback on stdout."""
    try:
        code, result = run(parser.parse_args(argv))
    except ToolError as exc:
        code, result = exc.code, {"error": str(exc), **exc.fields}
    except (ConfigError, NotImplementedError) as exc:  # null config value, undecided hardware
        code, result = EXIT_BAD_CONFIG, {"error": str(exc)}
    emit({"tool": tool, "ok": code == EXIT_OK, "exit_code": code, **result})
    return code
