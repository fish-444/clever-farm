"""alocasia-farm's tests of the centre-plant rule, run against the port in phone_analysis.centre_plant.

Source: alocasia-farm `test_grouping.py` and `test_vision_postprocess.py`
(https://github.com/fish-444/non-competitive, commit df594ffe2350d87c10367b1024111faea20cb1d3).
Each test body is copied unchanged (comments and messages stay Korean), with `main` bound to the
port. Left out, each marked `# not ported:` at its place: the lines that call the top-view grouping
(`group_leaves`), `analyze_metrics`, or the colour-score advice, none of which this flow has.
"""

import phone_analysis.centre_plant as main
from phone_analysis.centre_plant import focus_on_center_canopy


def n_leaves(group):
    """무리의 잎 수. 캐노피 박스는 크기 등급용으로 같이 실려 오므로 뺀다."""
    from phone_analysis.centre_plant import NON_LEAF
    return sum(1 for b in group if b["cls"].lower() not in NON_LEAF)


def box(cx, cy, w, h, cls="leaf"):
    return {"cls": cls, "conf": 0.9,
            "x1": cx - w / 2, "y1": cy - h / 2, "x2": cx + w / 2, "y2": cy + h / 2,
            "area": w * h}


def test_a_canopy_sitting_inside_another_keeps_its_own_leaves():
    """캐노피가 캐노피 안에 들어앉으면 안쪽이 임자다 — 바깥에서는 뺀다."""
    outer = box(600, 500, 1000, 600, cls="canopy")      # 100~1100 × 200~800
    inner = box(800, 500, 200, 200, cls="canopy")       # 700~900 × 400~600
    outer_leaf = box(300, 400, 120, 120)                # 바깥에만
    inner_leaf = box(800, 500, 120, 120)                # 안쪽에 (바깥에도 들어감)

    # not ported: the group_leaves (top-view) half; the same ownership is checked through owner_of_each
    assert main.owner_of_each([outer_leaf, inner_leaf], [outer, inner]) == [0, 1]

    assert main._nested_pairs([outer, inner]) == {0: [1]}


def test_side_by_side_canopies_split_by_how_fully_they_wrap_the_leaf():
    """나란히 걸친 캐노피 사이에서는 잎을 더 온전히 감싼 쪽이 임자다."""
    left = box(500, 550, 600, 300, cls="canopy")        # 200~800
    right = box(1000, 550, 600, 300, cls="canopy")      # 700~1300
    assert main._nested_pairs([left, right]) == {}, "나란히 걸친 것이어야 한다"

    leaf = box(700, 550, 300, 100)                      # 550~850, 중심은 양쪽 다 안
    # not ported: the group_leaves (top-view) half; the left canopy covers 250/300 of the leaf, the right 150/300
    assert main.owner_of_each([leaf], [left, right]) == [0]


# ── 개별 사진: 가운데 포기만 ──────────────────────────────────────────────
W = H = 1000


def test_only_the_center_plant_survives_in_a_closeup():
    """가운데 캐노피와 거기 딸린 잎만 남는다 — 옆 포기는 캐노피째 버린다."""
    boxes = [box(500, 500, 400, 400, cls="canopy"),          # 찍으려던 포기
             box(480, 480, 80, 80), box(560, 540, 80, 80),   # 그 안의 잎
             box(80, 80, 300, 300, cls="canopy"),            # 왼쪽 위 옆 포기
             box(80, 80, 90, 90), box(150, 120, 90, 90),     # 옆 포기의 잎
             box(950, 950, 60, 60)]                          # 멀리 떨어진 잎
    kept = focus_on_center_canopy(boxes, W, H)
    canopies = [b for b in kept if b["cls"] == "canopy"]
    assert len(canopies) == 1 and canopies[0]["x1"] == 300, canopies
    assert n_leaves(kept) == 2, [b["cls"] for b in kept]
    # not ported: assert analyze_metrics(kept, W * H)["leaf_count"] == 2


def test_a_leaf_just_outside_the_center_canopy_still_counts():
    """캐노피 박스가 잎 끝을 자르므로, 붙어 있는 잎은 이 포기 것으로 본다."""
    boxes = [box(500, 500, 400, 400, cls="canopy"),   # x 300~700
             box(720, 500, 60, 60)]                   # 20px 밖 (제 크기의 절반보다 가깝다)
    assert n_leaves(focus_on_center_canopy(boxes, W, H)) == 1


def test_a_closeup_drops_leaves_of_a_canopy_nested_inside_the_center_one():
    """가운데 캐노피 안에 옆 포기 캐노피가 들어앉으면, 그 잎까지 세면 안 된다.

    탑뷰와 같은 규칙(_canopy_owner)을 쓴다. 개별 사진 경로가 가운데 캐노피
    하나만 보고 판정하던 시절에는 안쪽 포기의 잎을 통째로 흡수했다.
    """
    center = box(500, 500, 800, 800, cls="canopy")      # 100~900
    inner = box(750, 700, 200, 200, cls="canopy")       # 650~850 × 600~800
    mine = [box(300, 300, 100, 100), box(400, 550, 100, 100)]
    theirs = [box(750, 700, 80, 80)]                    # 안쪽 캐노피 것

    assert main._nested_pairs([center, inner]) == {0: [1]}
    kept = focus_on_center_canopy([center, inner] + mine + theirs, W, H)
    assert n_leaves(kept) == 2, [b["cls"] for b in kept]
    assert not any(b is theirs[0] for b in kept), "안쪽 포기 잎이 섞였다"


def test_both_paths_share_the_same_ownership_rule():
    """탑뷰와 개별 사진이 같은 규칙으로 임자를 가려야 한다 — 갈리면 한쪽이 틀린다."""
    center = box(500, 500, 800, 800, cls="canopy")
    inner = box(750, 700, 200, 200, cls="canopy")
    mine = box(300, 300, 100, 100)
    theirs = box(750, 700, 80, 80)
    scene = [center, inner, mine, theirs]

    # not ported: the group_leaves (top-view) half; owner_of_each is the same rule for every canopy
    assert main.owner_of_each([mine, theirs], [center, inner]) == [0, 1]

    # 개별 사진 — 가운데 포기 잎만
    kept = focus_on_center_canopy(scene, W, H)
    assert n_leaves(kept) == 1 and any(b is mine for b in kept), kept


def test_a_far_leaf_is_dropped_even_without_a_neighbour_canopy():
    boxes = [box(500, 500, 200, 200, cls="canopy"),   # x 400~600
             box(950, 950, 60, 60)]                   # 한참 떨어짐
    assert n_leaves(focus_on_center_canopy(boxes, W, H)) == 0


def test_the_canopy_holding_the_center_wins_over_a_closer_one():
    """가운데를 품은 캐노피가 있으면, 중심이 더 가까운 작은 옆 포기보다 우선한다."""
    big = box(500, 500, 900, 900, cls="canopy")       # 가운데를 품는다
    near = box(520, 520, 80, 80, cls="canopy")        # 중심은 더 가깝지만 가운데를 못 품음
    near["x1"], near["y1"], near["x2"], near["y2"] = 560, 560, 640, 640
    kept = focus_on_center_canopy([big, near], W, H)
    canopies = [b for b in kept if b["cls"] == "canopy"]
    assert len(canopies) == 1 and canopies[0] is big, canopies


# ── 근접 촬영에서 배경 화분 걸러내기 ──────────────────────────────────────
def _focus_scene(blur_background=True):
    """주인공 잎 4장(또렷) + 배경 잎 2장, 캐노피는 프레임을 거의 덮는다."""
    from PIL import Image, ImageDraw, ImageFilter

    def bx(x1, y1, x2, y2, cls="leaf"):
        return {"cls": cls, "conf": 0.9, "x1": x1, "y1": y1, "x2": x2, "y2": y2,
                "area": float((x2 - x1) * (y2 - y1))}

    subject = [bx(300, 150, 520, 380), bx(120, 420, 420, 720),
               bx(560, 400, 880, 700), bx(430, 120, 620, 300)]
    bg = [bx(60, 60, 220, 200), bx(800, 60, 960, 220)]
    canopy = bx(50, 50, 970, 760, cls="canopy")

    img = Image.new("RGB", (1000, 1000), (30, 45, 35))
    d = ImageDraw.Draw(img)
    for b in subject + bg:
        d.rounded_rectangle([b["x1"], b["y1"], b["x2"], b["y2"]], radius=30, fill=(55, 130, 65))
        for i in range(int(b["x1"]), int(b["x2"]), 9):
            d.line([(i, b["y1"]), (i, b["y2"])], fill=(70, 150, 80), width=2)
        for j in range(int(b["y1"]), int(b["y2"]), 9):
            d.line([(b["x1"], j), (b["x2"], j)], fill=(40, 110, 55), width=2)
    if blur_background:
        mask = Image.new("L", (1000, 1000), 0)
        md = ImageDraw.Draw(mask)
        for b in bg:
            md.rounded_rectangle([b["x1"] - 12, b["y1"] - 12, b["x2"] + 12, b["y2"] + 12],
                                 radius=30, fill=255)
        img = Image.composite(img.filter(ImageFilter.GaussianBlur(9)), img, mask)
    return [canopy] + subject + bg, img


def test_blurred_background_plants_are_not_counted():
    """근접 촬영에서 뒤쪽 화분 잎이 캐노피 안에 걸쳐 들어와도 세면 안 된다.

    위치·크기로는 못 가른다 — 캐노피가 프레임을 거의 덮으니 배경 잎도 그 안이다.
    주인공은 초점이 맞고 배경은 날아간다는 차이로 가른다.
    """
    scene, img = _focus_scene(blur_background=True)
    kept = focus_on_center_canopy(scene, 1000, 1000, img, 1.0)
    assert n_leaves(kept) == 4, n_leaves(kept)


def test_an_all_sharp_photo_loses_nothing():
    """전부 초점이 맞은 사진에서는 아무것도 안 버린다 — 잘못 버리느니 다 센다."""
    scene, img = _focus_scene(blur_background=False)
    kept = focus_on_center_canopy(scene, 1000, 1000, img, 1.0)
    assert n_leaves(kept) == 6, n_leaves(kept)


def test_without_an_image_the_focus_check_is_skipped():
    """탑뷰 경로는 이미지를 안 넘긴다 — 그때는 이 판정이 아예 안 돈다."""
    scene, _ = _focus_scene(blur_background=True)
    assert n_leaves(focus_on_center_canopy(scene, 1000, 1000)) == 6


def test_without_a_canopy_nothing_is_dropped():
    """캐노피를 못 잡으면 고를 기준이 없다 — 잘못 버리느니 예전처럼 다 센다."""
    boxes = [box(100, 100, 60, 60), box(900, 900, 60, 60)]
    assert focus_on_center_canopy(boxes, W, H) == boxes


def test_topview_keeps_every_canopy_while_a_closeup_keeps_one():
    """두 경로가 반대로 동작해야 한다 — 섞이면 한쪽이 통째로 틀린다."""
    scene = [box(300, 300, 300, 300, cls="canopy"), box(300, 300, 60, 60),
             box(500, 500, 300, 300, cls="canopy"), box(500, 500, 60, 60),
             box(800, 800, 300, 300, cls="canopy"), box(800, 800, 60, 60)]

    # not ported: the group_leaves (top-view) half

    # 개별 사진 — 가운데(500,500) 포기 하나만
    kept = focus_on_center_canopy(scene, W, H)
    assert len([b for b in kept if b["cls"] == "canopy"]) == 1, kept
    assert n_leaves(kept) == 1, kept


def test_color_score_advises_the_owner_but_never_decides_it():
    """색·겹침 점수는 자문이다. 임자는 '안쪽이 임자' 규칙이 정한다."""
    def vbox(x=100, y=100, w=100, h=100, cls='leaf'):  # test_vision_postprocess.box without the colour features
        return dict(x1=x-w/2, y1=y-h/2, x2=x+w/2, y2=y+h/2, area=w*h, cls=cls, conf=.9)

    leaf = vbox()
    low_coverage = vbox(x=80, w=45, h=100, cls='canopy')
    crossing = vbox(x=155, w=100, h=100, cls='canopy')
    # not ported: assert associate_leaf(leaf, [low_coverage, crossing]) == 1 (the colour-score advice)

    owner = main._canopy_owner(leaf, [low_coverage, crossing], [0], {})
    assert owner == 0, '중심을 품은 캐노피가 임자여야 합니다'
    # not ported: _note_association_advice


# ── new in homefarm.C: `select` (reasons and the no-canopy flag) ──────────
def obj(cx, cy, w, h, cls="leaf"):
    return {"cls": cls, "box": [cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2]}


def test_select_gives_a_reason_for_every_dropped_object():
    objects = [obj(500, 500, 400, 400, "canopy"), obj(480, 480, 80, 80), obj(560, 540, 80, 80, "truss"),
               obj(80, 80, 300, 300, "canopy"), obj(80, 80, 90, 90), obj(950, 950, 60, 60)]
    out = main.select(objects, (W, H))
    assert out["canopy"] == 0 and out["flag"] is None
    assert [d["kept"] for d in out["decisions"]] == [True, True, True, False, False, False]
    assert [d["reason"] for d in out["decisions"]] == [None, None, None, main.OTHER_CANOPY,
                                                       main.IN_OTHER_CANOPY, main.FAR_FROM_CENTRE_CANOPY]


def test_select_counts_a_photo_without_a_canopy_whole_and_flags_it():
    out = main.select([obj(100, 100, 60, 60), obj(900, 900, 60, 60, "truss")], (W, H))
    assert out["canopy"] is None and out["flag"] == "no_canopy_all_counted"
    assert all(d["kept"] for d in out["decisions"])


def test_select_names_the_focus_filter_and_zero_turns_it_off():
    scene, img = _focus_scene(blur_background=True)
    objects = [{"cls": b["cls"], "box": [b["x1"], b["y1"], b["x2"], b["y2"]]} for b in scene]
    reasons = [d["reason"] for d in main.select(objects, (1000, 1000), image=img)["decisions"]]
    assert reasons.count(main.OUT_OF_FOCUS) == 2
    off = main.select(objects, (1000, 1000), {"leaf_focus_min": 0}, image=img)
    assert all(d["kept"] for d in off["decisions"])
