"""The counted / discarded overlay: what was kept for the centre plant and what was dropped.

Colours and meaning follow alocasia-farm `main._draw_boxes` and `BOX_COLORS` (lines 1588-1618,
commit df594ff): the chosen canopy thick orange, kept leaves by stage (mature green, old yellow,
shoot sky blue; no stage = green), dropped objects thin faint grey. Trusses get their own colour.
The label pages draw with the same table (`COLOURS` is written into each page's data file).
"""

from PIL import Image, ImageDraw

COLOURS = {
    "canopy": (255, 150, 40),
    "shoot": (90, 220, 255),
    "old": (240, 210, 60),
    "mature": (90, 230, 120),
    "truss": (255, 70, 200),
    "dropped": (150, 150, 150),
}
# COMMON section 2.1 (rev 6): when several canopies are analysed, each gets its own colour and its canopy_id.
# The n-th canopy of the photo takes the n-th colour; a single analysed canopy stays orange (alocasia-farm).
CANOPY_COLOURS = [(255, 150, 40), (70, 130, 255), (170, 110, 255), (190, 120, 70), (235, 235, 235), (40, 180, 170)]
DROPPED_ALPHA = 110  # as alocasia-farm
FILL_ALPHA = 60
THUMB_PX = 520  # alocasia-farm drew 1 / 2 / 3 px lines on a 520 px thumbnail; widths scale from that


def colour_of(obj: dict) -> tuple[int, int, int]:
    if obj["cls"] in ("canopy", "truss"):
        return COLOURS[obj["cls"]]
    return COLOURS.get(obj.get("stage") or "mature", COLOURS["mature"])


def draw(image: Image.Image, objects: list[dict], max_side_px: int) -> Image.Image:
    """The photo, shrunk to `max_side_px`, with every object of a proposal drawn on it.

    objects: proposal objects (`cls`, `stage`, `box`, `polygons`, `centre_plant.kept`).
    """
    out = image.convert("RGB")
    out.thumbnail((max_side_px, max_side_px))
    scale = out.width / image.width
    unit = max(1, round(max(out.size) / THUMB_PX))
    pen = ImageDraw.Draw(out, "RGBA")

    def shape(obj: dict, outline: tuple, fill: tuple | None, width: int) -> None:
        if obj.get("polygons"):
            for polygon in obj["polygons"]:
                points = [(x * scale, y * scale) for x, y in polygon]
                if fill:
                    pen.polygon(points, fill=fill)
                pen.line(points + points[:1], fill=outline, width=width)
        else:
            x1, y1, x2, y2 = (v * scale for v in obj["box"])
            pen.rectangle([x1, y1, x2, y2], outline=outline, width=width)

    kept = [o for o in objects if o["centre_plant"]["kept"]]
    canopy_order = [o["id"] for o in objects if o["cls"] == "canopy"]
    several = sum(o["cls"] == "canopy" for o in kept) > 1
    for obj in objects:  # dropped first, so that they lie underneath
        if not obj["centre_plant"]["kept"]:
            shape(obj, COLOURS["dropped"] + (DROPPED_ALPHA,), None, unit)
    for obj in kept:
        colour = colour_of(obj)
        if obj["cls"] == "canopy":  # the centre plant's canopy thick; other analysed canopies (scope all_canopies) thinner
            if several:
                colour = CANOPY_COLOURS[canopy_order.index(obj["id"]) % len(CANOPY_COLOURS)]
            shape(obj, colour + (255,), None, (3 if obj["centre_plant"].get("is_centre", True) else 2) * unit)
            if several:
                x, y = obj["box"][0] * scale + 2 * unit, obj["box"][1] * scale + 2 * unit
                left, top, right, bottom = pen.textbbox((x, y), obj["id"])
                pen.rectangle([left - unit, top - unit, right + unit, bottom + unit], fill=(0, 0, 0, 170))
                pen.text((x, y), obj["id"], fill=colour + (255,))
        else:
            shape(obj, colour + (255,), colour + (FILL_ALPHA,), 2 * unit)
    return out
