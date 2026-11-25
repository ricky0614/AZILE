"""応答生成: 相談者の返答文を選ぶ。

返答文はシナリオ（data/scenarios/*.yaml）に従う。
"""

from __future__ import annotations

from collections import defaultdict

from azile.knowledge import Scenario
from azile.models import Classification, ConsultantState

_FALLBACK_REPLY = "……。"


class Responder:
    def __init__(self, scenario: Scenario):
        self.scenario = scenario
        # 同じ返答の繰り返しを避けるため、候補リストごとに使用回数を数える
        self._used: dict[tuple[str, str], int] = defaultdict(int)

    def opening(self) -> str:
        return self.scenario.opening

    def reply(
        self,
        classification: Classification,
        before: ConsultantState,
        after: ConsultantState,
    ) -> str:
        # 段階が変わった直後は、その段階に入ったときのセリフを優先する
        if after.stage != before.stage and after.stage in self.scenario.stage_entry:
            return self.scenario.stage_entry[after.stage]

        by_label = self.scenario.responses.get(after.stage, {})
        key = classification.label.value
        if not by_label.get(key):
            key = "default"
        candidates = by_label.get(key) or [_FALLBACK_REPLY]

        counter_key = (after.stage.value, key)
        text = candidates[self._used[counter_key] % len(candidates)]
        self._used[counter_key] += 1
        # TODO(応答生成): 感情の値に応じて語尾や言い回しを変える
        return text
