# チーム作業計画

この文書は、現在の作業を始めるための共通ルールと担当領域をまとめます。過去に完了したチケットの一覧ではありません。個別作業の進捗・完了条件は GitHub Issue と PR を正とします。

## 開発の前提

- AZILE は傾聴・相談対応の練習用対話システムです。システムが相談者、利用者が聞き手です。
- 生成AI・LLMは使いません。分類・状態変化・返答・評価はルールベースです。
- Python 3.11 以上、Streamlit、Janome、YAML を使います。セットアップは `pip install -r requirements-dev.txt` です。
- 返答文・分類語・評価ルール・シナリオは `data/*.yaml` で管理し、プログラムに直接埋め込みません。
- 実装の現状はコードとテスト、ルール値は YAML を正とします。

## 担当領域

発表資料に示された6人の担当範囲です。担当は相談・レビューの目安で、ファイルの所有権を固定するものではありません。Issueごとに作業範囲と完了条件を決めます。GitHub IDとの対応は[メンバー一覧](members.md)に確認済みの範囲だけ記載します。

| メンバー | 役割 | 主な範囲 |
|----------|------|----------|
| 大東陸人 | プロジェクトリーダー | 進行管理・各機能の調整 |
| 尾鷲春門 | 対話設計 | 状態遷移図・対話管理 |
| 阿部勝寿 | 知識ベース | シナリオ・辞書・評価ルール |
| 李宓庭 | 入力理解 | ユーザ発話の分類 |
| 平井佑樹 | 応答生成・UI | 相談者の返答・結果表示 |
| 向日創 | テスト・評価 | テストケース・動作確認 |

資料で示された担当範囲と現在のコード責務の対応は次のとおりです。`data/keywords.yaml` は分類辞書、`data/evaluation_rules.yaml` は評価ルールとして管理します。

| 領域 | 主な対象 |
|------|----------|
| 進行管理・統合 | Issue、レビュー、`azile/session.py` |
| 対話設計 | `azile/dialogue.py`、`data/dialogue_rules.yaml`、`docs/dialogue_state.md` |
| 知識ベース | `data/scenarios/*.yaml`、`data/keywords.yaml`、`data/evaluation_rules.yaml` |
| 入力理解 | `azile/classifier.py`、`data/keywords.yaml`、`docs/classification_rules.md` |
| 応答生成・UI | `azile/responder.py`、`app.py` |
| テスト・評価 | `tests/`、`azile/evaluator.py` |

一部のデータは機能横断で使われます。分類辞書は知識ベースに保管しつつ、分類担当がルール設計を主導します。評価は評価担当とテスト担当が連携します。共通型 `azile/models.py` と公開インターフェースの変更は関係者に共有してください。

## 変更時の連携

- Issue で目的、対象範囲、完了条件を決め、作業者をアサインしてから始めます。
- `azile/models.py` は共有型、`azile/session.py` は各機能をつなぐ公開境界です。インターフェースを変える場合は Issue/PR に影響範囲と移行方法を書き、関係者に共有します。
- 依存関係・設定の変更も PR に理由と影響を記載します。
- 分類ルール変更では `tests/cases/classification.yaml` を更新し、シナリオ追加では YAML 形式検証を含むテストを確認します。
- 作業ブランチ、コミット、レビューの流れは[開発フロー](../CONTRIBUTING.md)と[エージェント共通ルール](../AGENTS.md)に従います。

## 完了条件

PR の変更に応じて必要な項目を実行し、結果を PR に記載します。

```bash
pytest
ruff check .
ruff format --check .
git diff --check
```

アプリの画面・対話フローを変えた場合は、`streamlit run app.py` で起動から評価までを確認します。CI が設定されている変更では CI 成功も確認します。

## 現在の作業を見つける

進行中・未着手の作業は GitHub Issues を確認してください。完了済み改善の履歴と当時の検証結果は[作業ログ](README.md#作業記録)を参照します。履歴のIssue番号を、現在の未完了タスクとして扱わないでください。
