# AIエージェント向け共通ルール

このリポジトリは複数の人間と複数のAIエージェント（Claude Code、Codex など）が並行して開発します。
エージェントは以下を必ず守ってください。

## 必須ルール
- `main` に直接コミット・push しない。必ず作業ブランチを作り PR を出す
- ブランチ名は `CONTRIBUTING.md` の形式（`<種別>/<担当者>-<説明>`）に従う
- 作業開始前に `git fetch origin && git rebase origin/main` で最新化する
- 最新化したあとは `pip install -r requirements-dev.txt` を実行し、追加された依存パッケージを入れる
  （例: 発話分類で `janome` を使っている。入っていないと `ModuleNotFoundError: No module named 'janome'` でアプリもテストも動かない）
- 依頼された範囲外のファイルを大きく書き換えない（他メンバーの作業と衝突するため）
- 共有ファイル（依存関係・設定・共通型など）を変える場合は PR 説明に明記する
- コミットは Conventional Commits 形式
- 秘密情報（APIキー、`.env` 等）をコミットしない。必要な変数は `.env.example` に名前だけ追加する
- PR を出す前にリンター・テストを実行し、結果を PR に記載する

## プロジェクト情報
- 作るもの: 相談対応（傾聴）トレーニング用の対話システム。システムが相談者役、ユーザが聞き手役
- **生成AI・LLM は使わない**。分類・状態変化・返答・評価はすべてルールベース（企画の要件）
- 構成・データの流れ: `docs/architecture.md` を参照

## コマンド
```bash
pip install -r requirements-dev.txt   # セットアップ（Python 3.11 以上）
streamlit run app.py                  # アプリ起動（http://localhost:8501）
pytest                                # テスト
ruff check . && ruff format .         # リント・整形
```

## 変更時の注意
- キーワード・返答文・評価ルール・シナリオは `data/*.yaml` で管理する。プログラムに直接書かない
- `azile/models.py` は全モジュール共通の型定義。変更時は PR に「共有ファイルへの影響」を書く
- 依存パッケージを追加・変更したら `requirements.txt`（開発用は `requirements-dev.txt`）に書き、PR に明記する
- 分類のルールを変えたら `tests/cases/classification.yaml` のケースが全件通ることを確認する
  （分類ルールの説明: `docs/classification_rules.md`）
- シナリオの書き方（facts / topics / min_trust など）は `docs/scenario_guide.md` を参照
- 新しいシナリオを追加したら `pytest`（`tests/test_data.py` が形式をチェックする）を実行する
