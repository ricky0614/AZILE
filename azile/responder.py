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

複数の文からなる発言（「なるほど。〜ということですか。」）は、文ごとに返答の部品を
作ってから、1回の返答にまとめる（reply_turn）。まとめるときの上限:

- 反応（相づち・感情の一言）は1つまで
- 事情・はぐらかし・助言や否定への反応などの「中身」は1つまで
  （聞かれた話題への答えを最優先。自分から話す事情は、ほかに中身がないときだけ）
- 段階が変わった直後のセリフは、中身とは別に付ける。反発に入ったときはそれだけを返す
使わなかった部品の事情は「話した」ことにならない。
"""

from __future__ import annotations

from dataclasses import dataclass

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


@dataclass
class _Piece:
    """返答の部品。reply_turn で選ばれたものだけが使われる。"""

    kind: str  # reaction / emotion / answer / hold / negative / volunteer / entry / filler
    text: str
    fact_id: str | None = None  # 関係する事情
    reveals: bool = False  # 使われたら、この事情を「話した」ことにする
    used: str | None = None  # 使われたら、この定型文を「使った」ことにする
    substitute: bool = False  # 段階のセリフの代わりに選んだ事情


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
        self._turn_facts: set[str] = set()  # この返答で話す予定の事情
        self._turn_texts: set[str] = set()  # この返答で使う予定の定型文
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
        """1文だけの発言への返答（reply_turn の1文版）。"""
        return self.reply_turn([(classification, before, after, user_text)])

    def reply_turn(
        self, segments: list[tuple[Classification, ConsultantState, ConsultantState, str]]
    ) -> str:
        """1回の発言（文ごとの分類・状態の並び）への返答をまとめて作る。

        segments: (分類, その文の前の状態, その文の後の状態, 文) の並び
        """
        self._turn_facts: set[str] = set()
        self._turn_texts: set[str] = set()
        pieces = [p for seg in segments for p in self._plan(*seg)]
        chosen = self._choose(pieces, segments)
        for piece in chosen:
            self._commit(piece)
        text = "".join(p.text for p in chosen) or self._stuck()
        if text == self._last_reply:
            text = self._stuck()
        self._last_reply = text
        return text

    def _emotion_reaction(self, emotion: int, *, allow_relieved: bool = True) -> _Piece | None:
        if emotion < self.emotion_bands["unsettled_below"]:
            band = "unsettled"
        elif allow_relieved and emotion >= self.emotion_bands["relieved_at_least"]:
            band = "relieved"
        else:
            return None
        text = self._peek(self.scenario.emotion_responses.get(band, []))
        return _Piece("emotion", text) if text else None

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

    def _plan(
        self,
        classification: Classification,
        before: ConsultantState,
        after: ConsultantState,
        user_text: str,
    ) -> list[_Piece]:
        """1文分の返答の部品を作る（まだ何も「話した」ことにはしない）。"""
        stage = after.stage
        label = classification.label
        labels = set(classification.matched_labels or [label])
        followup_ok = bool(labels & {Label.PROBE, Label.PARAPHRASE})

        if stage != before.stage and stage in self.scenario.stage_entry:
            if stage == Stage.RESISTANT:
                return [p for p in [self._entry_piece(stage, after.trust)] if p]
            # 心を開いた瞬間でも、聞かれたことにはまず答える
            answer = self._answer_piece(user_text, after.trust, followup_ok=followup_ok)
            entry = self._entry_piece(stage, after.trust)
            return [p for p in (answer, entry) if p]

        if stage == Stage.RESISTANT or label in (Label.ADVICE, Label.CRITICISM):
            reaction = self._reaction_piece(stage, label)
            return [_Piece("negative", reaction.text, used=reaction.used)] if reaction else []

        pieces: list[_Piece] = []
        answer = self._answer_piece(
            user_text, after.trust, confirming=label == Label.PARAPHRASE, followup_ok=followup_ok
        )
        for reaction_label in _REACTION_LABELS:
            if reaction_label in labels:
                # 確認への「はい、そうなんです」は、話題に答えるとき（訂正もありうる）は付けない
                if not (reaction_label == Label.PARAPHRASE and answer):
                    reaction = self._reaction_piece(stage, reaction_label, use_default=False)
                    if reaction:
                        pieces.append(reaction)
                break
        if stage == before.stage:
            # 落ち着かないときの一言はいつでも、安心の一言は共感・確認・相づちへの返事でだけ
            # （質問への答えの前に「聞いてもらえて安心しました」が付くと不自然なため）
            listening = bool(labels & set(_REACTION_LABELS)) or is_backchannel(user_text)
            emotion = self._emotion_reaction(after.emotion, allow_relieved=listening)
            if emotion:
                pieces.append(emotion)
        if answer:
            pieces.append(answer)
        # 共感・掘り下げ・相づちには、まだ話していない事情を自分から話す
        # （確認・言い換えには「そうなんです」と返すだけにする）
        elif labels & {Label.EMPATHY, Label.PROBE} or is_backchannel(user_text):
            fact = self._next_fact(after.trust)
            if fact:
                pieces.append(_Piece("volunteer", fact.text, fact_id=fact.id, reveals=True))
        if not pieces:
            reaction = self._reaction_piece(stage, label)
            if reaction:
                pieces.append(_Piece("filler", reaction.text, used=reaction.used))
        return pieces

    def _choose(self, pieces: list[_Piece], segments) -> list[_Piece]:
        """部品から、1回の返答に使うものを選ぶ（反応1つ＋中身1つ＋段階のセリフ）。"""
        by_kind: dict[str, list[_Piece]] = {}
        for p in pieces:
            by_kind.setdefault(p.kind, []).append(p)

        # 反発に入ったときは、そのセリフだけ
        if any(after.stage == Stage.RESISTANT != before.stage for _, before, after, _ in segments):
            entries = by_kind.get("entry", [])
            return entries[:1]

        main = None
        for kind in ("answer", "hold", "negative", "volunteer", "filler"):
            if by_kind.get(kind):
                main = by_kind[kind][0]
                break
        entry = next(iter(by_kind.get("entry", [])), None)
        if entry and main and main.kind == "volunteer":
            main = None  # 段階が変わったときは、自分から話す事情より段階のセリフを優先
        if entry and entry.substitute and main:
            entry = None  # 段階のセリフの代わりの事情は、ほかに答えがあれば話さない
        reaction = next(iter(by_kind.get("reaction", [])), None) or next(
            iter(by_kind.get("emotion", [])), None
        )
        if main and main.kind in ("negative", "filler"):
            reaction = None  # 助言・否定への反応や相づちだけの返事に、さらに反応は重ねない

        chosen = [p for p in (reaction, main, entry) if p]
        # 同じ事情を二重に話さない
        seen: set[str] = set()
        unique = []
        for p in chosen:
            if p.fact_id and p.reveals:
                if p.fact_id in seen:
                    continue
                seen.add(p.fact_id)
            unique.append(p)
        return unique

    def _commit(self, piece: _Piece) -> None:
        if piece.used:
            self._used.add(piece.used)
        if piece.kind == "emotion" or piece.kind == "reaction":
            self._used.add(piece.text)
        if piece.fact_id:
            self._last_fact_id = piece.fact_id
            if piece.reveals and piece.fact_id not in self.revealed:
                self.revealed.append(piece.fact_id)

    def _answer_piece(
        self,
        user_text: str,
        trust: int,
        *,
        confirming: bool = False,
        followup_ok: bool = False,
    ) -> _Piece | None:
        """発話が触れている事情について答える部品。触れていなければ None。

        confirming: 言い換え・確認の発話。もう話した事情の確認なら、答えずに
        「そうなんです」の反応に任せる（None を返す）。
        """
        asked = self.asked_facts(user_text)
        if not asked:
            if followup_ok and is_contextual_followup(user_text):
                fact = self.scenario.fact(self._last_fact_id) if self._last_fact_id else None
                if fact and fact.id in self.revealed and fact.follow_up:
                    return _Piece("answer", fact.follow_up, fact_id=fact.id)
            return None
        # いちばん当てはまる事情に答える
        fact = asked[0]
        if fact.id in self.revealed or fact.id in self._turn_facts:
            if confirming:
                return None
            text = fact.again or f"さっきも話しましたけど、{fact.short or fact.text}"
            return _Piece("answer", text, fact_id=fact.id)
        if trust < fact.min_trust:
            hold = fact.hold or self._peek(self.scenario.hold) or _DEFAULT_HOLD
            return _Piece("hold", hold, fact_id=fact.id, used=hold)
        self._turn_facts.add(fact.id)
        if fact.short and is_closed_question(user_text):
            return _Piece("answer", fact.short, fact_id=fact.id, reveals=True)
        return _Piece("answer", fact.text, fact_id=fact.id, reveals=True)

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
                and f.id not in self._turn_facts
                and f.min_trust <= trust < f.min_trust + _VOLUNTEER_WINDOW
            ),
            None,
        )

    def _entry_piece(self, stage: Stage, trust: int) -> _Piece | None:
        """段階に入った直後のセリフ。すでに使ったセリフ・話した事情は繰り返さない。"""
        entry = self.scenario.stage_entry[stage]
        fact = self.scenario.fact(entry)
        if fact is None:
            if entry not in self._used and entry not in self._turn_texts:
                self._turn_texts.add(entry)
                return _Piece("entry", entry, used=entry)
            # 2回目以降（反発と様子見を行き来したときなど）は、その段階の反応にする
            reaction = self._reaction_piece(stage, Label.OTHER)
            return _Piece("entry", reaction.text, used=reaction.used) if reaction else None
        if fact.id not in self.revealed and fact.id not in self._turn_facts:
            self._turn_facts.add(fact.id)
            return _Piece("entry", fact.text, fact_id=fact.id, reveals=True)
        # 段階移行用の事情を先に話していたら、次に話せる事情を選ぶ
        # （ほかに答えがあるときは _choose で外す）
        next_fact = self._next_fact(trust)
        if next_fact:
            self._turn_facts.add(next_fact.id)
            return _Piece(
                "entry", next_fact.text, fact_id=next_fact.id, reveals=True, substitute=True
            )
        return None

    # ------------------------------------------------------------ 定型文

    def _peek(self, candidates: list[str]) -> str | None:
        """まだ使っていない最初の候補（使ったことにはしない。この返答で選んだものも除く）。"""
        for c in candidates:
            if c not in self._used and c not in self._turn_texts:
                self._turn_texts.add(c)
                return c
        return None

    def _take(self, candidates: list[str]) -> str | None:
        """まだ使っていない最初の候補を使う（使い切ったら None）。"""
        for c in candidates:
            if c not in self._used:
                self._used.add(c)
                return c
        return None

    def _reaction_piece(
        self, stage: Stage, label: Label, *, use_default: bool = True
    ) -> _Piece | None:
        by_label = self.scenario.responses.get(stage, {})
        text = self._peek(by_label.get(label.value, []))
        if text is None and use_default:
            text = self._peek(by_label.get("default", []))
        return _Piece("reaction", text, used=text) if text else None

    def _stuck(self) -> str:
        text = self._take(self.scenario.stuck)
        if text:
            return text
        # 尽きたら、直前と違うものを使い回す
        for candidate in [*self.scenario.stuck, _DEFAULT_STUCK, _FALLBACK_REPLY]:
            if candidate != self._last_reply:
                return candidate
        return _FALLBACK_REPLY
