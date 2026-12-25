# AGENTS.md — ClipPipeGen

最初に [docs/INDEX.md](docs/INDEX.md) を読み、当たる行の先だけを開く。

- 作業範囲は ClipPipeGen。別リポは本人が明示した範囲だけ扱う。NLMYTGen は存在確認・場所の解決と CLI subprocess 経由の利用に限る。

- 作業はかんばん（[board/README.md](board/README.md)）のカードを1枚ずつ取って進める（2026-12-20 本人）。Recordinator の Task への書き込みは 2026-12-19 に止めた。本人の判断待ちだけ Recordinator の問いにする（Project ID: `p6313bfe824`）。
- 新しい作業は自分で始めず、`recordinator board add` でカードにしてから `board next` で振り分ける（2026-12-21 本人）。
- 担当AIと検収AIは名指ししない（本人 2026-12-25「他のカードもモデル指定はユニバーサルにしたい」）。書き方（AIの案）は `--for-agent claude,codex,antigravity,haiku --review peer`。要る端末は `--for-device`、画面・配備・clone外への保存などは `--needs` に書く。`--kind` と `--prefer` は名指しが入るので、REC-124（Recordinator）が済むまで付けない。
- 共通の開発思想は `~/.claude/docs/ops/principles.md`（正本は Recordinator の `docs/PRINCIPLES.md`）。文書・作業場所を増やす前に読む。

## 動画・音声・画面の確認（2026-12-23 本人「動画の確認は音なし・ウィンドウを出さない形」）

- 動画・音声・画面の確認は、音を鳴らさず窓を出さずに行う（ffprobe・ffmpeg、画面は headless か画面外描画で消音）。プレイヤー・ブラウザ・既定のアプリで動画や音声を開かない。
- 画面の検査は `npm start -- --remote-debugging-port=<番号>` で起動する。窓は出ず、音も鳴らない（`gui/main.cjs` の `quietMode`）。操作と画面の画像は、その番号へつないで行う。`--quiet` でも同じ。かんばんの担当の起動は、指定が無くてもこの形になる。
- カードの「通常GUI」「通常の Electron 起動」「試写」は、この起動で同じ操作をすることを指す。窓を出す意味ではない。
- 窓を出さないと動かない道具（YMM4）は、消音して前面に出さず、再生せず、使い終えたら自分が開いた窓だけを閉じる。
- 聴感は確かめず、未確認と書く。本人が頼んだときだけ再生する。

## 本人に回す作業

- 取得・配置・変換・実行（ダウンロード・所定の場所への配置・形式の変換・コマンドと道具の起動・file の写しと貼り付け）は、担当が行う。
- 本人には、本人にしかできない一歩（ログインの入力・支払い・署名・実物を見聞きしての採否）だけを回す。
- ログインが要る取得は、ログインの画面を開いて本人に入力を頼み、済んだら担当が取得から続ける。
- 本人に回す一歩を記録や案内に書く時は、本人の原文と日付を添える。
- YMM4 のサムネのテンプレ作成と書き出しは、担当が画面操作で行い、本人には出来上がりの採否だけを回す（2026-12-20 本人「本人が　の件は両方ともおすすめにして調整してください」）。
- 出来上がりの採否は測れる基準で自動判定し（`judge-output`）、本人の採否を次へ進む条件にしない（2026-12-20 本人「採否は測れる基準で自動判定し、本人の採否を次へ進む条件にしないでください」）。本人の判定は後から来れば覆りとして扱う。
- 本人の原文が無い「本人が取る」「本人が置く」「本人が貼る」を、記録や案内に書かない（共通の開発思想「本人に回す作業」、2026-12-20 本人「ログインを済ませれば進められるはずです」）。

## Git 運用

- destructive git 操作（force push / reset / 履歴改変 / 未確認の大量削除）と他リポへの push は実行前にユーザー確認を取る。
- 通常の commit / push は、スライス区切り・論理的にまとまった変更ごとに assistant 判断で実行してよい。main 直 push は許容する。
- 公開リポジトリのため、作業 clone の `git config` 設定は [README.md](README.md) と [.githooks/pre-commit](.githooks/pre-commit) に従い、個人アドレスで commit しない。
- テストは過剰に増やさず、実装リスクに対して必要な最小 smoke / critical negative を優先する。

## Worktree cleanup

- Before code or docs edits, classify dirty state into active-scope tracked files, unrelated tracked modifications, untracked files, ignored generated/cache files, and active retained preview session artifacts.
- Restore unrelated tracked modifications and delete unrelated untracked/temp/cache files with path-scoped commands.
- Do not run broad ignored cleanup while an active `episodes/.../human_preview_session/` is retained for pending human review.
- Keep `episodes/` ignored and keep `git ls-files episodes` empty unless an explicit private/artifact-store strategy is approved.

## 完了報告と地図

- 完了報告の構成と禁止事項は [docs/AGENT_OPERATION_CONTRACT.md](docs/AGENT_OPERATION_CONTRACT.md)「Report Format」「Prohibited Report Contents」に従う。
- 報告は自然文で「実体ある内容」を書き、変更の意味・根拠・残る不確実性・次の一手を論理鎖でつなぐ。複数項目は比較表にし、違う bottleneck を解く 2〜4 個の入口を示す。空ラベル（`summary` / `evidence` 等）や bare path list・test 名だけの説明は使わない。スライス区切りでは drift を内部確認し、発火時だけ自然文で触れる。cross-project 作業のみ冒頭に 1 行 `Scope: ...` を置く。
- 報告の最後に本人が次に送るとよい依頼があるときは、情報文字列 `next-prompt`（`.promptpalette/flow.json` の場面 id が分かれば `step=<場面id>` や `step=<ループid>/<場面id>`）のコードブロックに依頼文だけを書く（分岐時は最大3つ、無ければ書かない）。
- 地図は `.promptpalette/flow.json`。2回以上または「毎回」「いつも」と言われた依頼は該当場面の `prompts` へ登録する（名前10文字前後、原文ベース、`global:<id>` 重複なし、`owner: user` 本文は変えず案を報告、秘密・個人情報・会話内容禁止）。編集後は `outputs/PromptPalette/PromptPalette.exe --check-flow .promptpalette/flow.json`（PowerShell は `| Out-String`、Bash は `| cat`）の終了コード0を確認して commit する。

growth-baseline: files=426 md=62 worktrees=1
