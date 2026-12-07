"""Truss detector Phase T0: a label page for a subset of photos, in its own folder, and the `unsure` tick."""

import json
from pathlib import Path

from phone_analysis import label_page
from phone_analysis.common import EXIT_BAD_CONFIG
from test_step2 import call, propose_demo, repo  # noqa: F401  (repo is a fixture)


def page_items(page: str) -> list[dict]:
    text = (Path(page).parent / "data.js").read_text(encoding="utf-8")
    return json.loads(text[len("window.LABEL_DATA = "):].rstrip().rstrip(";"))["items"]


def test_a_subset_page_goes_to_its_own_folder_and_keeps_the_same_human_folder(repo, capsys):
    propose_demo(repo, "foliage_leaf_mask", repo["session"], capsys)
    propose_demo(repo, "foliage_leaf_mask", repo["export"], capsys)
    cfg = ["--config", str(repo["config"]), "--task", "foliage_leaf_mask"]
    code, full = call(label_page, cfg, capsys)
    assert code == 0 and full["photos"] == 2
    before = (Path(full["page"]).parent / "data.js").read_bytes()

    code, pilot = call(label_page, cfg + ["--page-name", "page_pilot", "--key-contains", "plant_jpg"], capsys)
    assert code == 0 and pilot["photos"] == 1
    assert Path(pilot["page"]).parent.name == "page_pilot"
    assert all("plant_jpg" in item["key"] for item in page_items(pilot["page"]))
    assert pilot["human_dir"] == full["human_dir"]
    assert (Path(full["page"]).parent / "data.js").read_bytes() == before       # the full page is untouched


def test_a_page_name_outside_the_task_folder_is_refused(repo, capsys):
    propose_demo(repo, "foliage_leaf_mask", repo["export"], capsys)
    cfg = ["--config", str(repo["config"]), "--task", "foliage_leaf_mask"]
    for bad in ("human", "../page", "page/x"):
        assert call(label_page, cfg + ["--page-name", bad], capsys)[0] == EXIT_BAD_CONFIG


def test_the_page_template_has_the_unsure_tick_for_tomato_boxes():
    html = label_page.TEMPLATE.read_text(encoding="utf-8")
    assert "unsure: false" in html and "ans.unsure=this.checked" in html


def test_the_page_asks_for_a_canopy_box_on_every_plant():
    html = label_page.TEMPLATE.read_text(encoding="utf-8")
    assert "모든 포기에 하나씩" in html and "적어도 가운데 포기" not in html     # decision C27
