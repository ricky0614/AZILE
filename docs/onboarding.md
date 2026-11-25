# メンバー接続ガイド

AZILE リポジトリ（https://github.com/ricky0614/AZILE）に参加して、各自の環境から開発できるようにするための手順です。

## 1. オーナー（ricky0614）がやること
1. **Settings → Collaborators → Add people** でメンバーの GitHub ユーザー名を招待する
2. メンバーに招待を承認してもらう（メール、または https://github.com/ricky0614/AZILE/invitations）

> 補足: 非公開リポジトリかつ GitHub Free プランでは、`main` のブランチ保護ルールを設定できません。
> そのため「`main` に直接 push しない」は `AGENTS.md` / `CONTRIBUTING.md` のルールとして全員（AI含む）で守ります。
> 強制したい場合は、リポジトリを公開にするか GitHub Pro / Team にアップグレードします。

## 2. メンバー全員がやること
1. 招待を承認する
2. 自分の環境に合わせて、以下のいずれか（複数可）を設定する
3. `CONTRIBUTING.md` と `AGENTS.md` を一読する
4. 動作確認として「接続確認」（下記）を行う

---

### A. Claude Code（ローカルPCのCLI / デスクトップアプリ / IDE拡張）
```bash
git clone https://github.com/ricky0614/AZILE.git
```
```bash
cd AZILE
```
```bash
claude
```
- `CLAUDE.md` → `AGENTS.md` が自動で読み込まれ、共通ルールに従って動きます
- push には Git の認証が必要です（`gh auth login` 推奨、または SSH 鍵 / Personal Access Token）
- PR 作成に `gh` CLI を使うと便利です

### B. Claude Code on the web（claude.ai/code）
1. https://claude.ai/code を開く
2. GitHub アカウントを接続する（未接続の場合 https://claude.ai/connect-github）
3. Claude GitHub App のインストール先に `ricky0614/AZILE` が含まれていることを確認する
   - 他人所有のリポジトリなので、App のインストールはオーナー（ricky0614）側で `AZILE` を許可しておく必要があります
4. 新しいセッションを開始し、リポジトリに `ricky0614/AZILE` を選択する

### C. Codex（ChatGPT の Codex / Web）
1. https://chatgpt.com/codex を開き、GitHub を接続する
2. ChatGPT Connector（GitHub App）のアクセス許可に `ricky0614/AZILE` を追加する
   - 他人所有のリポジトリの場合、オーナー側での許可が必要になることがあります
3. 環境（Environment）を作成し、リポジトリに `ricky0614/AZILE` を選ぶ
- Codex は `AGENTS.md` を自動で読み込みます

### D. Codex CLI（ローカル）
```bash
git clone https://github.com/ricky0614/AZILE.git
```
```bash
cd AZILE
```
```bash
codex
```
- `AGENTS.md` が自動で読み込まれます

### E. その他のツール（Cursor、GitHub Copilot など）
- clone して開けば作業できます。ツールが `AGENTS.md` を自動で読まない場合は、最初に「`AGENTS.md` と `CONTRIBUTING.md` を読んで従って」と指示してください

---

## 3. 接続確認
各メンバーは以下を行い、push と PR まで通ることを確認します（AIエージェントに頼んでもOK）。

1. ブランチを作成: `chore/<自分の名前>-hello`
2. `docs/members.md` の自分の行の「接続確認」を ✅ にし、空欄を埋める（未記載なら行を追加）
3. コミット（例: `chore: add <名前> to members`）して push
4. PR を作成し、誰か1人にレビューしてもらってマージ

これで「clone → ブランチ → push → PR → マージ」の流れが全員通ることを確認できます。
