import json

import pytest
from PIL import Image, ImageDraw

from analysis.vision_postprocess import (
    EnhancedDetector, associate_leaf, color_aware_dedupe, duplicate_analysis,
    enrich_boxes, extract_color_features,
)


def box(x=100, y=100, w=100, h=100, cls='leaf', color=(40, 130, 50), conf=.9):
    b = dict(x1=x-w/2, y1=y-h/2, x2=x+w/2, y2=y+h/2,
             area=w*h, cls=cls, conf=conf)
    if color is not None:
        features, mask = extract_color_features(Image.new('RGB', (20, 20), color))
        b.update(mask)
        b['color_features'] = features
    return b


def test_a_matching_geometry_and_color_removes_lower_confidence():
    a, b = box(conf=.7), box(x=101, conf=.95, cls='old leaf')
    debug = []
    assert color_aware_dedupe([a, b], diagnostics=debug) == [b]
    assert debug[0]['decision'] == 'DUPLICATE'
    assert debug[0]['duplicate_score'] > .88
    json.dumps(debug, allow_nan=False)


def test_b_high_iou_but_shifted_centers_keeps_both():
    a, b = box(), box(x=110)
    assert duplicate_analysis(a, b)['iou'] > .8
    assert len(color_aware_dedupe([a, b])) == 2


def test_c_high_iou_but_different_color_keeps_both():
    a, b = box(), box(color=(100, 200, 20))
    assert duplicate_analysis(a, b)['iou'] == 1
    assert len(color_aware_dedupe([a, b])) == 2


def test_d_ambiguous_canopy_uses_spatial_and_color(monkeypatch):
    leaf = box(x=110)
    canopies = [box(w=200, h=200, cls='canopy', color=(100, 200, 20)),
                box(x=120, w=200, h=200, cls='canopy')]
    debug = []
    assert associate_leaf(leaf, canopies, diagnostics=debug) == 1
    assert leaf['assigned_canopy_id'] == 'canopy-1'
    assert debug[0]['candidates'][0]['spatial_score'] == debug[0]['candidates'][1]['spatial_score']
    assert leaf['association_score'] > .8
    monkeypatch.setenv('ASSOC_COLOR_WEIGHT', '0')
    assert associate_leaf(leaf, canopies) == 0  # Deterministic tie without color.
    monkeypatch.setenv('ASSOC_MIN_SCORE', '1')
    assert associate_leaf(leaf, canopies) is None
    assert leaf['assigned_canopy_id'] is None


def test_e_canopies_never_suppressed_even_across_images():
    a, b = box(cls='canopy'), box(cls='canopy')
    a['source_image'], b['source_image'] = 0, 1
    assert color_aware_dedupe([a, b], cross_source_only=True) == [a, b]
    import main
    leaf = box()
    groups = main.group_by_canopies_indexed([leaf], [a, b], [main.leaf_features(None, leaf)])
    assert len(groups) == 2
    assert sum(sum(x['cls'] == 'leaf' for x in g) for g in groups) == 1


@pytest.mark.parametrize('mode', ['missing', 'fallback', 'invalid'])
def test_unreliable_color_cannot_remove_leaf(mode):
    a, b = box(), box()
    if mode == 'missing':
        b.pop('color_features')
    elif mode == 'fallback':
        b['mask_reliable'] = False
    else:
        b['color_features']['valid'] = False
    assert len(color_aware_dedupe([a, b])) == 2


def test_shape_disagreement_is_a_veto():
    a, b = box(), box(w=112)
    assert duplicate_analysis(a, b)['iou'] > .8
    assert len(color_aware_dedupe([a, b], iou_threshold=.8)) == 1
    b = box(w=120)
    assert duplicate_analysis(a, b)['iou'] > .8
    assert len(color_aware_dedupe([a, b])) == 2


def test_foreground_excludes_background_and_marks_fallback():
    image = Image.new('RGB', (80, 80), 'white')
    ImageDraw.Draw(image).rectangle((20, 20, 59, 59), fill=(40, 130, 50))
    features, mask = extract_color_features(image)
    assert features['mean_rgb'] == [40., 130., 50.]
    assert mask['mask_reliable'] and mask['mask_ratio'] == .25
    _, empty = extract_color_features(Image.new('RGB', (80, 80), 'white'))
    assert not empty['mask_reliable']


def test_detection_pipeline_preserves_stage_and_integrates_dedupe():
    import main
    class Detector:
        def detect(self, image):
            return [box(cls='old leaf', color=None), box(x=101, conf=.7, color=None)], 40000
    image = Image.new('RGB', (200, 200), (40, 130, 50))
    boxes, area = main.detect_boxes(image, EnhancedDetector(Detector()))
    assert len(boxes) == 1 and boxes[0]['cls'] == 'old leaf'
    assert 'final_stage' not in boxes[0] and area == 40000


def test_cross_image_dedupe_preserves_source_and_order():
    a, b, c = box(), box(conf=.8), box(x=180)
    a['source_image'], b['source_image'], c['source_image'] = 0, 1, 1
    assert color_aware_dedupe([c, a, b], cross_source_only=True) == [c, a]
    b['source_image'] = 0
    assert len(color_aware_dedupe([a, b], cross_source_only=True)) == 2


def test_association_is_scale_invariant_and_rejects_far_color_match():
    leaf, canopy = box(), box(w=200, h=200, cls='canopy')
    associate_leaf(leaf, [canopy])
    score = leaf['association_score']
    for b in (leaf, canopy):
        for key in ('x1', 'y1', 'x2', 'y2'):
            b[key] *= 3
    associate_leaf(leaf, [canopy])
    assert leaf['association_score'] == pytest.approx(score)
    assert associate_leaf(box(x=1000), [canopy]) is None


def test_runtime_threshold_and_json_logging(monkeypatch, caplog):
    monkeypatch.setenv('OVERLAP_DEBUG', '1')
    monkeypatch.setenv('LEAF_DUP_CENTER_FRAC', '0')
    assert len(color_aware_dedupe([box(), box(x=101)])) == 2
    record = json.loads(caplog.records[-1].message)
    assert record['decision'] == 'KEEP BOTH'
    monkeypatch.setenv('LEAF_DUP_CENTER_FRAC', 'nan')
    assert len(color_aware_dedupe([box(), box(x=101)])) == 1


def test_invalid_boxes_have_no_foreground_evidence():
    boxes = enrich_boxes(Image.new('RGB', (20, 20)), [box(x=1000), box(w=0)])
    assert all(not b['color_features']['valid'] for b in boxes)
    assert len(color_aware_dedupe(boxes)) == 2


@pytest.mark.parametrize('wrapped', [False, True])
def test_resized_detector_coordinates_sample_correct_original_pixels(wrapped):
    import main

    class ResizedDetector:
        def detect(self, image):
            # Detection coordinates belong to a 100x50 image (original is 200x100).
            return [box(x=70, y=25, w=20, h=20, color=None)], 5000

    image = Image.new('RGB', (200, 100), (100, 200, 20))
    ImageDraw.Draw(image).rectangle((100, 0, 199, 99), fill=(40, 130, 50))
    detector = EnhancedDetector(ResizedDetector()) if wrapped else ResizedDetector()
    boxes, area = main.detect_boxes(image, detector)
    assert boxes[0]['color_features']['mean_rgb'] == [40., 130., 50.]
    assert boxes[0]['bbox_center_norm'] == [.7, .5]
    assert boxes[0]['x1'] == 60 and boxes[0]['x2'] == 80  # Provider geometry preserved.
    assert area == 5000


def test_missing_candidate_color_cannot_inflate_its_rank():
    leaf = box()
    known = box(w=200, h=200, cls='canopy')
    known['color_features']['mean_lab'][0] += 3
    missing = box(w=200, h=200, cls='canopy', color=None)
    debug = []
    assert associate_leaf(leaf, [known, missing], diagnostics=debug) == 0
    assert debug[0]['effective_weights'] == {'spatial': 1., 'color': 0.}
    assert debug[0]['color_fallback'] == 'missing_candidate_color'
    assert debug[0]['candidates'][0]['association_score'] == debug[0]['candidates'][1]['association_score']


def test_ineligible_missing_color_does_not_disable_valid_candidate_color():
    leaf = box()
    wrong = box(w=200, h=200, cls='canopy', color=(100, 200, 20))
    right = box(w=200, h=200, cls='canopy')
    far = box(x=1000, cls='canopy', color=None)
    debug = []
    assert associate_leaf(leaf, [wrong, right, far], diagnostics=debug) == 1
    assert debug[0]['effective_weights'] == {'spatial': .7, 'color': .3}
    assert debug[0]['color_fallback'] is None


@pytest.mark.parametrize('with_leaf', [False, True])
def test_grouping_keeps_overlapping_unassigned_canopy_with_low_confidence(with_leaf):
    """겹쳐 있다는 이유만으로는 빈 캐노피를 남기지 않는다 — 확신도를 본다.

    코덱스 구현은 '다른 캐노피와 겹치기만 하면 남긴다'였는데, 그 규칙을
    받지 않기로 했다. 여기 장면은 같은 자리에 캐노피가 둘(확신도 .9 와 .5)인,
    같은 포기를 두 번 잡은 모양이다. 확신도 .5 는 CANOPY_EMPTY_CONF 아래라
    떨어진다. 겹침만으로 남기면 이런 오탐 캐노피가 화분 수를 부풀린다 —
    실제 사진에서 캐노피 10개가 5개로 정리됐던 게 이 자리다(bench_real.py).

    자문 점수는 잎에 남으니, 나중에 라벨로 어느 쪽이 맞는지 세어 볼 수 있다.
    """
    import main
    a = box(w=200, h=200, cls='canopy')
    b = box(w=200, h=200, cls='canopy', conf=.5)
    scene = [a, b] + ([box()] if with_leaf else [])
    groups, _ = main.group_plants(scene)
    if not with_leaf:
        # 잎이 하나도 안 잡히면 무리를 만들지 않는다. 캐노피만 있는 사진을
        # 어떻게 다룰지는 아직 안 정한 자리다 — 정해지면 여기가 바뀐다.
        assert groups == []
        return
    assert len(groups) == 1
    kept = {id(x) for g in groups for x in g if x['cls'] == 'canopy'}
    assert kept == {id(a)}, '확신도 낮은 겹친 캐노피가 살아남았습니다'
    assert sum(x['cls'] == 'leaf' for g in groups for x in g) == 1


def test_color_score_advises_the_owner_but_never_decides_it():
    """색·겹침 점수는 자문이다. 임자는 '안쪽이 임자' 규칙이 정한다.

    두 방식이 엇갈리도록 꾸민 장면이다 — 잎 중심은 A 안에 있는데, B 가
    합산 점수는 더 높다. 코덱스 구현은 B 를 골랐지만 그 규칙은 받지 않았다.
    옆 포기의 캐노피가 큰 캐노피 안에 들어앉는 일이 잦고, 그때 점수로 고르면
    옆 포기 잎까지 흡수해 잎 수가 부푼다.

    대신 엇갈린 사실을 잎에 적어 둔다. 검증 데이터가 생기면 assoc_disagrees
    가 붙은 잎만 모아 어느 쪽이 맞았는지 바로 셀 수 있다 — 그때 규칙을
    바꾸면 된다. 지금 바꾸면 근거 없이 바꾸는 것이다.
    """
    import main
    leaf = box()
    low_coverage = box(x=80, w=45, h=100, cls='canopy', color=(100, 200, 20))
    crossing = box(x=155, w=100, h=100, cls='canopy')
    assert associate_leaf(leaf, [low_coverage, crossing]) == 1, '자문은 B 를 고른다'

    owner = main._canopy_owner(leaf, [low_coverage, crossing], [0], {})
    assert owner == 0, '중심을 품은 캐노피가 임자여야 합니다'

    main._note_association_advice(leaf, owner, [low_coverage, crossing])
    assert leaf['assoc_advice'] == 1
    assert leaf['assoc_disagrees'] is True


def test_duplicate_debug_explains_failed_gate():
    record = duplicate_analysis(box(), box(x=110))
    assert record['decision'] == 'KEEP BOTH'
    assert 'center' in record['failed_checks']
    assert record['thresholds']['center_max'] == .08
    json.dumps(record, allow_nan=False)


def test_foreground_standard_deviation_keeps_existing_statistics():
    image = Image.new('RGB', (20, 20), (40, 130, 50))
    ImageDraw.Draw(image).rectangle((10, 0, 19, 19), fill=(80, 170, 90))
    features, mask = extract_color_features(image)
    assert mask['mask_reliable']
    assert features['mean_rgb'] == [60., 150., 70.]
    assert features['std_rgb'] == [20., 20., 20.]


if __name__ == "__main__":
    # 저장소 관례는 `python3 test_xxx.py` 로 도는 것이다. 이 파일만 그 블록이
    # 없어서, 그냥 실행하면 아무것도 안 돌고 조용히 끝났다 — 시험이 24개나
    # 있는데 통과한 줄 알기 딱 좋다. pytest.mark.parametrize 를 쓰므로
    # pytest 가 있으면 그쪽에 넘기고, 없으면 인자 없는 것만 직접 돈다.
    import inspect
    import sys

    try:
        sys.exit(pytest.main([__file__, "-q"]))
    except ImportError:                     # pytest 가 없는 환경
        ran = 0
        for name, fn in sorted(globals().items()):
            if not name.startswith("test_") or not callable(fn):
                continue
            if inspect.signature(fn).parameters:
                print(f"  – {name} (pytest 필요, 건너뜀)")
                continue
            fn()
            ran += 1
            print(f"  ✔ {name}")
        print(f"\n{ran}개 통과")
