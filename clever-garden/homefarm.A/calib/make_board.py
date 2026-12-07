"""Write the ChArUco board as a one-page PDF and a PNG, ready to print.

Purpose: printable board with a scale bar and the "print at 100 %" note.
Input: config `calibration.board` (squares, nominal sizes, page size, dpi, scale bar length).
Output: `calib/board/<name>.pdf` and `.png`; JSON `files`, `square_mm_nominal`.
On failure: board does not fit the page -> exit code 4, nothing written.
Print the PDF (it carries the page size); the PNG has no size information.

Use: python -m calib.make_board --config config/config.json
"""

import zlib
from pathlib import Path

import cv2
import numpy as np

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

TOOL = "make_board"
MM_PER_INCH = 25.4
PDF_POINTS_PER_INCH = 72
NOTE = "print at 100 %, no fit-to-page"


def render_page(board_cfg: dict) -> np.ndarray:
    """White page (grey levels, `dpi` from config) with the board, the scale bar and the note."""
    px_per_mm = board_cfg["dpi"] / MM_PER_INCH
    page_w_mm, page_h_mm = board_cfg["page_mm"]
    board_w_mm = board_cfg["squares_x"] * board_cfg["square_mm_nominal"]
    board_h_mm = board_cfg["squares_y"] * board_cfg["square_mm_nominal"]
    margin_x_mm, margin_y_mm = (page_w_mm - board_w_mm) / 2, (page_h_mm - board_h_mm) / 2
    if margin_x_mm <= 0 or margin_y_mm <= 0 or board_cfg["scale_bar_mm"] > board_w_mm:
        raise ToolError(EXIT_BAD_CONFIG, f"board {board_w_mm} x {board_h_mm} mm does not fit the "
                                         f"page {page_w_mm} x {page_h_mm} mm with a margin")

    def px(mm: float) -> int:
        return round(mm * px_per_mm)

    # Render with a whole number of pixels per square, then resize to the exact printed size.
    square_px = int(np.ceil(board_cfg["square_mm_nominal"] * px_per_mm))
    board = board_mod.build_board(board_cfg)
    image = board.generateImage(
        (board_cfg["squares_x"] * square_px, board_cfg["squares_y"] * square_px), marginSize=0)
    image = cv2.resize(image, (px(board_w_mm), px(board_h_mm)), interpolation=cv2.INTER_AREA)

    page = np.full((px(page_h_mm), px(page_w_mm)), 255, np.uint8)
    x0, y0 = px(margin_x_mm), px(margin_y_mm)
    page[y0:y0 + image.shape[0], x0:x0 + image.shape[1]] = image

    # Scale bar and note sit in the middle of the margin below the board.
    line_px = max(1, px(margin_y_mm / 40))
    bar_y = y0 + image.shape[0] + px(margin_y_mm / 2)
    bar_x1 = x0 + px(board_cfg["scale_bar_mm"])
    tick = px(margin_y_mm / 8)
    cv2.line(page, (x0, bar_y), (bar_x1, bar_y), 0, line_px)
    for x in (x0, bar_x1):
        cv2.line(page, (x, bar_y - tick), (x, bar_y + tick), 0, line_px)
    text = f"{board_cfg['scale_bar_mm']} mm    {NOTE}    square {board_cfg['square_mm_nominal']} mm"
    scale = cv2.getFontScaleFromHeight(cv2.FONT_HERSHEY_SIMPLEX, px(margin_y_mm / 6), line_px)
    cv2.putText(page, text, (bar_x1 + tick * 2, bar_y + tick), cv2.FONT_HERSHEY_SIMPLEX, scale, 0,
                line_px, cv2.LINE_AA)
    return page


def pdf_bytes(page: np.ndarray, page_mm: list[float]) -> bytes:
    """Minimal one-page PDF holding `page` as a full-page grey image."""
    return pdf_pages([page], page_mm)


def pdf_pages(pages: list[np.ndarray], page_mm: list[float]) -> bytes:
    """Minimal PDF, one full-page grey image per page, all pages the same size."""
    width_pt, height_pt = (mm / MM_PER_INCH * PDF_POINTS_PER_INCH for mm in page_mm)
    content = f"q {width_pt:.3f} 0 0 {height_pt:.3f} 0 0 cm /Im0 Do Q".encode("ascii")
    count = len(pages)
    kids = " ".join(f"{3 + 3 * k} 0 R" for k in range(count))
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               f"<< /Type /Pages /Kids [{kids}] /Count {count} >>".encode("ascii")]
    for k, page in enumerate(pages):
        image_obj, content_obj = 4 + 3 * k, 5 + 3 * k
        data = zlib.compress(page.tobytes())
        objects += [
            (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width_pt:.3f} {height_pt:.3f}] "
             f"/Resources << /XObject << /Im0 {image_obj} 0 R >> >> /Contents {content_obj} 0 R >>"
             ).encode("ascii"),
            (f"<< /Type /XObject /Subtype /Image /Width {page.shape[1]} /Height {page.shape[0]} "
             f"/ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode /Length {len(data)} >>\n"
             ).encode("ascii") + b"stream\n" + data + b"\nendstream",
            f"<< /Length {len(content)} >>\nstream\n".encode("ascii") + content + b"\nendstream",
        ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode("ascii") + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii")
    out += b"".join(f"{offset:010d} 00000 n \n".encode("ascii") for offset in offsets)
    out += (f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
            ).encode("ascii")
    return bytes(out)


def run(args) -> tuple[int, dict]:
    config = load(args.config)
    board_cfg = config["calibration"]["board"]
    page = render_page(board_cfg)
    out_dir = args.out_dir or REPO_ROOT / "calib" / "board"
    out_dir.mkdir(parents=True, exist_ok=True)
    name = (f"charuco_{board_cfg['squares_x']}x{board_cfg['squares_y']}_"
            f"{board_cfg['square_mm_nominal']}mm_{board_cfg['dictionary']}")
    pdf, png = out_dir / f"{name}.pdf", out_dir / f"{name}.png"
    pdf.write_bytes(pdf_bytes(page, board_cfg["page_mm"]))
    board_mod.write_image(png, page)
    session_mod.log(session_mod.session_root(config), TOOL, f"wrote {pdf} and {png}")
    return EXIT_OK, {
        "files": [pdf.as_posix(), png.as_posix()],
        "square_mm_nominal": board_cfg["square_mm_nominal"],
        "marker_mm_nominal": board_cfg["marker_mm_nominal"],
        "scale_bar_mm": board_cfg["scale_bar_mm"],
        "print_note": NOTE,
        "next": "print the PDF, glue it on a flat stiff backing, measure one square with a ruler",
    }


def main(argv: list[str] | None = None) -> int:
    parser = make_parser(TOOL, "Write the printable ChArUco board (PDF and PNG).")
    parser.add_argument("--out-dir", type=Path, help="default: calib/board/ in the repository")
    return run_cli(TOOL, parser, run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
