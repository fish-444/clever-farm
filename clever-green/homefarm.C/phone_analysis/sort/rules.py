"""Automatic labels by source (rules, no model).

Two kinds of source rule:
- `rule`: a firm label (label_source rule_source), shown collapsed on the review page.
- `rule_proposal`: only a proposal from the source (for example board photos that may hold a
  stray photo). It never becomes the class; the owner confirms it on the review page.
Video and screenshot rules are always firm.
"""

from phone_analysis.sort.common import EXCLUDED_VIDEO


def rule_label(row: dict, source: dict, cfg: dict) -> tuple[str, str] | None:
    """(class, label_source) for one inventory row, or None when no firm rule applies.

    Order: video -> screenshot -> whole-source rule.
    """
    ext = row["ext"]
    if row["kind"] == "video":
        return EXCLUDED_VIDEO, "rule_ext"
    if row["kind"] != "image":
        return None
    shot = cfg.get("screenshot", {})
    width = int(row["width"]) if str(row.get("width", "")).isdigit() else None
    if (source.get("screenshot_rule") and ext in shot.get("ext", [])
            and width in shot.get("widths_px", [])):
        return "other", "rule_screenshot"
    if source.get("rule"):
        return source["rule"], "rule_source"
    return None


def rule_proposal(row: dict, source: dict, cfg: dict) -> str | None:
    """The source's class proposal for a photo that has no firm rule label, else None."""
    if row["kind"] == "image" and not rule_label(row, source, cfg):
        return source.get("rule_proposal")
    return None
