"""Copy new photos, capture JSON, scans and logs from the Pi to the PC.

Purpose: pull over SFTP
  `<pi_data_dir>/images/*.jpg`           -> `<data_root>/raw/images/<YYYY-MM-DD>/`
  `<pi_data_dir>/captures/*.json`        -> `<data_root>/raw/captures/`
  `<pi_data_dir>/logs/*.csv`             -> `<data_root>/raw/logs/` (sensor, water_level, motion,
                                            led_tilt, ...)
  `transfer.pi_logs_dir` (`*.csv`, `*.log`, e.g. hw_check) -> `<data_root>/raw/logs/hw_check/`
  `<pi_data_dir>/scans/<scan_id>/...`    -> `scan.root/<scan_id>/...` (whole folders, manifests)
  `<pi_data_dir>/calib/sessions/<id>/...` -> `calibration.session_root/<id>/...` (calibration sessions
                                            made on the Pi: rail sweep, flat-field, colour)
Photos (`.jpg`) are pulled once (manifest, status ok); the other files (logs, scan manifests and
CSV/JSON) are copied again whenever their hash on the Pi differs from the PC copy.
Read-only on the Pi: it lists, reads and runs `sha256sum` there, nothing else. Nothing is ever
deleted on the Pi; SD-card clean-up is not decided.
SSH: `ParamikoRemote` here is the only paramiko class of the repo (calib/remote.py uses it).
Input: config `transfer.*`, `analysis_host.data_root`, `scan.root`.
Output: the files above, `<data_root>/raw/manifest.csv`, one summary line on screen.
On failure: Pi unreachable -> exit code 2 and one line in `<data_root>/logs/pull.log`;
remote data folder missing -> exit code 3; hash mismatch -> local partial file deleted,
`status=hash_mismatch` in the manifest, retried on the next run.

Use: python -m pc.pull_photos --config config/config.json [--dry-run]
"""

import argparse
import csv
import hashlib
import re
import shlex
import stat
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import NamedTuple, Protocol

import paramiko

from pi.config_loader import ConfigError, load_config

EXIT_OK = 0
EXIT_FAILED_FILES = 1
EXIT_UNREACHABLE = 2
EXIT_REMOTE_MISSING = 3
EXIT_BAD_CONFIG = 4

MANIFEST_COLUMNS = ("remote_path", "local_path", "bytes", "sha256", "pulled_at", "status")
CONNECT_TIMEOUT_S = 15
TRANSPORT_ERRORS = (OSError, EOFError, paramiko.SSHException)
FILE_DATE = re.compile(r"_(\d{4})(\d{2})(\d{2})_")


class RemoteFile(NamedTuple):
    name: str
    size: int
    mtime: float


class Remote(Protocol):
    """What the puller needs from the Pi. All of it is read-only there."""

    def exists(self, path: str) -> bool: ...

    def list_files(self, folder: str) -> list[RemoteFile]:
        """Files in `folder`; an empty list when the folder does not exist."""

    def list_dirs(self, folder: str) -> list[str]:
        """Names of the sub-folders of `folder`; empty when it does not exist."""

    def download(self, remote_path: str, local_path: Path) -> None: ...

    def sha256(self, remote_path: str) -> str: ...

    def close(self) -> None: ...


class UnreachableError(Exception):
    """The Pi could not be reached or did not accept the key."""


class ParamikoRemote:
    """SSH + SFTP to the Pi over one connection. Key file only, never a password.

    The one paramiko class of the repo (2026-11-22; calib/remote.py had its own copy). The puller
    uses only the read methods; the calibration tools also use `run`, `mkdir` and `upload`, and
    `calib.remote.check_writable` limits where they may write.
    """

    def __init__(self, host: str, user: str, key_path: str) -> None:
        self._ssh = paramiko.SSHClient()
        self._ssh.load_system_host_keys()  # unknown host -> rejected (default policy)
        try:
            self._ssh.connect(
                host,
                username=user,
                key_filename=key_path,
                allow_agent=False,
                look_for_keys=False,
                timeout=CONNECT_TIMEOUT_S,
                banner_timeout=CONNECT_TIMEOUT_S,
                auth_timeout=CONNECT_TIMEOUT_S,
            )
            self._sftp = self._ssh.open_sftp()
        except TRANSPORT_ERRORS as exc:
            self._ssh.close()
            raise UnreachableError(f"{type(exc).__name__}: {exc}") from exc

    def exists(self, path: str) -> bool:
        try:
            self._sftp.stat(path)
        except FileNotFoundError:
            return False
        return True

    def list_files(self, folder: str) -> list[RemoteFile]:
        try:
            entries = self._sftp.listdir_attr(folder)
        except FileNotFoundError:
            return []
        return [
            RemoteFile(e.filename, e.st_size or 0, float(e.st_mtime or 0))
            for e in entries
            if stat.S_ISREG(e.st_mode or 0)
        ]

    def list_dirs(self, folder: str) -> list[str]:
        try:
            entries = self._sftp.listdir_attr(folder)
        except FileNotFoundError:
            return []
        return [e.filename for e in entries if stat.S_ISDIR(e.st_mode or 0)]

    def run(self, command: str, stdin: bytes | None = None) -> tuple[int, str, str]:
        stdin_file, stdout, stderr = self._ssh.exec_command(command)
        if stdin is not None:
            stdin_file.write(stdin)
        stdin_file.channel.shutdown_write()
        out = stdout.read().decode("utf-8", "replace")
        err = stderr.read().decode("utf-8", "replace")
        return stdout.channel.recv_exit_status(), out, err

    def mkdir(self, path: str) -> None:
        self._sftp.mkdir(path)

    def upload(self, local_path: Path, remote_path: str) -> None:
        self._sftp.put(str(local_path), remote_path)

    def download(self, remote_path: str, local_path: Path) -> None:
        self._sftp.get(remote_path, str(local_path))

    def sha256(self, remote_path: str) -> str:
        _, stdout, _ = self._ssh.exec_command(f"sha256sum -- {shlex.quote(remote_path)}")
        output = stdout.read().decode("ascii", "replace")
        if stdout.channel.recv_exit_status() != 0:
            raise OSError(f"sha256sum failed on the Pi for {remote_path}")
        return output.split()[0]

    def close(self) -> None:
        self._ssh.close()


def connect_from_config(config: dict) -> Remote:
    transfer = config["transfer"]
    return ParamikoRemote(transfer["pi_host"], transfer["pi_user"], transfer["ssh_key_path"])


def _local_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _read_done(manifest: Path) -> set[str]:
    """Remote paths that were already pulled with status ok."""
    if not manifest.exists():
        return set()
    with manifest.open(newline="", encoding="utf-8") as handle:
        return {row["remote_path"] for row in csv.DictReader(handle) if row["status"] == "ok"}


def _append_manifest(manifest: Path, row: dict) -> None:
    manifest.parent.mkdir(parents=True, exist_ok=True)
    is_new = not manifest.exists()
    with manifest.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=MANIFEST_COLUMNS)
        if is_new:
            writer.writeheader()
        writer.writerow(row)


def _image_day(file: RemoteFile) -> str:
    """YYYY-MM-DD from the file name (camXX_YYYYMMDD_HHMM.jpg), else from its mtime."""
    match = FILE_DATE.search(file.name)
    if match:
        return "-".join(match.groups())
    return datetime.fromtimestamp(file.mtime).strftime("%Y-%m-%d")


def _fetch(remote: Remote, remote_path: str, local_path: Path, manifest: Path) -> bool:
    """Download one file through `<name>.part`, verify, rename. Return True when it is in place."""
    part = local_path.with_name(local_path.name + ".part")
    row = dict.fromkeys(MANIFEST_COLUMNS, "")
    row.update(remote_path=remote_path, local_path=local_path.as_posix())
    try:
        local_path.parent.mkdir(parents=True, exist_ok=True)
        remote.download(remote_path, part)
        local_hash = _local_sha256(part)
        row.update(bytes=part.stat().st_size, sha256=local_hash)
        status = "ok" if remote.sha256(remote_path) == local_hash else "hash_mismatch"
    except TRANSPORT_ERRORS as exc:  # one bad file must not stop the rest; no trace on screen
        status = "download_failed"
        print(f"failed: {remote_path}: {type(exc).__name__}")
    if status == "ok":
        part.replace(local_path)
    else:
        part.unlink(missing_ok=True)  # the local partial copy only; never anything on the Pi
    row.update(pulled_at=_now(), status=status)
    _append_manifest(manifest, row)
    return status == "ok"


def _walk(remote: Remote, folder: str, rel: str = "") -> list[tuple[str, str]]:
    """(remote path, path relative to `folder`) of every file under `folder`, sorted."""
    out = []
    for file in sorted(remote.list_files(folder)):
        out.append((f"{folder}/{file.name}", f"{rel}{file.name}"))
    for name in sorted(remote.list_dirs(folder)):
        out += _walk(remote, f"{folder}/{name}", f"{rel}{name}/")
    return out


def pull(config: dict, connect: Callable[[dict], Remote] = connect_from_config,
         dry_run: bool = False) -> int:
    """Pull everything new, print the summary line and return the exit code."""
    transfer = config["transfer"]
    data_root = Path(config["analysis_host"]["data_root"])
    raw = data_root / "raw"
    manifest = raw / "manifest.csv"
    pi_dir = transfer["pi_data_dir"].rstrip("/")

    try:
        remote = connect(config)
    except (UnreachableError, OSError) as exc:
        line = f"{_now()} Pi unreachable ({transfer['pi_host']}): {exc}"
        if not dry_run:
            log = data_root / "logs" / "pull.log"
            log.parent.mkdir(parents=True, exist_ok=True)
            with log.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")
        print(line)
        return EXIT_UNREACHABLE

    try:
        if not remote.exists(pi_dir):
            print(f"remote folder not found: {pi_dir}")
            return EXIT_REMOTE_MISSING

        # (remote path, local path) for every photo and capture JSON on the Pi
        wanted: list[tuple[str, Path]] = []
        for file in sorted(remote.list_files(f"{pi_dir}/images")):
            if file.name.lower().endswith(".jpg"):
                local = raw / "images" / _image_day(file) / file.name
                wanted.append((f"{pi_dir}/images/{file.name}", local))
        for file in sorted(remote.list_files(f"{pi_dir}/captures")):
            if file.name.lower().endswith(".json"):
                wanted.append((f"{pi_dir}/captures/{file.name}", raw / "captures" / file.name))

        # Copies that are replaced whenever the Pi's file has changed: logs, scan CSV/JSON.
        changing: list[tuple[str, Path]] = []
        for file in sorted(remote.list_files(f"{pi_dir}/logs")):
            if file.name.lower().endswith(".csv"):
                changing.append((f"{pi_dir}/logs/{file.name}", raw / "logs" / file.name))
        logs_dir = (transfer.get("pi_logs_dir") or pi_dir.rsplit("/", 1)[0] + "/logs").rstrip("/")
        for file in sorted(remote.list_files(logs_dir)):
            if file.name.lower().endswith((".csv", ".log")):
                changing.append((f"{logs_dir}/{file.name}", raw / "logs" / "hw_check" / file.name))
        scan_root = Path(config["scan"]["root"])
        for remote_path, rel in _walk(remote, f"{pi_dir}/scans"):
            local = scan_root.joinpath(*rel.split("/"))
            (wanted if rel.lower().endswith(".jpg") else changing).append((remote_path, local))
        session_root = Path(config["calibration"]["session_root"])
        for remote_path, rel in _walk(remote, f"{pi_dir}/calib/sessions"):
            local = session_root.joinpath(*rel.split("/"))
            (wanted if rel.lower().endswith((".jpg", ".npz")) else changing).append((remote_path, local))

        done = _read_done(manifest)
        todo = [(r, loc) for r, loc in wanted if r not in done]
        skipped = len(wanted) - len(todo)
        for remote_path, local in changing:
            if local.exists() and _local_sha256(local) == remote.sha256(remote_path):
                skipped += 1
            else:
                todo.append((remote_path, local))

        if dry_run:
            for remote_path, _ in todo:
                print(f"would pull: {remote_path}")
            print(f"new={len(todo)} skipped={skipped} failed=0 (dry-run, nothing written)")
            return EXIT_OK

        new = sum(_fetch(remote, r, loc, manifest) for r, loc in todo)
        failed = len(todo) - new
        print(f"new={new} skipped={skipped} failed={failed}")
        return EXIT_FAILED_FILES if failed else EXIT_OK
    finally:
        remote.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pull new photos, scans and logs from the Pi (read-only there).")
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--dry-run", action="store_true", help="list what would be pulled; write nothing")
    args = parser.parse_args(argv)
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"config error: {exc}")
        return EXIT_BAD_CONFIG
    if not config["transfer"]["ssh_key_path"]:
        print("config error: transfer.ssh_key_path is not set (set it in the PC's config/config.json)")
        return EXIT_BAD_CONFIG
    return pull(config, dry_run=args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
