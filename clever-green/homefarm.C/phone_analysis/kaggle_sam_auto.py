"""Pack the SAM 2.1 automatic-mask job of one phone session for Kaggle, then stop (COMMON rule 11).

SAM automatic masks take about five minutes per photo on this PC's CPU, so the owner runs them on
a Kaggle T4. This tool only prepares the files; the owner uploads and starts the run.

Writes `runs/<pack_id>/`:

    dataset/manifest.json            the photos, the model and the generator arguments
    dataset/images/<stem>.jpg        each photo shrunk to `providers.sam.max_side_px` (what SAM sees anyway)
    dataset/code/masks.py            a copy of phone_analysis/masks.py for the kernel
    dataset/dataset-metadata.json
    kernel/sam_auto_kernel.py, kernel/kernel-metadata.json
    README_KO.md                     the owner's steps
    pack.json                        what was packed, what was left out and why

Regions (addendum C2): a photo whose canopy boxes the owner has saved on the `foliage_leaf_mask` page is
packed as one crop per canopy box (`<stem>__<canopy id>.jpg`); a photo without any is packed whole.
Photos left out: other crops, photos that have label boxes (those go through `sam_box_prompt`), files
that cannot be read, and every photo named in an `--exclude-names` file (one file name per line;
compared without the extension).
`raw/` is only read. The masks come back through `propose --masks-from runs/<pack_id>/output`.

Use: python -m phone_analysis.kaggle_sam_auto --config config/config.json --source <session> [--exclude-names FILE ...]
"""

import argparse
import shutil
from datetime import datetime
from pathlib import Path

from PIL import Image

from phone_analysis import common, propose, sources
from phone_analysis.common import EXIT_BAD_CONFIG, EXIT_OK, ToolError
from phone_analysis.providers.sam import file_sha256

TOOL = "kaggle_sam_auto"
KERNEL = Path(__file__).with_name("kaggle") / "sam_auto_kernel.py"
MASKS_MODULE = Path(__file__).with_name("masks.py")


def read_names(paths: list[Path]) -> dict[str, str]:
    """{file stem in lower case: the list file it came from}."""
    names = {}
    for path in paths:
        if not path.is_file():
            raise ToolError(EXIT_BAD_CONFIG, f"--exclude-names file not found: {path}")
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                names[Path(line).stem.lower()] = path.name
    return names


def pack(config: dict, source: str, exclude_files: list[Path], pack_id: str | None) -> dict:
    kind, folder, photos = sources.photos_of(config, source)
    excluded_names = read_names(exclude_files)
    sam, kaggle = config["providers"]["sam"], config["kaggle"]
    pack_id = pack_id or f"{datetime.now():%y%m%d_%H%M}_sam_auto_{folder.name}"
    slug = "".join(c if c.isalnum() else "-" for c in pack_id.lower()).strip("-")
    out = common.repo_path(config["paths"]["runs_root"]) / pack_id
    if out.exists():
        raise ToolError(EXIT_BAD_CONFIG, f"pack folder already exists: {out}")

    chosen, left_out = [], []
    for photo in photos:
        reason = None
        if photo["crop"] not in (None, "foliage"):
            reason = f"crop is {photo['crop']}"
        elif any(b["cls"] != "canopy" for b in (photo["labels"] or [])):
            reason = "has label boxes (sam_box_prompt)"
        elif photo["path"] is None:
            reason = photo["missing"]
        elif photo["stem"].lower() in excluded_names:
            reason = f"listed in {excluded_names[photo['stem'].lower()]}"
        (left_out.append({"photo_id": photo["photo_id"], "reason": reason}) if reason else chosen.append(photo))
    if not chosen:
        raise ToolError(EXIT_BAD_CONFIG, f"no foliage photo to pack in {folder}", left_out=left_out[:20])

    (out / "dataset" / "images").mkdir(parents=True)
    (out / "dataset" / "code").mkdir()
    (out / "kernel").mkdir()
    entries = []
    for photo in chosen:
        try:
            image = common.read_image(photo["path"]).convert("RGB")
        except Exception as exc:  # not dropped silently: listed with the reason
            left_out.append({"photo_id": photo["photo_id"], "reason": f"unreadable: {type(exc).__name__}: {exc}"})
            continue
        sha = file_sha256(photo["path"])
        # one region per canopy box the owner saved on the label page (addendum C2); without any, the whole photo
        human = propose.saved_canopies(config, photo, "foliage_leaf_mask")
        for canopy in human or [None]:
            box = (0, 0, *image.size) if canopy is None else propose.crop_box(canopy, image.size)
            region = image if canopy is None else image.crop(box)
            name = photo["stem"] if canopy is None else f"{photo['stem']}__{canopy['human_id']}"
            scale = min(1.0, sam["max_side_px"] / max(region.size))
            small = region if scale == 1.0 else region.resize((round(region.width * scale), round(region.height * scale)), Image.LANCZOS)
            small.save(out / "dataset" / "images" / f"{name}.jpg", quality=95)
            entries.append({"name": name, "stem": photo["stem"], "photo_id": photo["photo_id"], "key": propose.human_key(photo),
                            "canopy_id": None if canopy is None else canopy["human_id"], "crop_box": list(box), "offset": [box[0], box[1]],
                            "file": f"images/{name}.jpg", "img_size": list(image.size), "scale": scale, "raw_sha256": sha})
    manifest = {
        "schema": "sam-auto-pack-1", "pack_id": pack_id, "source_kind": kind, "source_id": folder.name,
        "note": "public untuned SAM 2.1: label proposals only, never results; pixels only, uncorrected colour",
        "polygon_tolerance_px": config["proposals"]["polygon_tolerance_px"], "min_part_share": config["proposals"]["min_part_share"],
        "sam": {"model_name": sam["model_name"], "model_config": sam["model_config"], "checkpoint_sha256": sam["checkpoint_sha256"],
                "checkpoint_url": kaggle["sam_checkpoint_url"], "pip_spec": kaggle["sam_pip_spec"],
                "max_side_px": sam["max_side_px"], "auto_generator_args": sam["auto_generator_args"]},
        "photos": entries,
    }
    common.write_json(out / "dataset" / "manifest.json", manifest)
    shutil.copyfile(MASKS_MODULE, out / "dataset" / "code" / "masks.py")
    shutil.copyfile(KERNEL, out / "kernel" / KERNEL.name)
    user = kaggle["username"]
    short = slug[:42].strip("-")  # Kaggle slugs and titles are at most 50 characters
    dataset_slug, kernel_slug = f"hfc-{short}", f"hfc-{short}-run"
    common.write_json(out / "dataset" / "dataset-metadata.json",
                      {"title": dataset_slug, "id": f"{user}/{dataset_slug}", "licenses": [{"name": "other"}]})
    common.write_json(out / "kernel" / "kernel-metadata.json", {
        "id": f"{user}/{kernel_slug}", "title": kernel_slug, "code_file": KERNEL.name, "language": "python",
        "kernel_type": "script", "is_private": True, "enable_gpu": True, "enable_tpu": False, "enable_internet": True,
        "dataset_sources": [f"{user}/{dataset_slug}"], "kernel_sources": [], "competition_sources": [], "model_sources": [],
        "machine_shape": "NvidiaTeslaT4"})
    (out / "README_KO.md").write_text(README.format(pack_id=pack_id, n=len({e["stem"] for e in entries}), left=len(left_out), user=user,
                                                    dataset=dataset_slug, kernel=kernel_slug, source=folder.name),
                                      encoding="utf-8", newline="\n")
    result = {"pack_id": pack_id, "pack_dir": out.as_posix(), "source": folder.name, "photos_packed": len({e["stem"] for e in entries}),
              "regions_packed": len(entries), "regions_per_canopy_box": sum(e["canopy_id"] is not None for e in entries),
              "left_out": len(left_out), "left_out_reasons": _count(left_out), "exclude_files": [p.as_posix() for p in exclude_files],
              "model": sam["model_name"], "checkpoint_sha256": sam["checkpoint_sha256"]}
    common.write_json(out / "pack.json", {**result, "left_out_photos": left_out,
                                          "created_at": datetime.now().astimezone().isoformat(timespec="seconds")})
    return result


def _count(items: list[dict]) -> dict:
    counts: dict = {}
    for item in items:
        key = item["reason"].split(":")[0]
        counts[key] = counts.get(key, 0) + 1
    return counts


README = """# SAM 자동 마스크 — Kaggle 실행 안내 ({pack_id})

공개 SAM 2.1(미조정)로 **라벨 제안**만 만듭니다. 결과가 아닙니다.
사진 {n}장을 담았고, {left}장은 뺐습니다(이유는 `pack.json`).

## 순서

1. 데이터셋 올리기
   ```
   kaggle datasets create -p dataset
   ```
   (이미 올린 것을 고쳐 올릴 때는 `kaggle datasets version -p dataset -m "update"`)
2. 커널 올리고 실행 — GPU T4, 인터넷 켬
   ```
   kaggle kernels push -p kernel
   ```
   Kaggle 웹에서 `{user}/{kernel}` 의 실행이 끝날 때까지 기다립니다.
3. 결과 내려받기
   ```
   kaggle kernels output {user}/{kernel} -p output
   ```
   `output/masks/*.json` 과 `output/run_info.json` 이 생깁니다.
4. 제안으로 들여오기 (homefarm.C 폴더에서)
   ```
   python -m phone_analysis.propose --config config/config.json --task foliage_leaf_mask --source {source} --masks-from runs/{pack_id}/output
   python -m phone_analysis.label_page --config config/config.json --task foliage_leaf_mask
   ```

## 알아 둘 것

- `dataset-metadata.json` 과 `kernel-metadata.json` 의 사용자 이름은 `{user}` 입니다. 다르면 두 파일의 `id` 와 `dataset_sources` 를 고치세요.
- 사진은 긴 변 기준으로 줄여서 담았습니다(SAM이 보는 크기). 마스크 좌표는 원본 사진 좌표로 되돌려 저장됩니다.
- 커널은 SAM 코드와 가중치를 인터넷에서 받고, 가중치의 sha256이 `manifest.json` 과 다르면 멈춥니다.
- T4에서 fp16으로 돕니다. fp16에서 오류가 나면 fp32로 바꿔 계속하고, 그 사실을 `run_info.json` 에 적습니다.
- 스케일 없음(픽셀), 색 보정 없음.
"""


def run(args: argparse.Namespace) -> tuple[int, dict]:
    return EXIT_OK, pack(common.load(args.config), args.source, args.exclude_names or [], args.pack_id)


def main(argv: list[str] | None = None) -> int:
    parser = common.make_parser(TOOL, "Pack the SAM automatic-mask job of a session for Kaggle, then stop.")
    parser.add_argument("--source", required=True, help="phone session: a folder or its id")
    parser.add_argument("--exclude-names", type=Path, action="append", help="a text file of photo names to leave out (repeatable)")
    parser.add_argument("--pack-id", help="folder name under runs/; default: time stamp + source")
    return common.run_cli(TOOL, parser, run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
