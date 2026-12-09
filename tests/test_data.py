"""data/ 配下の YAML が正しく書けているかのチェック。"""

from azile.knowledge import (
    load_all_scenarios,
    load_dialogue_rules,
    load_evaluation_rules,
    load_keywords,
)
from azile.models import Label, Stage

VALID_RESPONSE_KEYS = {label.value for label in Label} | {"default"}


def test_rule_files_load():
    load_keywords()
    load_dialogue_rules()
    load_evaluation_rules()


def test_scenarios_are_well_formed():
    scenarios = load_all_scenarios()
    assert scenarios, "シナリオが1つもありません"
    ids = [s.id for s in scenarios]
    assert len(ids) == len(set(ids)), "シナリオ id が重複しています"
    for s in scenarios:
        for stage in Stage:
            assert s.responses.get(stage, {}).get("default"), (
                f"{s.id}: 段階 {stage.value} に default の返答がありません"
            )
        for stage, by_label in s.responses.items():
            unknown = set(by_label) - VALID_RESPONSE_KEYS
            assert not unknown, f"{s.id}/{stage.value}: 不明なキー {unknown}"


def test_scenario_facts_are_well_formed():
    for s in load_all_scenarios():
        ids = [f.id for f in s.facts]
        assert len(ids) == len(set(ids)), f"{s.id}: facts の id が重複しています"
        for f in s.facts:
            assert f.text, f"{s.id}/{f.id}: text が空です"
            assert 0 <= f.min_trust <= 100, f"{s.id}/{f.id}: min_trust は 0〜100"
            assert f.topics or f.volunteer, (
                f"{s.id}/{f.id}: topics も volunteer も無いと、この事情は話されません"
            )
