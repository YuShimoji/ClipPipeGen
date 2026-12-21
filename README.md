# ClipPipeGen

> 現在地・判断待ち・次の一手は [CONTINUATION.md](CONTINUATION.md) が正本。機能の全件は [docs/FEATURE_REGISTRY.md](docs/FEATURE_REGISTRY.md)、過去の slice（OUT-01〜OUT-13、ED-07〜ED-12、JP/HoloEN pilot）の経緯は各 `docs/output_layer/*.md` と `git log` にある。

ホロライブ等の VTuber 切り抜き動画制作を、権利・素材・編集・サムネ・投稿の4レーンで半自動化する制作補助ツール。

## このリポジトリの位置付け

- 元動画 → 素材取得 → rights 記録 → カット候補 → 字幕案 → サムネ slot patch → upload までを接着する Python ツール群。
- 動画レンダリング・字幕焼き込み・音声合成・公開操作は、実装された integration / 外部ツール / GUI 導線で段階的に扱う。
- [NLMYTGen](https://github.com/YuShimoji/NLMYTGen) とは別リポ。共有は CLI / schema / module 単位のみ。GUI は共有しない。

## 4レーン

| レーン | 責務 | 主成果物 |
|---|---|---|
| Compliance / Rights | 権利・出典・状態の記録 | `rights_manifest.json` |
| Material Sourcing | 素材取得・背景切り抜き受領・素材台帳（横断レイヤー） | `material_ledger.json` / 透過PNG＋sidecar |
| Editing | カット候補・字幕案・YMM4/NLE 配置データ | `edit_pack.json` |
| Thumbnail | YMM4 サムネテンプレ slot patch | patched `.ymmp` |
| Publishing | metadata draft・upload | `publish_draft.json` |

詳細: [docs/LANES.md](docs/LANES.md)

## North Star

- rights / material / edit / thumbnail / publishing の情報を episode 単位でつなぎ、制作作業を止めない。
- 外部素材取得・背景切り抜き・upload は通常の integration 候補として扱う。未実装なら「未実装」と表示し、禁止扱いにしない。
- 権利・出典・利用条件は readback と判断材料として残す。`pending` / `unverified` / `unknown` などの値だけで local CLI を止めない。
- YMM4 / 外部 NLE / YouTube など外部ツールとの境界は integration として明示し、必要になった順に実装する。

詳細: [docs/INVARIANTS.md](docs/INVARIANTS.md) / [docs/AUTOMATION_BOUNDARY.md](docs/AUTOMATION_BOUNDARY.md)


## 開発の入口

[第1段階の開発計画と通常GUIの機能契約](docs/GUI_MVP_SCOPE.md)に、配信探索から一場面の編集、全編試写、追加取得・間の修正と再出力までの操作と検証条件をまとめている。着手位置と独立した本人判定待ちは[現在地](CONTINUATION.md)を参照。

ED-13（S2 evidence-linked comparison）は大空スバル通常配信の同時二画面比較。判定対象は `clip-s2-subaru-evidence-linked-comparison-v1-002`（MP4 SHA `a959dc50…c72d00f`）。review package は Git 対象外のため、別端末では実体を照合し、不足時に復元する。判定は `record-evidence-linked-comparison-decision` で対象版に記録する。

詳細: [docs/output_layer/S2_EVIDENCE_LINKED_COMPARISON.md](docs/output_layer/S2_EVIDENCE_LINKED_COMPARISON.md) / [docs/FIRST_SLICE.md](docs/FIRST_SLICE.md)


## 別の端末で始める（Windows）

Claude などのアプリ内ではなく、**普通の PowerShell** で実行する。アプリ内で `%LOCALAPPDATA%` に作ったフォルダは、そのアプリにしか見えないことがある。

1. 道具を入れる。終わったら PowerShell を開き直す。

```powershell
winget install --id Git.Git -e
winget install --id Python.Python.3.11 -e
winget install --id OpenJS.NodeJS.22 -e
winget install --id Gyan.FFmpeg -e
winget install --id yt-dlp.yt-dlp -e
```

2. 取得して依存を入れる。

```powershell
git clone https://github.com/YuShimoji/ClipPipeGen.git
cd ClipPipeGen
git config user.name YuShimoji
git config user.email "160492991+YuShimoji@users.noreply.github.com"
git config core.hooksPath .githooks
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
npm.cmd ci
```

3. 字幕用の「けいふぉんと」を入れる。入手先と照合用の SHA-256 は [字幕 profile](src/integrations/render/profiles/production_subtitle_v1.json) の `font` にある。版が違うと本番字幕の描画は止まる。

4. 動作を確かめて GUI を起動する。

```powershell
$env:CLIPPIPEGEN_PYTHON = "$PWD\.venv\Scripts\python.exe"
.\.venv\Scripts\python.exe -m pytest -q
npm.cmd run smoke
npm.cmd start
```

Electron の本体は最初の起動時に取得されるため、初回だけ通信と待ち時間がある。

以降の文書にある `python` は `.\.venv\Scripts\python.exe` に読み替える。yt-dlp は 2026.12.06 以降を使う（それより前は YouTube の取得が 403 で失敗した）。

### 素材の取得から全編まで一回で通す

```powershell
python -m src.cli.main make-episode --episode-id <ID> --source-url <配信URL> --section 1:23:00-1:26:30 `
  --registered-by user:<名前> --model <ggml-large-v3-turbo-q5_0.bin のパス> --vad-model <silero のパス>
```

切り抜き動画から始めるとき（元配信と区間を自分で決めて、そのまま make-episode へ進む。途中で質問しない）:

```powershell
python -m src.cli.main trace-clip-source --clip-url <切り抜きのURL> --make --registered-by user:<名前> [--source-url <元配信を決めてあるとき>]
```

区間は次の順で最初に決まったものを使い、どの決め方だったかを `episodes/_trace/<切り抜きID>/decision.json` に残す: (1) 説明欄の時刻、(1b) 切り抜きの字幕を元配信の字幕から探す（動画を取得しない。動画が 403 の端末でも決まる）、(2) 切り抜きの音声を元配信の音声から探す（音声だけを取得して照合。説明欄に時刻が無くても決まる）、(3) 元配信のよく再生された所（YouTube のヒートマップ）、(4) 切り抜きそのもの。whisper.cpp のモデル（`--model`・`--vad-model`）を省くと、README 下表の固定 URL から一度だけ取得し SHA-256 を確かめて `%LOCALAPPDATA%\ClipPipeGen\models` に置く。Windows で whisper-cli が無ければ同じく固定の ZIP から入れる。採否は描画後に `judge-output` が測れる基準（技術・切り抜き場面との一致・発話の割合・尺）で決め、その判定で次へ進む（本人 2026-12-20）。

区間の取得→音声の切り出し→採用→文字起こし（whisper.cpp）→字幕案→全編の描画（元動画の音声、字幕焼込み）→仮の判定つき判定依頼→共有フォルダ（`CLIPPIPEGEN_SHARED_ROOT` があれば判定用の写しと Episode を送る）まで進める。途中で止まった工程と理由は `episodes/<ID>/runs/make_*.json` に残り、もう一度実行すると済んだ工程を飛ばして続きから進む。GUI では Source media の「Make full episode (one run)」。

### 題名とサムネを付けて全編を試写する（単位4）

```powershell
python -m src.cli.main make-preview-entry --episode-dir episodes\<ID> --title "<仮題>" --made-by user:<名前> [--frame-time 12.5]
python -m src.cli.main export-preview-entry --episode-dir episodes\<ID> --entry-id entry_001 --dest-dir "$env:CLIPPIPEGEN_SHARED_ROOT\reviews\<ID>\entry_001"
python -m src.cli.main import-viewing-notes --episode-dir episodes\<ID> --notes <保存したJSON> --viewer user:<名前> --setting "スマホ横・音あり・1倍"
```

- 現行出力の実際のコマから 1280x720 のサムネを切り出し、題名と並べた視聴ページ（`review/entries/<entry>/index.html`）を作る。出力そのものは変えない。題名やコマを変えるたびに新しい entry になり、どれも同じ出力の SHA-256 を指す。
- `export-preview-entry` はページ・サムネ・動画を一つのフォルダへ写す（Drive の共有フォルダに置けばスマホで開ける）。写した動画の SHA-256 を確かめる。
- ページではサムネと題名を先に見せ、再生後は「いまの位置に記録」で気づきを時刻つきで残し、見終わった直後の第一声と一緒に JSON で保存する。`import-viewing-notes` がその時刻を使用IDと元動画の時刻に直して `review/findings.json` に残す。GUI では Thumbnail の「Make preview entry」「Import viewing notes」。

### 端末をまたいで Episode を続ける（Drive の共有フォルダ）

素材・編集・出力は Git に入らない。Planner007・J 端末・U9 のどれでも続けられるよう、Google Drive for desktop で全端末から見えるフォルダを共有フォルダにする。

```powershell
$env:CLIPPIPEGEN_SHARED_ROOT = "G:\マイドライブ\video-generation\ClipPipeGen\shared"   # 端末ごとのドライブ文字に合わせる
python -m src.cli.main list-shared-episodes                       # 共有フォルダにある Episode と最後に送った端末
python -m src.cli.main pull-episode --episode-id <ID>             # episodes\<ID>\ に復元（作業を始める前）
python -m src.cli.main push-episode --episode-dir episodes\<ID>   # 共有フォルダへ送る（作業を区切ったら）
python -m src.cli.main episode-sync-status --episode-dir episodes\<ID>
```

- 動画・音声・出力は中身の SHA-256 ごとに一度だけ置き（`objects/`）、JSON などは Episode ごとに置く（`episodes/<ID>/`）。コピーのたびに SHA-256 を確かめる。
- 別の端末が後から送っていたら push は止まる（先に pull）。手元で変えたファイルを上書きしそうなら pull が止まる。どちらも消さない。
- Drive がまだ素材を下ろしていなければ pull は `incomplete` で止まる。少し待ってもう一度 pull する。
- 台帳の素材が Episode フォルダの外にあると push の結果に `outside_episode` として出る。Episode の中へ移してから送る。

### 使うときだけ入れるもの

| 道具 | 使う場面 | 入れ方と置き場所 |
|---|---|---|
| whisper.cpp | 日本語の文字起こし（CLI の `transcribe-audio --engine whisper-cpp`） | [b5907 の ZIP](https://github.com/ggml-org/whisper.cpp/releases/download/b5907/whisper-bin-x64.zip)（SHA-256 `ecca07b277d943e9b9f4712856a144b857271a6b333104e511e1988e80db582b`）を `%LOCALAPPDATA%\ClipPipeGen\tools\whisper.cpp\` へ展開。別の場所なら `CLIPPIPEGEN_WHISPER_CLI` で `whisper-cli.exe` を指す |
| 同・認識モデル | `--model` で指定 | [large-v3-turbo-q5_0](https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo-q5_0.bin)（574MB、`394221709cd5ad1f40c46e6031ca61bce88931e6e088c188294c6d5a55ffa7e2`） |
| 同・発声検出モデル | `--vad-model` で指定 | [silero v6.2.0](https://huggingface.co/ggml-org/whisper-vad/resolve/main/ggml-silero-v6.2.0.bin)（`2aa269b785eeb53a82983a20501ddf7c1d9c48e33ab63a41391ac6c9f7fb6987`） |
| rembg | 人物の背景切り抜き | `%LOCALAPPDATA%\ClipPipeGen\tools\rembg\venv` に `rembg[cpu,cli]==2.0.90`、`…\rembg\models\` に [isnet-anime.onnx](https://github.com/danielgatis/rembg/releases/download/v0.0.0/isnet-anime.onnx)（176MB、`f15622d853e8260172812b657053460e20806f04b9e05147d49af7bed31a6e99`） |
| NLMYTGen | サムネの slot patch | ホーム直下の `NLMYTGen` へ clone すれば自動で見つかる。別の場所なら `NLMYTGEN_ROOT` で指す |

### Git に入らない成果物を受け取る

`episodes/` の動画と素材は Git に入らない。判定待ちの試作は Drive のマイドライブ `video-generation/ClipPipeGen/<artifact id>/` に ZIP と `.receipt.json` の組で置いてある（どれがあるかは [現在地](CONTINUATION.md)）。両方を同じフォルダへ取得し、リポジトリのルートで次を実行すると、照合してから元の場所へ復元する。

```powershell
.\.venv\Scripts\python.exe -m src.cli.main verify-private-artifact-transfer --archive <ZIP> --receipt <ZIP>.receipt.json --restore-root .
```

## 1 episode 通し手順

docs/walkthrough/SLICE1_WALKTHROUGH.md — `init-episode` から `patch-thumbnail` までの 11 ステップ runbook（追跡外。`git show 3f0b56d^:docs/walkthrough/SLICE1_WALKTHROUGH.md` で読める）。
[docs/walkthrough/YMM4_THUMBNAIL_TEMPLATE_AUTHORING.md](docs/walkthrough/YMM4_THUMBNAIL_TEMPLATE_AUTHORING.md) — YMM4 上で `thumb.*` Remark 付き base template を authoring する手順。

ローカル素材から制作判断面までの最小確認:

```powershell
uvx python -m src.cli.main build-local-preview-pack `
  --episode-id local_preview_001 `
  --local-media path\to\input.mp4 `
  --material-id src_audio_local_001
```

詳細: [docs/PREVIEW_PACK.md](docs/PREVIEW_PACK.md)

## 入口

- 運用ルール正本: [docs/INVARIANTS.md](docs/INVARIANTS.md) / [docs/AUTOMATION_BOUNDARY.md](docs/AUTOMATION_BOUNDARY.md)
- asset_fetch 境界: [docs/ASSET_FETCH_BOUNDARY.md](docs/ASSET_FETCH_BOUNDARY.md)
- local preview pack: [docs/PREVIEW_PACK.md](docs/PREVIEW_PACK.md)
- 現在地・判断待ち・次の一手: [CONTINUATION.md](CONTINUATION.md)
- 編集形式の明示選択: [docs/EDITORIAL_FORM_VARIANTS.md](docs/EDITORIAL_FORM_VARIANTS.md)
- 別端末との成果物の受け渡し（`build-` / `verify-private-artifact-transfer`）: [docs/PRIVATE_ARTIFACT_TRANSFER.md](docs/PRIVATE_ARTIFACT_TRANSFER.md)
- 機能一覧（全件把握）: [docs/FEATURE_REGISTRY.md](docs/FEATURE_REGISTRY.md)
- GUI MVP: [docs/GUI_MVP_SCOPE.md](docs/GUI_MVP_SCOPE.md)
- AI エージェント入口: [AGENTS.md](AGENTS.md)

## 成果物の一覧（人が開いて確かめるもの）

追跡対象の動画・画像成果は無い（動画の実体は repo 外。`docs/NON_REPO_ARTIFACT_HANDOFF.md`）。開ける静的成果は次のとおり。

- オペレーター cockpit
- 字幕スタイル family palette proof
- 字幕 visual selector proof
- local output readback
