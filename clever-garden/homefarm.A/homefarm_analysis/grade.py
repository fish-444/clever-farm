"""Grade the lamp-to-plant distance. The grade table is not validated.

Purpose: d = bar height - plant top; grade A-E from config `grade.table`; consecutive-day
rule (immediate grades at once); zone difference rule; discard if too much empty depth.
All limits come from config `grade.rules`.
Input: heights, earlier grades, config.
Output: grade per zone and any rule that fired.
On failure: status `discarded_empty_depth` or `failed`.
Needs a model: no.
"""


def grade_zones(heights: dict, history: list[dict], config: dict) -> dict:
    """Return {"status", "zones": {zone: {"d_cm", "grade"}}, "rules_fired": [...]}."""
    raise NotImplementedError("TODO: apply grade.table and grade.rules")
