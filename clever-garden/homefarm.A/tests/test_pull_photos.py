import csv
import hashlib
import json
from pathlib import Path

from pc.pull_photos import (
    EXIT_FAILED_FILES,
    EXIT_OK,
    EXIT_REMOTE_MISSING,
    EXIT_UNREACHABLE,
    RemoteFile,
    UnreachableError,
    pull,
)

EXAMPLE = Path(__file__).resolve().parent.parent / "config" / "config.example.json"
PI_DIR = "/home/gusdn/homefarm/data"


class FakeRemote:
    """In-memory stand-in for the Pi: {remote path: bytes}. No network."""

    def __init__(self, files: dict[str, bytes], corrupt: tuple[str, ...] = ()) -> None:
        self.files = dict(files)
        self.before = dict(files)
        self.corrupt = corrupt  # paths whose download arrives damaged
        self.downloads: list[str] = []
        self.closed = False

    def exists(self, path: str) -> bool:
        return path in self.files or any(p.startswith(path + "/") for p in self.files)

    def list_files(self, folder: str) -> list[RemoteFile]:
        return [
            RemoteFile(path.rsplit("/", 1)[1], len(data), 0.0)
            for path, data in self.files.items()
            if path.rsplit("/", 1)[0] == folder
        ]

    def list_dirs(self, folder: str) -> list[str]:
        return sorted({path[len(folder) + 1:].split("/", 1)[0] for path in self.files
                       if path.startswith(folder + "/") and "/" in path[len(folder) + 1:]})

    def download(self, remote_path: str, local_path: Path) -> None:
        self.downloads.append(remote_path)
        data = self.files[remote_path]
        local_path.write_bytes(data[:-1] if remote_path in self.corrupt else data)

    def sha256(self, remote_path: str) -> str:
        return hashlib.sha256(self.files[remote_path]).hexdigest()

    def close(self) -> None:
        self.closed = True


def _config(tmp_path: Path) -> dict:
    config = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    config["analysis_host"]["data_root"] = str(tmp_path / "homefarm_data")
    config["scan"]["root"] = str(tmp_path / "homefarm_data" / "scans")
    config["calibration"]["session_root"] = str(tmp_path / "homefarm_data" / "calib" / "sessions")
    return config


def _pi_files() -> dict[str, bytes]:
    return {
        f"{PI_DIR}/images/cam01_20261116_0900.jpg": b"jpeg-one",
        f"{PI_DIR}/images/cam02_20261116_0900.jpg": b"jpeg-two",
        f"{PI_DIR}/images/notes.txt": b"not a photo",
        f"{PI_DIR}/captures/capture_20261116_0900.json": b"{}",
        f"{PI_DIR}/logs/sensor.csv": b"timestamp,sensor_id\n",
    }


def _manifest(config: dict) -> list[dict]:
    path = Path(config["analysis_host"]["data_root"]) / "raw" / "manifest.csv"
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def test_new_files_copied_and_listed(tmp_path, capsys):
    config = _config(tmp_path)
    fake = FakeRemote(_pi_files())
    assert pull(config, connect=lambda _: fake) == EXIT_OK
    assert capsys.readouterr().out.strip() == "new=4 skipped=0 failed=0"

    raw = tmp_path / "homefarm_data" / "raw"
    photo = raw / "images" / "2026-11-16" / "cam01_20261116_0900.jpg"
    assert photo.read_bytes() == b"jpeg-one"
    assert (raw / "captures" / "capture_20261116_0900.json").read_bytes() == b"{}"
    assert (raw / "logs" / "sensor.csv").exists()
    assert not list(raw.rglob("*.part")) and not list(raw.rglob("notes.txt"))

    rows = _manifest(config)
    assert len(rows) == 4 and {row["status"] for row in rows} == {"ok"}
    row = next(r for r in rows if r["remote_path"].endswith("cam01_20261116_0900.jpg"))
    assert row["sha256"] == hashlib.sha256(b"jpeg-one").hexdigest()
    assert row["bytes"] == "8" and row["local_path"] == photo.as_posix() and row["pulled_at"]
    assert fake.files == fake.before and fake.closed  # nothing changed on the Pi


def test_second_run_copies_nothing(tmp_path, capsys):
    config = _config(tmp_path)
    pull(config, connect=lambda _: FakeRemote(_pi_files()))
    capsys.readouterr()
    second = FakeRemote(_pi_files())
    assert pull(config, connect=lambda _: second) == EXIT_OK
    assert second.downloads == []
    assert capsys.readouterr().out.strip() == "new=0 skipped=4 failed=0"
    assert len(_manifest(config)) == 4


def test_changed_sensor_log_is_copied_again(tmp_path):
    config = _config(tmp_path)
    files = _pi_files()
    pull(config, connect=lambda _: FakeRemote(files))
    files[f"{PI_DIR}/logs/sensor.csv"] += b"2026-11-16T09:10:00+09:00,aht_upper\n"
    second = FakeRemote(files)
    pull(config, connect=lambda _: second)
    assert second.downloads == [f"{PI_DIR}/logs/sensor.csv"]
    local = tmp_path / "homefarm_data" / "raw" / "logs" / "sensor.csv"
    assert local.read_bytes() == files[f"{PI_DIR}/logs/sensor.csv"]


def test_hash_mismatch_leaves_no_local_file_and_is_retried(tmp_path, capsys):
    config = _config(tmp_path)
    bad = f"{PI_DIR}/images/cam02_20261116_0900.jpg"
    assert pull(config, connect=lambda _: FakeRemote(_pi_files(), corrupt=(bad,))) == EXIT_FAILED_FILES
    assert capsys.readouterr().out.strip() == "new=3 skipped=0 failed=1"

    day = tmp_path / "homefarm_data" / "raw" / "images" / "2026-11-16"
    assert sorted(p.name for p in day.iterdir()) == ["cam01_20261116_0900.jpg"]
    assert [r["status"] for r in _manifest(config) if r["remote_path"] == bad] == ["hash_mismatch"]

    retry = FakeRemote(_pi_files())
    assert pull(config, connect=lambda _: retry) == EXIT_OK
    assert retry.downloads == [bad]
    assert (day / "cam02_20261116_0900.jpg").read_bytes() == b"jpeg-two"


def test_unreachable_host_returns_2_and_logs_one_line(tmp_path, capsys):
    config = _config(tmp_path)

    def connect(_):
        raise UnreachableError("timed out")

    assert pull(config, connect=connect) == EXIT_UNREACHABLE
    out = capsys.readouterr()
    assert "Traceback" not in out.out + out.err
    log = tmp_path / "homefarm_data" / "logs" / "pull.log"
    assert len(log.read_text(encoding="utf-8").splitlines()) == 1


def test_remote_folder_missing_returns_3(tmp_path, capsys):
    config = _config(tmp_path)
    assert pull(config, connect=lambda _: FakeRemote({})) == EXIT_REMOTE_MISSING
    assert "remote folder not found" in capsys.readouterr().out
    assert not (tmp_path / "homefarm_data").exists()


def test_dry_run_writes_nothing(tmp_path, capsys):
    config = _config(tmp_path)
    fake = FakeRemote(_pi_files())
    assert pull(config, connect=lambda _: fake, dry_run=True) == EXIT_OK
    assert "new=4 skipped=0 failed=0" in capsys.readouterr().out
    assert fake.downloads == []
    assert not (tmp_path / "homefarm_data").exists()


def test_dry_run_unreachable_writes_nothing(tmp_path):
    config = _config(tmp_path)

    def connect(_):
        raise UnreachableError("timed out")

    assert pull(config, connect=connect, dry_run=True) == EXIT_UNREACHABLE
    assert not (tmp_path / "homefarm_data").exists()


PI_LOGS = "/home/gusdn/homefarm/logs"


def _step1_files() -> dict[str, bytes]:
    """Prompt 02 (2026-11-22): scans and logs come too. Made-up file contents."""
    return {
        **_pi_files(),
        f"{PI_DIR}/logs/water_level.csv": b"timestamp,clock_synced\n",
        f"{PI_DIR}/logs/motion.csv": b"timestamp,clock_synced,from_mm\n",
        f"{PI_DIR}/logs/led_tilt.csv": b"time,bar\n",
        f"{PI_DIR}/logs/notes.txt": b"not a log",
        f"{PI_LOGS}/hw_check_2026-11-22.log": b"2026-11-22T10:00:00+09:00 start pins\n",
        f"{PI_LOGS}/rail_speed_candidates.csv": b"timestamp,direction\n",
        f"{PI_DIR}/scans/s1/plan.csv": b"pos_idx,cmd_x_mm\n",
        f"{PI_DIR}/scans/s1/manifest.csv": b"scan_id,pos_idx\n",
        f"{PI_DIR}/scans/s1/images/cam01/000.jpg": b"scan-jpeg-1",
        f"{PI_DIR}/scans/s1/images/cam02/000.jpg": b"scan-jpeg-2",
        f"{PI_DIR}/calib/sessions/20261122_1000_flatfield/session.json": b"{}",
        f"{PI_DIR}/calib/sessions/20261122_1000_flatfield/images/cam01/001.jpg": b"sheet",
    }


def test_scans_and_logs_are_pulled_and_skipped_next_time(tmp_path, capsys):
    config = _config(tmp_path)
    fake = FakeRemote(_step1_files())
    assert pull(config, connect=lambda _: fake) == EXIT_OK
    assert capsys.readouterr().out.strip() == "new=15 skipped=0 failed=0"
    root = tmp_path / "homefarm_data"
    assert (root / "scans" / "s1" / "images" / "cam02" / "000.jpg").read_bytes() == b"scan-jpeg-2"
    assert (root / "scans" / "s1" / "manifest.csv").exists()
    assert (root / "calib" / "sessions" / "20261122_1000_flatfield" / "images" / "cam01" / "001.jpg").exists()
    assert {p.name for p in (root / "raw" / "logs").glob("*.csv")} == {
        "sensor.csv", "water_level.csv", "motion.csv", "led_tilt.csv"}
    assert {p.name for p in (root / "raw" / "logs" / "hw_check").iterdir()} == {
        "hw_check_2026-11-22.log", "rail_speed_candidates.csv"}
    assert fake.files == fake.before  # nothing changed on the Pi

    files = _step1_files()
    files[f"{PI_DIR}/logs/motion.csv"] += b"2026-11-22T10:00:00+09:00,1,0\n"  # a log grew
    again = FakeRemote(files)
    assert pull(config, connect=lambda _: again) == EXIT_OK
    assert again.downloads == [f"{PI_DIR}/logs/motion.csv"]
    assert capsys.readouterr().out.strip() == "new=1 skipped=14 failed=0"


def test_a_failed_scan_image_gives_exit_1_and_is_retried(tmp_path, capsys):
    config = _config(tmp_path)
    bad = f"{PI_DIR}/scans/s1/images/cam01/000.jpg"
    assert pull(config, connect=lambda _: FakeRemote(_step1_files(), corrupt=(bad,))) == EXIT_FAILED_FILES
    assert capsys.readouterr().out.strip() == "new=14 skipped=0 failed=1"
    retry = FakeRemote(_step1_files())
    assert pull(config, connect=lambda _: retry) == EXIT_OK
    assert retry.downloads == [bad]
