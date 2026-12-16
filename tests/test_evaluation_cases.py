"""想定対話ケース（tests/cases/evaluation.yaml）で、評価が人の期待と合うかを確かめる。

known_issue のあるケースは「現在は期待と合わない」ことが分かっているもの（xfail）。
ルールを直して期待どおりになると XPASS で失敗するので、そのときは known_issue を消す。
"""

from pathlib import Path

import pytest
import yaml

from azile.knowledge import load_all_scenarios, load_evaluation_rules
from azile.session import Knowledge, Session

CASES = yaml.safe_load((Path(__file__).parent / "cases" / "evaluation.yaml").read_text("utf-8"))
RULES = {c.key: c for c in load_evaluation_rules().categories}
KNOWLEDGE = Knowledge.load_default()
SCENARIOS = load_all_scenarios()


def _params():
    for case in CASES:
        marks = []
        if case.get("known_issue"):
            marks.append(pytest.mark.xfail(reason=case["known_issue"], strict=True))
        for scenario in SCENARIOS:
            yield pytest.param(case, scenario, marks=marks, id=f"{scenario.id}-{case['name']}")


@pytest.mark.parametrize(("case", "scenario"), list(_params()))
def test_evaluation_case(case, scenario):
    session = Session(scenario=scenario, knowledge=KNOWLEDGE)
    for text in case["texts"]:
        session.send(text)
    result = session.evaluate()
    messages = {f.message for f in result.feedback}

    low, high = case["total"]
    assert low <= result.total <= high, f"合計 {result.total} 点が {low}〜{high} 点の範囲外"
    for key in case.get("improve", []):
        assert RULES[key].improve in messages, f"{key} の改善フィードバックがない"
    for key in case.get("good", []):
        assert RULES[key].good in messages, f"{key} のよい点フィードバックがない"
    for key in case.get("not_good", []):
        assert RULES[key].good not in messages, f"{key} をよい点としてほめている"
    if "improve_turns" in case:
        turns = {
            f.turn_index + 1
            for f in result.feedback
            if f.kind == "improve" and f.turn_index is not None
        }
        assert turns == set(case["improve_turns"])


def test_cases_use_known_category_keys():
    for case in CASES:
        for field in ("improve", "good", "not_good"):
            assert set(case.get(field, [])) <= RULES.keys(), case["name"]
