"""Load and validate config.json.

Purpose: load + validate the config (schema: config/config.schema.json), the secret-name rule
and the GPIO pin check (pi/hw/pins.py: no pin twice, no I2C collision, servos on two PWM channels).
Input: path to config.json.
Output: dict.
On failure: raises ConfigError listing every problem.
TODO (step 2): invalid config -> keep last valid copy `config.last_good.json`, alert.
"""

import json
from collections.abc import Iterator
from pathlib import Path

from jsonschema import Draft202012Validator

from pi.hw.pins import pin_errors

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "config" / "config.schema.json"
SECRET_WORDS = ("token", "key", "password")
# Key names that hold a file path, not a secret value.
SECRET_WORD_EXCEPTIONS = ("ssh_key_path",)


class ConfigError(ValueError):
    """The config file is missing, unreadable or invalid."""


def _all_keys(node: object) -> Iterator[str]:
    if isinstance(node, dict):
        for key, value in node.items():
            yield key
            yield from _all_keys(value)
    elif isinstance(node, list):
        for value in node:
            yield from _all_keys(value)


def validate_config(config: dict, schema_path: Path = SCHEMA_PATH) -> None:
    """Raise ConfigError if the config breaks the schema or the secret-name rule."""
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    errors = [
        f"{'.'.join(str(p) for p in e.path) or '<root>'}: {e.message}"
        for e in Draft202012Validator(schema).iter_errors(config)
    ]
    errors += [
        f"secret-like key name in config: {key}"
        for key in _all_keys(config)
        if key not in SECRET_WORD_EXCEPTIONS
        and any(word in key.lower() for word in SECRET_WORDS)
    ]
    errors += pin_errors(config)
    if errors:
        raise ConfigError("; ".join(errors))


def lookup(config: dict, dotted: str) -> object:
    """Value at a dotted key such as `motion.x_travel_mm`; None when a part is missing."""
    node: object = config
    for part in dotted.split("."):
        node = node.get(part) if isinstance(node, dict) else None
    return node


def missing_values(config: dict, keys: list[str]) -> list[str]:
    return [key for key in keys if lookup(config, key) is None]


def require(config: dict, keys: list[str]) -> None:
    """Raise ConfigError naming every key in `keys` whose value is still null."""
    missing = missing_values(config, keys)
    if missing:
        raise ConfigError("config value not set (null), fill: " + ", ".join(missing))


def load_config(path: Path, schema_path: Path = SCHEMA_PATH) -> dict:
    """Read the JSON file at `path`, validate it and return it as a dict."""
    try:
        config = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfigError(f"cannot read config {path}: {exc}") from exc
    validate_config(config, schema_path)
    return config


def merge_missing(config: dict, defaults: dict, prefix: str = "") -> list[str]:
    """Add every key of `defaults` that `config` lacks, in place; never overwrite a value.

    Nested blocks are merged key by key. Returns the dotted keys added (empty on a re-run).
    """
    added = []
    for key, value in defaults.items():
        dotted = f"{prefix}{key}"
        if key not in config:
            config[key] = json.loads(json.dumps(value))
            added.append(dotted)
        elif isinstance(config[key], dict) and isinstance(value, dict):
            added += merge_missing(config[key], value, dotted + ".")
    return added


def main(argv: list[str] | None = None) -> int:
    """`python -m pi.config_loader --config config/config.json [--merge-from <example>] [--write]`

    Validates the config and prints one JSON line. With --merge-from it lists the keys the
    example has and the config lacks; --write adds them (owner values are never changed).
    """
    import argparse

    root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(prog="pi.config_loader")
    parser.add_argument("--config", type=Path, default=root / "config" / "config.json")
    parser.add_argument("--merge-from", type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args(argv)
    out: dict = {"tool": "config_loader", "config": str(args.config)}
    try:
        config = json.loads(args.config.read_text(encoding="utf-8"))
        if args.merge_from:
            out["added"] = merge_missing(config, json.loads(args.merge_from.read_text(encoding="utf-8")))
            if args.write and out["added"]:
                args.config.write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n",
                                       encoding="utf-8", newline="\n")
            out["written"] = bool(args.write and out["added"])
        validate_config(config)
        out["valid"] = True
    except (OSError, json.JSONDecodeError, ConfigError) as exc:
        out.update(valid=False, error=str(exc))
    print(json.dumps(out, ensure_ascii=False))
    return 0 if out["valid"] else 4


if __name__ == "__main__":
    raise SystemExit(main())
