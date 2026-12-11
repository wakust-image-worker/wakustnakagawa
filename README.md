# wakust 自動再投稿

公開中の自分の記事を、毎日 18:03 (日本時間、予備で 19:33・21:03 にも起動) に、2つのアカウントそれぞれで「現在の日時で再投稿する」で上げ直します。

- 対象: 公開中の全記事（非公開・下書きはスキップ。新しく公開した記事も自動で対象になります）
- サイトのルール「1カテゴリー1日4記事まで」は、送信前にサイト自身の上限チェックで確認し、超える分はスキップします
- 今日すでに投稿・再投稿した記事はスキップします（サイトの仕様）
- 本文・タイトル・価格・タグは変更しません（編集画面の内容をそのまま再送信）

## セットアップ（GitHub Actions、初回のみ）

1. GitHub で **Private（非公開）** の新しいリポジトリを作る（例: `wakust-auto-repost`）
2. このフォルダの次の3つをアップロード（「Add file」→「Upload files」）
   - `wakust_repost.py`
   - `README.md`
   - `.github/workflows/repost.yml`（フォルダ構成ごと。ブラウザからなら「Add file」→「Create new file」で名前欄に `.github/workflows/repost.yml` と入力して中身を貼り付け）
3. リポジトリの Settings → Secrets and variables → Actions → 「New repository secret」で3つ登録
   | Name | Value |
   |---|---|
   | `WAKUST_EMAIL` | ログイン用メールアドレス |
   | `WAKUST_PASSWORD` | パスワード |
   | `WAKUST_DEVICE_ID` | `ea2b8f96cab78eb630a967915f1994591351`（毎回同じ端末として扱わせるための値） |
   | `WAKUST_EMAIL_2` | 2つ目のアカウントのメールアドレス |
   | `WAKUST_PASSWORD_2` | 2つ目のアカウントのパスワード |
   | `WAKUST_DEVICE_ID_2` | `883cb4641f55d615e55aa590baaeb290a1f1` |
4. Actions タブ → 「wakust daily repost」→「Run workflow」で `dry_run` にチェックを入れて実行し、ログに `DRY-RUN: 再投稿可能` が並べば準備完了

以降は毎日自動で動きます。結果は Actions タブのログで確認できます（失敗すると GitHub から通知メールが届きます）。

## メモ

- 時刻を変えるには `.github/workflows/repost.yml` の `cron` を変更（UTC 表記。日本時間 −9 時間）
- 特定の記事を除外するには、workflow の最後の行を `python wakust_repost.py --exclude 記事ID,記事ID` に変更
- パスワードを変えたら `WAKUST_PASSWORD` の Secret も更新してください
- ログインでメール認証（二段階認証）を求められるようになった場合は自動ログインできず、ログに表示されます
