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
- [docs/onboarding.md](docs/onboarding.md) — **最初に読む**: メンバー接続手順（Claude Code / Codex 等）
- [CONTRIBUTING.md](CONTRIBUTING.md) — 開発フロー・ブランチ・コミット規約
- [AGENTS.md](AGENTS.md) — AIエージェント向けの共通ルール
- [docs/architecture.md](docs/architecture.md) — 構成・データの流れ・担当
- [docs/system-diagrams.md](docs/system-diagrams.md) — 現在の構成図・アーキテクチャ図・遷移図
- [docs/user-guide.md](docs/user-guide.md) — 起動方法・練習方法・評価の見方
- [docs/team-work-plan.md](docs/team-work-plan.md) — 6人の作業内容・完了条件・統合手順
- [docs/members.md](docs/members.md) — メンバーと担当・接続確認
- [docs/work-log-2026-12-02.md](docs/work-log-2026-12-02.md) — 2026-12-02 の作業記録
- [docs/work-log-2026-12-15-abe.md](docs/work-log-2026-12-15-abe.md) — 2026-12-15 阿部の作業記録・改善Issueの実装内容
