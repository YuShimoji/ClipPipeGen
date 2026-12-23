# AGENTS.md — ClipPipeGen

このファイルは AI エージェントの入口。境界・read order・再アンカリング手順を定める。運用ルールの正本は [docs/INVARIANTS.md](docs/INVARIANTS.md)、自動化境界は [docs/AUTOMATION_BOUNDARY.md](docs/AUTOMATION_BOUNDARY.md)。

## スコープ境界

- **本リポは ClipPipeGen のみを扱う**。NLMYTGen を含む他リポの中身は読まない・書かない（存在の確認と場所の解決は可。詳細は `.claude/CLAUDE.md`）。
- ユーザーが cross-project 作業を明示した場合のみ、その明示範囲だけ扱う。
- 再利用は **CLI subprocess 経由のみ**。NLMYTGen のソースコードを直接 import しない、コピーしない。

## 再開時の read order（最小）

1. [README.md](README.md) — 何のプロジェクトか
2. [CONTINUATION.md](CONTINUATION.md) — 現在地・判断待ち・次の一手
3. [docs/INVARIANTS.md](docs/INVARIANTS.md) — 非交渉条件
4. [docs/AUTOMATION_BOUNDARY.md](docs/AUTOMATION_BOUNDARY.md) — integration マップ・実装済／未実装の区分

- 共通の開発思想は `~/.claude/docs/ops/principles.md`（正本は Recordinator の `docs/PRINCIPLES.md`）。
- 作業はかんばん（[board/README.md](board/README.md)）のカードを1枚ずつ取って進める（2026-12-20 本人）。Recordinator の Task への書き込みは 2026-12-19 に止めた。本人の判断待ちだけ Recordinator の問いにする（Project ID: p6313bfe824）。
- 新しい作業は自分で始めず、`recordinator board add --kind <research|prep|implement|test|fetch|judge|design|accept>` でカードにしてから `board next` で振り分ける（2026-12-21 本人）。
- Claude向けは判断・設計・検収（`judge`・`design`・`accept`）だけ。手順の決まった作業（調べもの・下準備・実装・試験の追加・取得や配置）はCodex・Antigravity・Haiku向けにする。

これで足りない時のみ、必要な該当節だけ追加で読む：

- [docs/LANES.md](docs/LANES.md) — レーン責務の詳細
- [docs/FEATURE_REGISTRY.md](docs/FEATURE_REGISTRY.md) — 機能一覧
- [docs/FIRST_SLICE.md](docs/FIRST_SLICE.md) — 現スライスの実装計画
- [docs/SCHEMAS/v1/*.md](docs/SCHEMAS/v1/) — schema 詳細

## 事前確認が必要な操作

以下はリポジトリ破壊や範囲逸脱に直結するため、実行前にユーザー確認を取る：

- destructive git 操作（force push / reset / 履歴改変 / 未確認の大量削除）

## Git 運用

- 通常の commit / push は、スライス区切り・論理的にまとまった変更ごとに assistant 判断で実行してよい。
- main 直 push は許容する。ただし force push、履歴改変、他リポへの push は事前確認を取る。
- 公開リポジトリのため、作業 clone では `git config user.name YuShimoji`、`git config user.email 160492991+YuShimoji@users.noreply.github.com`、`git config core.hooksPath .githooks` を設定し、個人のアドレスで commit しない。
- テストは過剰に増やさず、実装リスクに対して必要な最小 smoke / critical negative を優先する。

## Worktree cleanup

- Before code or docs edits, classify dirty state into active-scope tracked files, unrelated tracked modifications, untracked files, ignored generated/cache files, and active retained preview session artifacts.
- Restore unrelated tracked modifications and delete unrelated untracked/temp/cache files with path-scoped commands.
- Do not run broad ignored cleanup while an active `episodes/.../human_preview_session/` is retained for pending human review.
- Keep `episodes/` ignored and keep `git ls-files episodes` empty unless an explicit private/artifact-store strategy is approved.

## Agent operation / Prompt changes

- Agent operation rules are recorded in [docs/AGENT_OPERATION_CONTRACT.md](docs/AGENT_OPERATION_CONTRACT.md).
- Prompt and spec rewrite rules are recorded in [docs/PROMPT_CHANGE_MANAGEMENT.md](docs/PROMPT_CHANGE_MANAGEMENT.md).
- Reviewable artifacts are listed in [artifacts/ARTIFACTS.md](artifacts/ARTIFACTS.md).
- Do not stop at the first self-review, first test failure, or minor ambiguity when a reversible scoped fix is clear.
- True stop conditions are destructive operations, rights/publication judgment, credentials/OAuth/payment, cross-repo file access, production/public acceptance, active preview deletion, or repeated blockers after scoped fixes.
- Agent handoff prompts must contain only execution instructions. Monitoring comments, rationale, model UI wording, and supervision-only notes stay outside the prompt block.

## 完了報告フォーマット

非自明な作業では、以下の内容を自然な日本語見出しで実体ある内容として含める。空欄テンプレートとして並べない。

1. Summary
2. Changed files
3. Artifacts
   - artifact_id
   - repo_relative_path
   - preview_url or open_command
   - screenshot/contact-sheet/storyboard if applicable
4. Commands run and results
5. Validation
6. Decision packet, if user judgement is needed
7. Blockers, only if true stop condition
8. Next complete prompt for another Agent, only when handoff is requested

報告には internal reasoning settings、model UI terms、depth labels、unsupported claims、unverified full paths を含めない。

報告の最後に、本人が次に送るとよい依頼があるときは、情報文字列 `next-prompt` を付けたコードブロックで書く。中身は本人がそのまま送れる依頼文だけにし、前置き・説明・宛名を入れない。本人の判断で分かれるときは選択肢ごとに1つずつ、最大3つ。次の依頼が無いときは書かない。依頼文が `.promptpalette/flow.json` のどの場面へ進むものか分かるときは、情報文字列に `step=<場面id>`（例 `next-prompt step=review`、別のループなら `step=<ループid>/<場面id>`。idは半角英数字と `_ . -`）を付ける。PromptPalette の補完窓がこのブロックを取り出し、その場面のPromptを並べる。

## プロジェクトのワークフロー地図

- 地図は `.promptpalette/flow.json`。形式と動作は PromptPalette リポジトリの `docs/completion-design.md` 11章。PromptPalette は読むだけで、登録・整理はこのリポジトリで作業するAIが行う。
- 本人が同じ依頼を2回以上送った、または「毎回」「いつも」と言った依頼は、該当する場面の `prompts` へ登録する。名前は10文字前後。本文は本人の原文を基にし、送信・実行の意味を足さない。全体の登録Prompt（`global:<id>`）にある本文は二重に書かない。
- 場面とつながりが実際の進め方とずれたら直す。`owner: user` のPromptの本文は変えず、変える案を報告する。
- 秘密情報・個人情報・会話の内容を書かない（このファイルはGitで共有される）。
- 編集したら PromptPalette リポジトリの `outputs/PromptPalette/PromptPalette.exe --check-flow .promptpalette/flow.json`（このリポジトリのルートで実行） で形式を確かめてからcommitする。出力を待つにはパイプを付ける（PowerShell は `| Out-String`、Bash は `| cat`）。終了コード0が合格。

## 動画・音声・画面の確認（2026-12-23 本人「動画の確認は音なし・ウィンドウを出さない形」）

- 動画・音声・画面の確認は、音を鳴らさず窓を出さずに行う（ffprobe・ffmpeg、画面は headless か画面外描画で消音）。プレイヤー・ブラウザ・既定のアプリで動画や音声を開かない。
- 画面の検査は `npm start -- --remote-debugging-port=<番号>` で起動する。窓は出ず、音も鳴らない（`gui/main.cjs` の `quietMode`）。操作と画面の画像は、その番号へつないで行う。`--quiet` でも同じ。かんばんの担当の起動は、指定が無くてもこの形になる。
- カードの「通常GUI」「通常の Electron 起動」「試写」は、この起動で同じ操作をすることを指す。窓を出す意味ではない。
- 窓を出さないと動かない道具（YMM4）は、消音して前面に出さず、再生せず、使い終えたら自分が開いた窓だけを閉じる。
- 聴感は確かめず、未確認と書く。本人が頼んだときだけ再生する。

## やってはいけないこと

- NLMYTGen 側のファイル編集（CLI 呼び出しは可、編集は不可）
- cross-project 指示なしに他リポのファイルを読む・書く
- 実装済み CLI/GUI の挙動を docs だけで禁止扱いにする

## 命名規則（FEATURE ID）

| プレフィックス | レーン |
|---|---|
| CR-* | Compliance / Rights |
| MS-* | Material Sourcing |
| ED-* | Editing |
| TH-* | Thumbnail |
| PB-* | Publishing |
| INT-* | Integrations（外部 API・AI サービス境界） |
| SH-* | Shared infra（CLI runner・schema validator 等） |

NLMYTGen 側の FEATURE ID（A-* / B-* 等）とは独立。混同しない。

## 状態遷移

- `proposed` — 提案中。実装着手不可。
- `approved` — ユーザー承認済み。実装着手可。
- `in_progress` — 実装中。
- `done` — 実装＋acceptance 完了。
- `hold` — 一時停止。再開条件を明記する。
- `rejected` — 廃止。理由を残す。
- `successor-lane` — 別 ID として後継が起票された。本 ID は閉じる。

## 再アンカリング（context loss 時）

順序：

1. [README.md](README.md) を読む
2. [CONTINUATION.md](CONTINUATION.md) の「現在地」「次の一手」を確認
3. 現スライスに直接関係する箇所だけ追加で読む
4. 不明点があればユーザーに確認、推測で書かない

## 報告スタイル（workspace-wide、2026-05-11 設定）

報告はユーザーがファイルを開かなくても作業の意味が分かる自然文で書く。何を変えた / なぜ workflow・decision に効くか / 残る不確実性 / 次に進められる動き — これらを論理鎖として繋ぐ。

非自明な作業の報告では、以下を「実体ある内容」として出す (空ラベルの穴埋めではなく)：

- **比較表**: 変更・選択肢・残作業が複数あるときは、それらを表で並べる。列名は固定せず、実際の比較軸に合わせて選ぶ (例: `作業 / 目的 / 効果 / 必要条件 / 現在状態 / 次の動き`)。表は本文を補助するもので、本文の代替にしない。
- **次に推奨する作業 / 次の取っ掛かり**: 違う bottleneck を解く 2〜4 個の入口を提示する。例: `Advance` (進める) / `Audit` (見る) / `Excise` (削る) / `Explore` (広げる) / `Verify` (確かめる)。各入口について、どのワークフロー段階の摩擦が減るか・選ぶと次に何が可能になるかを短く添える。

禁止されているのは **機械的な空ラベルの穴埋め** — `summary` / `evidence` / `risk` / `next owner` / `assistant status` / `assistant next` / `差分の焦点` / `次の owner` のような固定英語ラベルや見出しを並べ、その下に薄い 1 行だけ書く形式。これらは内部チェック項目であり出力フィールドではない。日本語の自然な節タイトルを使い、各節の中身を実体で埋める。`P0/P1`・bare path list・test 名だけを説明にしない (証跡として後置するのは可)。

短い Q&A、lookup、方向性の探索質問はこの限りではなく、これまで通り簡潔で良い。

cross-project 作業の冒頭 1 行 scope 宣言 (例: `Scope: NLMYTGen / WritingPage / ClipPipeGen`) は、guardrails の cross-project pattern を満たす最小宣言として使う。毎回再正当化しない。

スライス区切りでは drift を内部チェックする (個別ケース過剰調整 / 工程内最適化 / docs だけ増えて実装に戻れていない / 単発 artifact を統合無しで完了扱い / ユーザーが毎回方向検知を強いられる / 次工程の consumer 不明確)。発火している項目だけ次の一手への影響と合わせて自然文で触れる。発火がなければその旨を一文で済ます。固定見出しを並べる出力はしない。

## Imported Claude Cowork project instructions

共通の開発思想は `~/.claude/docs/ops/principles.md`（正本は Recordinator の `docs/PRINCIPLES.md`）。文書・作業場所を増やす前に読む。

## 本人に回す作業

- 取得・配置・変換・実行（ダウンロード・所定の場所への配置・形式の変換・コマンドと道具の起動・fileの写しと貼り付け）は、担当が行う。
- 本人には、本人にしかできない一歩（ログインの入力・支払い・署名・実物を見聞きしての採否）だけを回す。
- ログインが要る取得は、ログインの画面を開いて本人に入力を頼み、済んだら担当が取得から続ける。
- 本人に回す一歩を記録や案内に書く時は、本人の原文と日付を添える。
- YMM4 のサムネのテンプレ作成と書き出しは、担当が画面操作で行い、本人には出来上がりの採否だけを回す（2026-12-20 本人「本人が　の件は両方ともおすすめにして調整してください」）。
- 出来上がりの採否は測れる基準で自動判定し（`judge-output`）、本人の採否を次へ進む条件にしない（2026-12-20 本人「採否は測れる基準で自動判定し、本人の採否を次へ進む条件にしないでください」）。本人の判定は後から来れば覆りとして扱う。
- 本人の原文が無い「本人が取る」「本人が置く」「本人が貼る」を、記録や案内に書かない（共通の開発思想「本人に回す作業」、2026-12-20 本人「ログインを済ませれば進められるはずです」）。

growth-baseline: files=426 md=62 worktrees=1
