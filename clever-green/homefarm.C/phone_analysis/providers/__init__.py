"""Detector providers: the layer that finds objects, so that the model behind it can be swapped.

Pattern from alocasia-farm `providers/__init__.py` (commit df594ff): one file per provider, one
method. Extended here to return masks:

    provider.detect(image, prompts=None) -> {"boxes": [...], "masks": [...], "img_size": (width, height)}

- `image`: a PIL image, EXIF orientation already applied (`common.read_image`).
- `prompts`: boxes given to the provider (only `sam_box_prompt` and `demo` use them), same dict
  form as `boxes`.
- `boxes`: `{"cls", "conf", "x1", "y1", "x2", "y2", "area"}` in image pixels, as in alocasia-farm.
  A provider may add keys (`stage`, `origin`, ...); keys of a prompt box are carried over.
- `masks`: one entry per box, in the same order: a list of polygons (`masks.Polygon`), or None for
  a box without a mask.

`provider.info` describes the model (name, weights sha256, `public_untuned`). The output of a
public untuned model is only ever a label proposal (COMMON rule 2).
There is no Roboflow provider. Heavy imports (torch, sam2, ultralytics) happen inside `get`.
"""

from typing import Protocol

from PIL import Image

from phone_analysis.common import EXIT_BAD_CONFIG, ToolError

NAMES = ("demo", "sam_box_prompt", "sam_auto", "h2_tomato")


class Provider(Protocol):
    name: str
    info: dict

    def detect(self, image: Image.Image, prompts: list[dict] | None = None) -> dict:
        ...


def get(name: str, config: dict) -> Provider:
    """The provider of that name, built from the config `providers` block."""
    if name == "demo":
        from phone_analysis.providers.demo import DemoProvider
        return DemoProvider()
    if name in ("sam_box_prompt", "sam_auto"):
        from phone_analysis.providers import sam
        return sam.SamBoxPrompt(config) if name == "sam_box_prompt" else sam.SamAuto(config)
    if name == "h2_tomato":
        from phone_analysis.providers.h2_tomato import H2Tomato
        return H2Tomato(config)
    raise ToolError(EXIT_BAD_CONFIG, f"unknown provider {name!r}; known: {', '.join(NAMES)}")
