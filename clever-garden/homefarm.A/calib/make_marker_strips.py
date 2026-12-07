"""Write the two bed marker strips (D27) as a printable multi-page PDF and one PNG per sheet.

Purpose: each strip is printed on A4 sheets joined end to end. Every sheet carries its markers
at `bed_markers.spacing_mm_nominal`, an x ruler along the strip (0 = first marker centre, ticks
every 10 mm, numbers every 50 mm), a 100 mm scale bar, the marker ids, a "+y" arrow (the edge
that faces bed +y) and cut marks where the next sheet butts on.
Input: config `bed_markers` (dictionary, strips ids, nominal size and spacing) and
`calibration.board` (`page_mm`, `dpi`, `scale_bar_mm`; the same paper and printer as the board).
The dictionary differs from the board's, and the ids are unique across both strips.
One more sheet (prompt 05 F): the colour-reference slot, an ArUco marker with the reserved id
`color_ref.slot.marker_id` (same dictionary as the strips, not a strip id) and a box where the
colour reference is pasted (`color_ref.slot`: patch centre relative to the marker, size, patch
count). It lies next to the start of the front strip. The JSON carries a paste-ready
`color_ref.position` snippet (config is never written here).
Output: `calib/board/marker_strips_<dictionary>.pdf` and `..._<strip>_<sheet>.png`,
`..._color_slot.png`; JSON `files`, `sheets`, `ids`, `color_ref_position_snippet`.
On failure: a marker or the spacing does not fit the page -> exit code 4, nothing written.

Use: python -m calib.make_marker_strips --config config/config.json
"""

import math
from pathlib import Path

import cv2
import numpy as np

from calib import bed_markers as markers_mod
from calib import board as board_mod
from calib import session as session_mod
from calib.common import (
    EXIT_BAD_CONFIG,
    EXIT_OK,
    REPO_ROOT,
    ToolError,
    load,
    make_parser,
    run_cli,
)
from calib.make_board import MM_PER_INCH, NOTE, pdf_pages

TOOL = "make_marker_strips"
MARGIN_MM = 10.0  # unprinted edge of the sheet
TICK_MM, LABEL_MM = 10, 50


def sheets_for(ids: list[int], spacing: float, usable: float) -> list[list[int]]:
    per_sheet = int(usable // spacing)
    if per_sheet < 1:
        raise ToolError(EXIT_BAD_CONFIG, f"marker spacing {spacing} mm does not fit a sheet "
                                         f"({usable} mm usable)")
    return [ids[k:k + per_sheet] for k in range(0, len(ids), per_sheet)]


def render_sheet(block: dict, board_cfg: dict, strip: str, sheet_ids: list[int], first_index: int,
                 sheet_number: int, sheet_count: int) -> np.ndarray:
    """One A4 sheet of a strip (grey levels)."""
    px_per_mm = board_cfg["dpi"] / MM_PER_INCH
    page_w_mm, page_h_mm = board_cfg["page_mm"]
    side_mm, spacing = block["marker_mm_nominal"], block["spacing_mm_nominal"]
    if side_mm * 1.5 > spacing or side_mm * 3 > page_h_mm:
        raise ToolError(EXIT_BAD_CONFIG, f"markers of {side_mm} mm do not fit a spacing of {spacing} mm")

    def px(mm: float) -> int:
        return round(mm * px_per_mm)

    page = np.full((px(page_h_mm), px(page_w_mm)), 255, np.uint8)
    dictionary = markers_mod.aruco_dictionary(block["dictionary"])
    font = cv2.FONT_HERSHEY_SIMPLEX
    line_px = max(1, px(0.3))
    scale = cv2.getFontScaleFromHeight(font, px(3), line_px)
    # strip coordinate s (mm): 0 at the first marker centre of the strip
    s_start = (first_index - 0.5) * spacing
    s_end = s_start + len(sheet_ids) * spacing

    def page_x(s_mm: float) -> int:
        return px(MARGIN_MM + s_mm - s_start)

    centre_y = px(page_h_mm * 0.35)
    for k, marker_id in enumerate(sheet_ids):
        s_mm = (first_index + k) * spacing
        bits = dictionary.markerSize + 2
        image = cv2.aruco.generateImageMarker(dictionary, marker_id, bits * math.ceil(px(side_mm) / bits))
        image = cv2.resize(image, (px(side_mm), px(side_mm)), interpolation=cv2.INTER_AREA)
        left, top = page_x(s_mm) - image.shape[1] // 2, centre_y - image.shape[0] // 2
        page[top:top + image.shape[0], left:left + image.shape[1]] = image
        arrow_y0, arrow_y1 = top - px(2), top - px(8)
        cv2.arrowedLine(page, (page_x(s_mm), arrow_y0), (page_x(s_mm), arrow_y1), 0, line_px,
                        cv2.LINE_AA, tipLength=0.3)
        cv2.putText(page, "+y", (page_x(s_mm) + px(2), arrow_y0), font, scale, 0, line_px, cv2.LINE_AA)
        cv2.putText(page, f"id {marker_id}", (left, top + image.shape[0] + px(6)), font, scale, 0,
                    line_px, cv2.LINE_AA)
    # x ruler along the strip
    ruler_y = centre_y + px(side_mm / 2 + 14)
    cv2.line(page, (page_x(s_start), ruler_y), (page_x(s_end), ruler_y), 0, line_px)
    for s_mm in range(math.ceil(s_start / TICK_MM) * TICK_MM, math.floor(s_end) + 1, TICK_MM):
        long_tick = s_mm % LABEL_MM == 0
        cv2.line(page, (page_x(s_mm), ruler_y), (page_x(s_mm), ruler_y + px(4 if long_tick else 2)), 0, line_px)
        if long_tick:
            cv2.putText(page, f"{s_mm}", (page_x(s_mm) - px(2), ruler_y + px(9)), font, scale, 0,
                        line_px, cv2.LINE_AA)
    # cut marks at both sheet ends (butt the next sheet here, rulers continuing)
    for s_mm in (s_start, s_end):
        cv2.line(page, (page_x(s_mm), px(5)), (page_x(s_mm), px(page_h_mm - 5)), 0, line_px)
    # scale bar and labels
    bar_y = px(page_h_mm * 0.8)
    bar_x0 = px(MARGIN_MM + 5)
    bar_x1 = bar_x0 + px(board_cfg["scale_bar_mm"])
    cv2.line(page, (bar_x0, bar_y), (bar_x1, bar_y), 0, line_px)
    for x in (bar_x0, bar_x1):
        cv2.line(page, (x, bar_y - px(2)), (x, bar_y + px(2)), 0, line_px)
    cv2.putText(page, f"{board_cfg['scale_bar_mm']} mm   {NOTE}", (bar_x0, bar_y + px(7)), font, scale, 0,
                line_px, cv2.LINE_AA)
    cv2.putText(page, f"strip {strip}  sheet {sheet_number} of {sheet_count}  {block['dictionary']}  "
                      f"marker {side_mm} mm  spacing {spacing} mm  ruler 0 = first marker centre",
                (bar_x0, bar_y + px(14)), font, scale, 0, line_px, cv2.LINE_AA)
    return page


def check_slot(block: dict, slot: dict) -> None:
    """The slot marker id is free and the patch box keeps clear of the marker (5 mm)."""
    if slot["marker_id"] in markers_mod.all_ids(block):
        raise ToolError(EXIT_BAD_CONFIG, f"color_ref.slot.marker_id {slot['marker_id']} is a strip marker id")
    dictionary = markers_mod.aruco_dictionary(block["dictionary"])
    if slot["marker_id"] >= dictionary.bytesList.shape[0]:
        raise ToolError(EXIT_BAD_CONFIG, f"color_ref.slot.marker_id {slot['marker_id']} is not in "
                                         f"{block['dictionary']}")
    (ox, oy), (w, h) = slot["patch_offset_mm"], slot["patch_size_mm"]
    half = block["marker_mm_nominal"] / 2 + 5
    if abs(ox) - w / 2 < half and abs(oy) - h / 2 < half:
        raise ToolError(EXIT_BAD_CONFIG, "color_ref.slot: the patch box overlaps the slot marker; move "
                                         "patch_offset_mm away from the marker")


def render_slot(block: dict, board_cfg: dict, slot: dict) -> np.ndarray:
    """The colour-reference slot sheet: marker + paste box (dashed), with its id and the layout."""
    px_per_mm = board_cfg["dpi"] / MM_PER_INCH
    page_w_mm, page_h_mm = board_cfg["page_mm"]

    def px(mm: float) -> int:
        return round(mm * px_per_mm)

    page = np.full((px(page_h_mm), px(page_w_mm)), 255, np.uint8)
    side = block["marker_mm_nominal"]
    dictionary = markers_mod.aruco_dictionary(block["dictionary"])
    bits = dictionary.markerSize + 2
    marker = cv2.aruco.generateImageMarker(dictionary, slot["marker_id"], bits * math.ceil(px(side) / bits))
    marker = cv2.resize(marker, (px(side), px(side)), interpolation=cv2.INTER_AREA)
    cx, cy = px(MARGIN_MM + side), px(page_h_mm / 2)
    page[cy - marker.shape[0] // 2:cy - marker.shape[0] // 2 + marker.shape[0],
         cx - marker.shape[1] // 2:cx - marker.shape[1] // 2 + marker.shape[1]] = marker
    (ox, oy), (w, h) = slot["patch_offset_mm"], slot["patch_size_mm"]
    x0, y0 = cx + px(ox - w / 2), cy + px(oy - h / 2)
    x1, y1 = cx + px(ox + w / 2), cy + px(oy + h / 2)
    dash = px(3)
    for x in range(x0, x1, 2 * dash):
        cv2.line(page, (x, y0), (min(x + dash, x1), y0), 0, max(1, px(0.3)))
        cv2.line(page, (x, y1), (min(x + dash, x1), y1), 0, max(1, px(0.3)))
    for y in range(y0, y1, 2 * dash):
        cv2.line(page, (x0, y), (x0, min(y + dash, y1)), 0, max(1, px(0.3)))
        cv2.line(page, (x1, y), (x1, min(y + dash, y1)), 0, max(1, px(0.3)))
    for k in range(1, int(slot["patches"])):
        xs = x0 + round(k * (x1 - x0) / slot["patches"])
        cv2.line(page, (xs, y0), (xs, y1), 0, max(1, px(0.2)))
    font = cv2.FONT_HERSHEY_SIMPLEX
    scale = cv2.getFontScaleFromHeight(font, px(3), max(1, px(0.3)))
    cv2.putText(page, f"colour reference slot  id {slot['marker_id']}  {block['dictionary']}  marker {side} mm",
                (px(MARGIN_MM), px(MARGIN_MM + 5)), font, scale, 0, max(1, px(0.3)), cv2.LINE_AA)
    cv2.putText(page, f"paste the colour reference inside the dashed box ({w} x {h} mm, {slot['patches']} patch(es))",
                (px(MARGIN_MM), px(page_h_mm - MARGIN_MM - 5)), font, scale, 0, max(1, px(0.3)), cv2.LINE_AA)
    cv2.putText(page, "lay this sheet flat next to the start of the front strip, +y arrow side toward bed +y",
                (px(MARGIN_MM), px(page_h_mm - MARGIN_MM)), font, scale, 0, max(1, px(0.3)), cv2.LINE_AA)
    return page


def run(args) -> tuple[int, dict]:
    config = load(args.config)
    markers_mod.settings(config, measured=False)  # dictionary differs from the board, ids unique
    block, board_cfg = config["bed_markers"], config["calibration"]["board"]
    slot = config["color_ref"]["slot"]
    check_slot(block, slot)
    usable = board_cfg["page_mm"][0] - 2 * MARGIN_MM
    out_dir = args.out_dir or REPO_ROOT / "calib" / "board"
    pages, pngs, sheets = [], [], {}
    for strip in markers_mod.STRIPS:
        ids = block["strips"][strip]["ids"]
        groups = sheets_for(ids, block["spacing_mm_nominal"], usable)
        sheets[strip] = groups
        first = 0
        for number, group in enumerate(groups, start=1):
            pages.append(render_sheet(block, board_cfg, strip, group, first, number, len(groups)))
            pngs.append(out_dir / f"marker_strips_{block['dictionary']}_{strip}_{number}.png")
            first += len(group)
    pages.append(render_slot(block, board_cfg, slot))
    pngs.append(out_dir / f"marker_strips_{block['dictionary']}_color_slot.png")
    out_dir.mkdir(parents=True, exist_ok=True)
    pdf = out_dir / f"marker_strips_{block['dictionary']}.pdf"
    pdf.write_bytes(pdf_pages(pages, board_cfg["page_mm"]))
    for path, page in zip(pngs, pages):
        board_mod.write_image(path, page)
    session_mod.log(session_mod.session_root(config), TOOL, f"wrote {pdf} ({len(pages)} sheets)")
    return EXIT_OK, {
        "files": [pdf.as_posix(), *(p.as_posix() for p in pngs)],
        "dictionary": block["dictionary"],
        "sheets": sheets,
        "ids": markers_mod.all_ids(block),
        "marker_mm_nominal": block["marker_mm_nominal"],
        "spacing_mm_nominal": block["spacing_mm_nominal"],
        "print_note": NOTE,
        "color_ref_position_snippet": {"color_ref": {"position": {
            "strip": "front", "marker_id": slot["marker_id"], "marker_mm": block["marker_mm_measured"],
            "patch_offset_mm": slot["patch_offset_mm"], "patch_size_mm": slot["patch_size_mm"],
            "patches": slot["patches"]}}},
        "color_ref_note": "paste the snippet into config.json (marker_mm: the measured slot marker side; "
                          "null uses bed_markers.marker_mm_measured); config is not written here",
        "next": "print at 100 %, check the 100 mm bar, join the sheets of each strip at the cut marks "
                "with the rulers continuing, stick the strips flat along both long bed edges outside "
                "the pot rows (+y arrow toward bed +y), then measure: one marker side, each strip's "
                "y and the x of its first marker (docs/frames.md)",
    }


def main(argv: list[str] | None = None) -> int:
    parser = make_parser(TOOL, "Write the printable bed marker strips (PDF and PNG).")
    parser.add_argument("--out-dir", type=Path, help="default: calib/board/ in the repository")
    return run_cli(TOOL, parser, run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
