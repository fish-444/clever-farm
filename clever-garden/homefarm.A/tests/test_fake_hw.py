from pathlib import Path

from pi.hw.fake import FakeCamera, FakeLampSwitch, FakeSensor

IMAGES = Path(__file__).resolve().parent / "fixtures" / "images"


def test_fake_camera_returns_image():
    files = sorted(IMAGES.glob("*.jpg"))
    assert len(files) == 2
    for file in files:
        image = FakeCamera(file).capture()
        assert image.ndim == 3 and image.size > 0


def test_fake_sensor_returns_numbers():
    assert FakeSensor(temp_c=24.5, rh_pct=60.0).read() == (24.5, 60.0)


def test_fake_lamp_records_state():
    lamp = FakeLampSwitch()
    assert lamp.is_on() is False
    lamp.set(True)
    assert lamp.is_on() is True
    lamp.set(False)
    assert lamp.is_on() is False
    assert lamp.history == [True, False]
