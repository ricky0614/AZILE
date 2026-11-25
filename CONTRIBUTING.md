# 開発フロー

## ブランチ運用
- `main` は常に動く状態を保つ。直接 push しない（PR経由でマージ）
- 作業ブランチ名: `<種別>/<担当者>-<短い説明>`
  - 例: `feat/alice-login-form`, `fix/bob-null-check`, `docs/carol-readme`
  - AIエージェントが作るブランチもこの形式に合わせる（担当者名は指示した人）
- 1ブランチ = 1つの Issue / 小さな単位。大きな変更は分割する

## 作業の進め方
1. Issue を作成し、自分をアサインする（作業の重複防止）
2. 最新の `main` からブランチを切る: `git switch main && git pull && git switch -c feat/<name>-<topic>`
3. こまめにコミットし、作業中でも早めに Draft PR を出す
4. マージ前に `main` を取り込み（rebase 推奨）、コンフリクトは自分で解消する
5. 最低1人のレビュー承認 + CI 成功でマージ（Squash merge 推奨）

## コミットメッセージ
[Conventional Commits](https://www.conventionalcommits.org/ja/) に従う:
`feat: ...` / `fix: ...` / `docs: ...` / `refactor: ...` / `test: ...` / `chore: ...`

## コンフリクトを減らすコツ
- 担当領域（ディレクトリ・機能）を Issue で明確にする
- 共有ファイル（設定・型定義・ルーティング等）の変更は小さく、早くマージする
- 長期間ブランチを放置しない
