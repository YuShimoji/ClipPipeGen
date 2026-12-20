# かんばん（board/）

このフォルダのカードは、どの担当（Claude・Codex・Antigravity・Haiku など）でも、どの端末（U9・J・Thank・クラウド）でも、1枚ずつ取って進める作業の一覧です。
カードは `board/cards/<ID>.md` の1ファイルで、gitが取り合いの鍵です。
先にpushできた取り方だけが有効です。

## 取る

1. `git pull --ff-only` で最新にする。
2. `status: ready` で、`depends` のカードがすべて `done`、`device`・`agent` が自分に合うものを、IDの若い順に選ぶ。
   `status: doing` でも `claimed_at` から `lease_hours` を過ぎたカードは、期限切れとして取ってよい。
3. `status: doing`、`owner: <担当>@<端末>`、`claimed_at: <UTCの時刻>` に書き換え、履歴に1行足して、そのカードだけをcommitしてpushする。
4. pushが拒まれたら、別の担当が先に取った。自分のcommitを捨てて1からやり直す。

Recordinatorがある端末では `recordinator board next --agent <担当> --device <端末>` が1から4をまとめて行う。

## 進める・終える・止まる

- 1度に持つのは1枚だけ。
- 長くかかるときは `lease_hours` が切れる前に `claimed_at` を更新してpushする（`board renew`）。
- 終えたら `status: done` と、`done_when` を満たした証拠（commit・ファイル・リンク）を `result` に書いてpushする（`board done --result`）。
- 本人の判断が要るときは、推奨で先へ進めないかをまず考える。
  進めないときだけRecordinatorに問いを出し（`recordinator ask`）、カードを `status: blocked`、`blocked_reason`・`question` に問いのIDを書いてpushする（`board block`）。
  問いが閉じると `board unblock` で `ready` に戻る。
- 取得・配置・変換・実行は担当が行う。本人に回すのはログインなど本人にしかできない一歩だけ。
- 自分では終えられないと分かったら、理由を履歴に書いて `status: ready` に戻す（`board release`）。

## カードを足す

`recordinator board add --prefix <接頭辞> --title <題名> --done-when <測れる完了条件>`。
手で足すときは、既存のカードを写して `id` を次の番号にする。
`done_when` は、誰が見ても満たしたか分かる一行にする（「良くなった」ではなく「判定がaccept」「誤り率5%未満」）。

## ClipPipeGenでの置き方（2026-12-20）

- 作業の正本はこのかんばんと `CONTINUATION.md`。Recordinator の Task への書き込みは 2026-12-19 に止めた（本人「機能してないので止めてよいです」）。
- 採否は測れる基準で自動判定する（`judge-output`、本人 12/20）。カードの完了条件も、判定の accept・ファイルの有無・試験の通過など測れる形にする。
- 素材不足で止めない。素材は U9・J 端末で取得から始める（本人 12/19）。
- 権利・公開・投稿の判断と、OAuth などの認証はカードにしない（本人の一歩）。
