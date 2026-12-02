# アーキテクチャ

## アプリ概要
- 目的: 対話を通して傾聴・相談対応を練習できるトレーニングシステム
- 役割: **システム = 相談者**、**ユーザ = 聞き手**（ELIZA と役割を逆転）
- 方式: 生成AIは使わず、ユーザ発話の分類・相談者の反応・評価をすべて**ルールベース**で決める
- 主な機能
  1. シナリオを選んで、相談者とテキストで対話する
  2. ユーザ発話を「共感・受容」「確認・言い換え」「掘り下げ質問」「助言」「否定・批判」「その他」に分類する
  3. 分類に応じて相談者の信頼度・感情・段階が変化し、返答が変わる（心を開く／本音を話す／反発する）
  4. 対話終了後に項目別の点数と、良かった点・改善点を表示する

## 技術スタック
- 言語: Python 3.11+
- UI: Streamlit（Web ブラウザで動く。サーバー・DB 不要）
- データ: YAML（シナリオ・キーワード辞書・ルール）
- テスト / リント: pytest / ruff
- CI: GitHub Actions（PR ごとに ruff と pytest を実行）

## データの流れ
```
ユーザ発話
  │
  ▼ classifier.py  … keywords.yaml で分類 → Classification(label)
  ▼ dialogue.py    … dialogue_rules.yaml で信頼度・感情・段階を更新 → ConsultantState
  ▼ responder.py   … scenarios/*.yaml から返答文を選ぶ → 相談者の返答
  │   （1往復ごとに Turn として記録）
  ▼ evaluator.py   … evaluation_rules.yaml で全 Turn を採点 → EvaluationResult
```
`session.py` がこれらをまとめ、`app.py`（画面）とテストは `Session` だけを使う。

## ディレクトリ構成と担当
| パス | 内容 | 実装担当 |
|------|------|----------------------|
| `azile/models.py` | 共通の型（ラベル・状態・評価結果）**※全員に影響** | 全員で合意して変更 |
| `azile/classifier.py` | 発話の分類 | 李宓庭 |
| `azile/dialogue.py` | 相談者の状態更新・段階遷移 | 尾鷲春門 |
| `azile/responder.py` | 返答文の選択 | 共通仕様。変更時はシナリオ担当と統合担当に相談 |
| `azile/evaluator.py` | 採点・フィードバック | 向日創 |
| `azile/knowledge.py` | YAML の読み込み | 共通基盤。変更時は大東陸人が調整 |
| `azile/session.py` | 全体のつなぎ | 大東陸人 |
| `app.py` | 画面 | 平井佑樹 |
| `data/keywords.yaml` | 分類のキーワード辞書 | 李宓庭 |
| `data/dialogue_rules.yaml` | 信頼度・感情の変化、段階の条件 | 尾鷲春門 |
| `data/evaluation_rules.yaml` | 評価項目・配点・フィードバック文 | 向日創 |
| `data/scenarios/*.yaml` | シナリオ（相談者の設定・返答文） | 阿部勝寿 |
| `tests/test_classifier.py`, `tests/cases/classification.yaml` | 分類テスト | 李宓庭 |
| `tests/test_dialogue.py` | 状態更新テスト | 尾鷲春門 |
| `tests/test_session.py` | セッション結合テスト | 大東陸人 |
| `tests/test_evaluator.py` | 採点・フィードバックテスト | 向日創 |
| `tests/test_data.py` | YAML 形式テスト | 阿部勝寿（追加シナリオの検証） |

作業内容と完了条件は [`docs/team-work-plan.md`](team-work-plan.md) に記載します。`models.py` と公開インターフェースの変更は、先にチームで合意してください。

## 相談者の段階（`dialogue_rules.yaml` で調整）
| 段階 | 条件（初期値） | 振る舞い |
|------|----------------|----------|
| 様子見 `guarded` | 下記以外 | 表面的な話のみ |
| 打ち明け始め `opening_up` | 信頼度 50 以上 | 詳しい事情を話す |
| 本音 `honest` | 信頼度 75 以上 | 本音を話す |
| 反発 `resistant` | 信頼度 15 未満 | 心を閉ざす |

## 現状（最小版）と今後の拡張
- [x] 1シナリオで入力 → 分類 → 状態変化 → 返答 → 評価が一通り動く
- [ ] シナリオの追加
- [ ] 分類精度の向上（表記ゆれ、否定形「〜しなくていい」、複数ラベルの扱い）
- [ ] 段階遷移の拡張（感情・直近の発話の流れを考慮）
- [ ] 感情に応じた返答の変化
- [ ] 評価項目・フィードバックの充実
- [ ] 練習中は相談者の状態を隠すモード
