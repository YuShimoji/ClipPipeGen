# かんばん（board/）

このrepoの作業を、1枚1ファイルのカード（`board/cards/<ID>.md`）で進める。先にpushできた取り方だけが有効。
取り方・振り分け・検収・返し方の決まりは、ここへ写さない。正本は Recordinator の [board/README.md](https://github.com/YuShimoji/Recordinator/blob/main/board/README.md)（端末では `D:\AI-Runs\board-work\Recordinator\board\README.md`）。
取る時は `recordinator board next --repo <このrepoの自分のclone> --agent <担当> --device <端末>` を使い、正本を読めない時は、カードを取らずに理由を返す。

## ClipPipeGenでの置き方（2026-12-20）

- 作業の正本はこのかんばんと `CONTINUATION.md`。Recordinator の Task への書き込みは 2026-12-19 に止めた（本人「機能してないので止めてよいです」）。
- 採否は測れる基準で自動判定する（`judge-output`、本人 12/20）。カードの完了条件も、判定の accept・ファイルの有無・試験の通過など測れる形にする。
- 素材不足で止めない。素材は U9・J 端末で取得から始める（本人 12/19）。
- 権利・公開・投稿の判断と、OAuth などの認証はカードにしない（本人の一歩）。
- 動画・音声・画面に触れるカードには、次の1行を本文に入れる。「動画・音声・画面の確認は、音を鳴らさず窓を出さずに行う（ffprobe・ffmpeg、画面は headless か画面外描画で消音）。プレイヤー・ブラウザ・既定のアプリで動画や音声を開かない。」
- 本人の見た目の採否・所見を求めるカードには、次の1行も入れる。「本人へは全編を渡さず、判断点ごとの抜粋をつないだ2分以内の1本とコマ一覧だけを渡す。全編の確認は担当が機械で行う（INVARIANTS「本人へ動画の全編を渡さない」）。」
