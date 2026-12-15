"""応答生成: 相談者の返答文を組み立てる。

返答文はシナリオ（data/scenarios/*.yaml）に従う。書き方は docs/scenario_guide.md を参照。

返答の決め方（上から順に）:

1. 段階が変わった直後 → stage_entry のセリフ（本音を話す・反発するなど）
2. 反発中、または助言・否定への返答 → responses の反応だけ（事情は話さない）
3. 発話が facts のどれかの話題（topics）に触れている → その事情について答える
   - 信頼度が足りない → はぐらかす（hold）
   - もう話した → 「さっきも話しましたけど……」（again）
   - はい/いいえで答えられる質問で short があれば → 短く答える
4. 話題に触れていなくても、共感・確認・掘り下げなら → まだ話していない事情を自分から話す
5. 話すことが残っていない → responses の反応 → stuck（「うまく言えなくて……」）

共感・確認には、答えの前に短い反応（responses の empathy / paraphrase）を付ける。
同じ文は繰り返さない（候補を使い切ったら次の手段に移る）。
"""

from __future__ import annotations

from azile.classifier import normalize, strip_closing_quotes, to_base_form
from azile.knowledge import Fact, Scenario
from azile.models import Classification, ConsultantState, Label, Stage

_FALLBACK_REPLY = "……。"
_DEFAULT_HOLD = "それは……まだちょっと話しにくいです。"
_DEFAULT_STUCK = "うーん……ほかに何を話せばいいか、うまく言えなくて。"

# 「はい/いいえ」ではなく内容を答える質問（開いた質問）の目印
_OPEN_QUESTION_WORDS = (
    "どう",
    "どんな",
    "どの",
    "なに",
    "何",
    "なぜ",
    "いつ",
    "誰",
    "だれ",
    "どこ",
    "具体的",
    "詳しく",
    "くわしく",
    "教えて",
    "聞かせて",
)
_QUESTION_ENDINGS = ("?", "か", "かな", "の")

# 自分から話す事情は「信頼度 − この値」より上の min_trust のものに限る
_VOLUNTEER_WINDOW = 45

# 「うん」「なるほど」だけの相づち（続きを促す）
_BACKCHANNELS = ("うん", "はい", "ええ", "なるほど", "そうなんだ", "そっか", "それで", "うんうん")
_CONTEXT_REFERENCES = ("それ", "その", "さっき")
_FOLLOW_UP_CUES = (
    "続き",
    "もう少し",
    "詳しく",
    "くわしく",
    "どうでした",
    "どうな",
    "教えて",
    "聞かせて",
)
# 答えの前に反応を付けるラベル
_REACTION_LABELS = (Label.EMPATHY, Label.PARAPHRASE)


def is_closed_question(text: str) -> bool:
    """「〜ですか？」のように、はい/いいえで答えられる質問かどうか。"""
    t = strip_closing_quotes(normalize(text)).rstrip("。.!！ ")
    if not t.endswith(_QUESTION_ENDINGS):
        return False
    return not any(w in t for w in _OPEN_QUESTION_WORDS)


def is_backchannel(text: str) -> bool:
    """「うん」「なるほど」のような、続きを促す短い相づちかどうか。"""
    t = normalize(text).rstrip("。.!！…、 ")
    return 0 < len(t) <= 8 and t.startswith(_BACKCHANNELS)


def is_contextual_followup(text: str) -> bool:
    """直近の話題を指す、追加質問や話の続きを求める発話かどうか。"""
    t = strip_closing_quotes(normalize(text))
    has_reference = any(reference in t for reference in _CONTEXT_REFERENCES)
    has_question = t.endswith(("?", "か", "かな", "の"))
    return has_reference and (has_question or any(cue in t for cue in _FOLLOW_UP_CUES))


class Responder:
    def __init__(self, scenario: Scenario, emotion_bands: dict[str, int] | None = None):
        self.scenario = scenario
        self.emotion_bands = emotion_bands or {
            "unsettled_below": -20,
            "relieved_at_least": 20,
        }
        self.revealed: list[str] = []  # 話した事情の id（話した順）
        self._last_fact_id: str | None = None
        self._used: set[str] = set()  # 使った反応・はぐらかし（繰り返さないため）
        self._last_reply: str | None = None
        self._last_turn_reply: str | None = None
        self._stuck_index = 0  # stuck を使い切ったあと、全候補を順に回すための位置
        self._topics = {f.id: [normalize(t) for t in f.topics] for f in scenario.facts}

    def opening(self) -> str:
        return self.scenario.opening

    # ------------------------------------------------------------ 公開メソッド

    def reply(
        self,
        classification: Classification,
        before: ConsultantState,
        after: ConsultantState,
        user_text: str = "",
    ) -> str:
        text = self._compose(classification, before, after, user_text)
        if (
            after.stage == before.stage
            and after.stage != Stage.RESISTANT
            and classification.label not in (Label.ADVICE, Label.CRITICISM)
        ):
            text = self._add_emotion_reaction(text, after.emotion)
        if text == self._last_reply:
            text = self._stuck()
        self._last_reply = text
        return text

    def finish_turn(self, replies: list[str]) -> str:
        """1 ターン分の返答（文ごとの返答）をつなげる。

        文ごとの重複チェックだけでは、2 文の発話で「①②」→「①②」のように
        ターン全体が前回と同じになることがあるので、ここでもう一度確かめる。
        """
        text = "".join(replies)
        if not text or text == self._last_turn_reply:
            text = self._stuck(avoid={self._last_turn_reply})
            self._last_reply = text
        self._last_turn_reply = text
        return text

    def _add_emotion_reaction(self, text: str, emotion: int) -> str:
        if emotion < self.emotion_bands["unsettled_below"]:
            band = "unsettled"
        elif emotion >= self.emotion_bands["relieved_at_least"]:
            band = "relieved"
        else:
            return text
        reaction = self._take(self.scenario.emotion_responses.get(band, []))
        return f"{reaction}{text}" if reaction else text

    def asked_facts(self, user_text: str) -> list[Fact]:
        """発話が触れている事情（topics が当たったもの）を返す。

        より長い話題語が当たったものを先にする（「誰かに相談」は「誰」より「誰かに」を優先）。
        同じ長さならシナリオに書いた順。
        """
        if not user_text:
            return []
        normalized = normalize(user_text)
        base = to_base_form(normalized)
        scored = []
        for order, f in enumerate(self.scenario.facts):
            hits = [t for t in self._topics[f.id] if t in normalized or t in base]
            if hits:
                scored.append((-max(len(t) for t in hits), order, f))
        return [f for _, _, f in sorted(scored, key=lambda x: x[:2])]

    # ------------------------------------------------------------ 組み立て

    def _compose(
        self,
        classification: Classification,
        before: ConsultantState,
        after: ConsultantState,
        user_text: str,
    ) -> str:
        stage = after.stage
        label = classification.label
        labels = set(classification.matched_labels or [label])

        if stage != before.stage and stage in self.scenario.stage_entry:
            # 心を開いた瞬間でも、聞かれたことにはまず答える
            answer = (
                None
                if stage == Stage.RESISTANT
                else self._answer(
                    user_text,
                    after.trust,
                    allow_contextual_followup=bool(labels & {Label.PROBE, Label.PARAPHRASE}),
                )
            )
            entry = self._stage_entry(stage, after.trust, skip_if_told=answer is not None)
            return "".join(p for p in (answer, entry) if p) or self._stuck()

        if stage == Stage.RESISTANT or label in (Label.ADVICE, Label.CRITICISM):
            return self._reaction(stage, label) or self._stuck()

        content = self._answer(
            user_text,
            after.trust,
            confirming=label == Label.PARAPHRASE,
            allow_contextual_followup=bool(labels & {Label.PROBE, Label.PARAPHRASE}),
        )
        answered = content is not None
        # 共感・掘り下げ・相づちには、まだ話していない事情を自分から話す
        # （確認・言い換えには「そうなんです」と返すだけにする）
        if content is None and (labels & {Label.EMPATHY, Label.PROBE} or is_backchannel(user_text)):
            fact = self._next_fact(after.trust)
            if fact:
                content = self._reveal(fact)

        parts: list[str] = []
        for reaction_label in _REACTION_LABELS:
            if reaction_label not in labels:
                continue
            # 確認への「はい、そうなんです」は、話題に答えるとき（訂正もありうる）は付けない
            if not (reaction_label == Label.PARAPHRASE and answered):
                reaction = self._reaction(stage, reaction_label, use_default=False)
                if reaction:
                    parts.append(reaction)
            break
        if content:
            parts.append(content)

        if not parts:
            return self._reaction(stage, label) or self._stuck()
        return "".join(parts)

    def _answer(
        self,
        user_text: str,
        trust: int,
        *,
        confirming: bool = False,
        allow_contextual_followup: bool = False,
    ) -> str | None:
        """発話が触れている事情について答える。触れていなければ None。

        confirming: 言い換え・確認の発話。もう話した事情の確認なら、答えずに
        「そうなんです」の反応に任せる（None を返す）。
        """
        asked = self.asked_facts(user_text)
        if not asked:
            if allow_contextual_followup and is_contextual_followup(user_text):
                fact = self.scenario.fact(self._last_fact_id) if self._last_fact_id else None
                if fact and fact.id in self.revealed:
                    return fact.follow_up
            return None
        # いちばん当てはまる事情に答える
        fact = asked[0]
        self._last_fact_id = fact.id
        if fact.id in self.revealed:
            if confirming:
                return None
            return fact.again or f"さっきも話しましたけど、{fact.short or fact.text}"
        if trust < fact.min_trust:
            return self._hold(fact)
        if fact.short and is_closed_question(user_text):
            self.revealed.append(fact.id)
            return fact.short
        return self._reveal(fact)

    def _next_fact(self, trust: int) -> Fact | None:
        """自分から話せる、まだ話していない事情。

        信頼度より大きく下の事情（序盤に話すはずだった表面的な話）は、
        心を開いたあとに唐突に話すと不自然なので自分からは話さない（聞かれれば答える）。
        """
        return next(
            (
                f
                for f in self.scenario.facts
                if f.volunteer
                and f.id not in self.revealed
                and f.min_trust <= trust < f.min_trust + _VOLUNTEER_WINDOW
            ),
            None,
        )

    def _reveal(self, fact: Fact) -> str:
        self.revealed.append(fact.id)
        self._last_fact_id = fact.id
        return fact.text

    def _stage_entry(self, stage: Stage, trust: int, *, skip_if_told: bool) -> str | None:
        """段階に入った直後のセリフ。すでに話した事情なら、何も言わないか別の話をする。"""
        entry = self.scenario.stage_entry[stage]
        fact = self.scenario.fact(entry)
        if fact is None:
            return entry
        if fact.id not in self.revealed:
            return self._reveal(fact)
        if skip_if_told:
            return None

        # 段階移行用の事情を先に話していたら、次に話せる事情を選ぶ。
        next_fact = self._next_fact(trust)
        if next_fact:
            return self._reveal(next_fact)

        # 話せる事情が残っていない場合も、行き詰まりではなく段階に応じた反応を返す。
        return self._reaction(stage, Label.EMPATHY)

    # ------------------------------------------------------------ 定型文

    def _take(self, candidates: list[str]) -> str | None:
        """まだ使っていない最初の候補（使い切ったら None）。"""
        for c in candidates:
            if c not in self._used:
                self._used.add(c)
                return c
        return None

    def _reaction(self, stage: Stage, label: Label, *, use_default: bool = True) -> str | None:
        by_label = self.scenario.responses.get(stage, {})
        text = self._take(by_label.get(label.value, []))
        if text is None and use_default:
            text = self._take(by_label.get("default", []))
        return text

    def _hold(self, fact: Fact) -> str:
        if fact.hold:
            return fact.hold
        return self._take(self.scenario.hold) or _DEFAULT_HOLD

    def _stuck(self, avoid: set[str | None] | None = None) -> str:
        avoid = {self._last_reply, *(avoid or set())}
        text = self._take(self.scenario.stuck)
        if text and text not in avoid:
            return text
        # 尽きたら、全候補を順番に使い回す（直前と同じものは飛ばす）
        candidates = list(self.scenario.stuck) or [_DEFAULT_STUCK]
        for _ in range(len(candidates)):
            candidate = candidates[self._stuck_index % len(candidates)]
            self._stuck_index += 1
            if candidate not in avoid:
                return candidate
        for candidate in (_DEFAULT_STUCK, _FALLBACK_REPLY):
            if candidate not in avoid:
                return candidate
        return _FALLBACK_REPLY
