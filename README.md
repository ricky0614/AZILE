# AZILE

相談対応（傾聴）を練習するための対話トレーニングシステムです。
システムが相談者役、あなたが聞き手役になって対話し、終了後に対応を項目ごとに評価・フィードバックします。
分類・反応・評価はすべてルールベースで、評価の理由を具体的に示します。

## 動かし方
```bash
pip install -r requirements-dev.txt
```
```bash
streamlit run app.py
```
ブラウザで http://localhost:8501 が開きます。テストは `pytest` で実行します。

## 開発に参加する
1. リポジトリを clone する
2. `CONTRIBUTING.md` のブランチ運用・PRルールを確認する
3. AIエージェントを使う場合、エージェントは `AGENTS.md`（Claude Code は `CLAUDE.md` 経由）を読み込みます

## ドキュメント
[ドキュメント案内](docs/README.md) — 利用ガイド、設計資料、開発資料、作業記録の一覧

まず使う場合は[操作ガイド](docs/user-guide.md)、開発に参加する場合は[開発フロー](CONTRIBUTING.md)と[エージェント共通ルール](AGENTS.md)を確認してください。
