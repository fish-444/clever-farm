"""Shared parts of the phone_analysis tools: exit codes, config, CLI wrapper, image reading.

Every tool prints exactly one JSON object on stdout and returns one of the exit codes below.

Credit: the exit-code convention and the `ToolError` / `run_cli` / one-JSON-line pattern are
copied from homefarm.A `calib/common.py` (read 2026-11-23). Nothing is imported from homefarm.A.
"""

import argparse
import json
from collections.abc import Callable
from pathlib import Path

from jsonschema import Draft202012Validator
from PIL import Image, ImageOps

try:  # optional: lets Pillow open iPhone HEIC files
    import pillow_heif

    pillow_heif.register_heif_opener()
except ImportError:
    pillow_heif = None

EXIT_OK = 0
EXIT_GATE_FAILED = 1  # a gate failed, or a step failed (for example a listed photo is missing)
EXIT_UNREACHABLE = 2  # kept from homefarm.A; not used by the Step 1 tools
EXIT_REMOTE_MISSING = 3  # kept from homefarm.A; not used by the Step 1 tools
EXIT_BAD_CONFIG = 4  # config, session, photos.csv or command-line error

REPO_ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = REPO_ROOT / "config" / "config.schema.json"


class ToolError(Exception):
    """Stops a tool; becomes `{"ok": false, "error": ...}` and the given exit code."""

    def __init__(self, code: int, message: str, **fields: object) -> None:
        super().__init__(message)
        self.code = code
        self.fields = fields


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # argparse would print usage and exit with 2
        raise ToolError(EXIT_BAD_CONFIG, f"command line: {message}")


def make_parser(tool: str, description: str) -> argparse.ArgumentParser:
    parser = _Parser(prog=f"python -m phone_analysis.{tool}", description=description)
    parser.add_argument("--config", type=Path, default=Path("config/config.json"))
    return parser


def validate(config: dict, schema_path: Path = SCHEMA_PATH) -> None:
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    errors = [f"{'.'.join(str(p) for p in e.path) or '<root>'}: {e.message}"
              for e in Draft202012Validator(schema).iter_errors(config)]
    if errors:
        raise ToolError(EXIT_BAD_CONFIG, "config error: " + "; ".join(errors))


def load(config_path: Path) -> dict:
    """Read and validate the config."""
    try:
        config = json.loads(Path(config_path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ToolError(EXIT_BAD_CONFIG, f"cannot read config {config_path}: {exc}") from exc
    validate(config)
    return config


def save_config(config_path: Path, config: dict) -> None:
    """Validate, then write the config back (2-space indent, LF)."""
    validate(config)
    write_json(config_path, config)


def write_json(path: Path, data: object) -> None:
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    Path(path).write_text(text, encoding="utf-8", newline="\n")


def repo_path(value: str | Path) -> Path:
    """A config path; a relative one is taken from the repo root, not the current directory."""
    path = Path(value)
    return path if path.is_absolute() else REPO_ROOT / path


def read_image(path: Path) -> Image.Image:
    """The decoded image with its EXIF orientation applied. The file is only read."""
    with Image.open(path) as image:
        image.load()
        return ImageOps.exif_transpose(image)


def emit(result: dict) -> None:
    print(json.dumps(result, ensure_ascii=False))


def run_cli(tool: str, parser: argparse.ArgumentParser,
            run: Callable[[argparse.Namespace], tuple[int, dict]],
            argv: list[str] | None) -> int:
    """Parse, run, print one JSON object, return the exit code."""
    try:
        code, result = run(parser.parse_args(argv))
    except ToolError as exc:
        code, result = exc.code, {"error": str(exc), **exc.fields}
    emit({"tool": tool, "ok": code == EXIT_OK, "exit_code": code, **result})
    return code
