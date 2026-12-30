# ClipPipeGen GUI (MVP / Phase 1)

episode の artifact を読み取り、状態の確認と一部のローカル CLI 実行を行う operator console。Electron 製。

## 構成

```
gui/
├── main.cjs       # Electron main process（作業領域ルートで `src.cli.main` を spawn、episode 一覧）
├── preload.cjs    # contextBridge（window.clipPipe.*）
├── renderer.html  # 単一ページ・7 タブ（Episode / Rights / Materials / Editing / Preview Pack / Thumbnail / Settings）
├── editor_flow.js # 工程と次の一手・編集案・試写ページ・次の操作への値の引き継ぎ（Episode タブ）
├── lane_tabs.js   # Episode 以外の6タブの表示と、状態・不備の日本語の表
├── renderer.js    # タブ切替・status カード・detail レンダリング・stage 実行パネル・判定フォーム
├── stage_actions.cjs # stage 実行ボタンの定義（CLI 名・固定引数・入力欄）と引数組立て。main と smoke が共用
├── styles.css     # warm light scheme（docs/GUI_CONVENTIONS.md §1 が正本）
├── smoke.cjs      # node 単体での smoke（Electron なし。画面要素と status-episode の pipeline JSON を確認）
└── README.md
```

`package.json` / `package-lock.json` はリポ root に置く。Electron は `npm install` で `node_modules/` に落とす（gitignored）。

## できること

- 作業領域の `episodes/` 一覧（更新日の新しい順、末尾に sample）。行を選ぶとその episode を読む
- 通し stage 11 段（rights → source media → transcript → cuts → context → subtitles → render → NLE export → thumbnail → publish draft → private upload receipt）の状態と根拠ファイル、未完了段の次コマンド。`status-episode` の `pipeline` を表示するだけで、承認や gate ではない
- 1 episode dir の `rights / materials / editing / thumbnail` lane state（ready / blocked / manual_needed / missing）
- `status-episode` の `next_action`（owner / action / reason）
- `bridge_config` の readiness（Settings タブ）

## Phase 2（SH-03b）で追加された実行導線

- `set-compliance` — Rights タブ（status select + checked_by）
- `register-material` — Materials タブの折りたたみ（kind/subkind/file/sidecar/intended_uses/registered_by/material_id）
- `patch-thumbnail` — Thumbnail タブ（input / output_result はエピソード状態から自動 prefill）

## SH-03d・SH-11 で追加された Episode タブの導線

- Pipeline の各 stage 行に、その段を進める既存 CLI のボタンを置く（`stage_actions.cjs` の `STAGE_ACTIONS`）。episode 作成・rights 検証・元動画/音声の取得（URL 指定時は yt-dlp で通信、ローカルファイル指定時はコピー）・文字起こし・edit_pack 作成・cut 生成・文脈確認・字幕案・診断レンダ・長尺動画・NLE 書き出し・サムネ書き出し・publish draft 作成・upload dry-run・episode_pack 作成
- ボタンを押すと stage 実行パネルが開き、既定値を episode から埋めた入力欄・固定引数・通信有無が出る。実行は確認 dialog を経由し、stdout/stderr を逐次表示し、Cancel で子プロセスを止められる。main 側は spec の whitelist から引数を組み立て、任意 command は受け付けない
- 判定のある段（rights / cuts / context / subtitles / render / NLE export / publish draft）には「判定を記録…」を置く。rights_acceptance の対象は rights_manifest と publish_draft で、既定値は episode 内の両ファイル。Upload dry-run は最新の current な rights_acceptance receipt を既定で使う。kind・verdict・scope・reviewer・notes・対象ファイル・receipt path を本人が入力し、`record-decision` で SHA-256 に結び付いた receipt を書く。判定・範囲・判定した人は空で開き、GUI が代筆しない
- 「Episode pack and decisions」に episode_pack の状態（missing / current / stale / invalid）と判定 receipt の一覧（current / stale）を出す

各実行ボタンは **確認 dialog を必ず経由**する（[docs/GUI_CONVENTIONS.md §5](../docs/GUI_CONVENTIONS.md)）。dialog には対象 command 文字列、summary、reason の 3 要素が表示される。実行後の結果（exit code / stdout tail / stderr tail）は form 直下の領域に出る。`status-episode` の自動 refresh により lane state badge も更新される。

未実装のためまだ GUI にないこと：

- YouTube への実 upload と OAuth（CLI の `youtube-auth` / `upload-youtube` は実装済み。GUI は `upload-youtube --dry-run` までで、smoke が dry-run 以外の upload ボタンを拒否する）
- public 化
- rights_manifest の source_video・talents の入力（入力用 CLI が未実装。Rights 行の「Validate rights」で不足項目は確認できる）
- 背景切り抜き API 呼び出し
- `.ymmp` ゼロ生成

これらは必要になった時点で通常の integration / feature として追加する。

## セットアップ

新しい端末では、Python や ffmpeg も含む [README の「別の端末で始める」](../README.md#別の端末で始めるwindows) から始める。GUI だけなら次のとおり。

```bash
# リポ root で
npm install
```

`node_modules/` に Electron が入る。lockfile (`package-lock.json`) は repo にコミットする方針（再現性のため）。

## 実行

```bash
# リポ root で
npm start                 # Electron 起動
npm start -- --remote-debugging-port=9222  # 担当の検査用。窓を出さず消音（--quiet も同じ）
npm run smoke             # Node 単体 smoke（Electron なし、status-episode JSON shape を確認）
npm run smoke:electron    # Electron を --smoke で起動・即終了（バイナリ動作確認）
```

Python が PATH にない場合は環境変数で指定：

```bash
CLIPPIPEGEN_PYTHON=/path/to/python npm start
```

episode が別の checkout にある場合（worktree で GUI を試すとき等）は作業領域ルートを指定する。`episodes/`・ledger の相対パス・`config/` はこのルートから読み、Python コードは GUI のあるリポから読む。Settings タブの Workspace に現在値が出る。

```powershell
$env:CLIPPIPEGEN_WORKSPACE = 'C:\work\ClipPipeGen'; npm start
```

## 既知の前提

- Python 3.10+ が PATH 上にあるか、`CLIPPIPEGEN_PYTHON` で指定されている
- リポ root の `episodes/<id>/` または `samples/episode_example/` が存在する（`renderer` の Episode dir 入力で指定）
- Settings タブで bridge config の状態が確認できる。`config/nlmytgen_path.json` がない場合は `config/nlmytgen_path.json.example` を参照

## 関連

- [docs/GUI_MVP_SCOPE.md](../docs/GUI_MVP_SCOPE.md) — MVP 範囲
- [docs/GUI_CONVENTIONS.md](../docs/GUI_CONVENTIONS.md) — UI 規約（NLMYTGen 整合用、整合-A）
- [CONTINUATION.md](../CONTINUATION.md) — 現在のスライス
