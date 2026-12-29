// SH-03d: pipeline stage actions as data.
//
// The renderer receives these specs over IPC and builds one form per action;
// the main process accepts only {action id, values} and turns them into argv
// with buildStageActionArgs(). Only the commands and flags declared here can
// run, so the renderer never sends a raw command line.
//
// Default templates are expanded in the renderer from the current episode:
//   {epDir} {epId} {epRoot} {sourceVideo} {sourceAudio} {sourceVideoId}
//   {sourceAudioId} {currentOutput} {stamp} {adoptVideoId} {adoptAudioId}
//   {reselectVersionId} {currentOutputId}
// source* and currentOutput come from the explicit adoption
// (episode_selection.json), never from ledger order or file times.
// previewFlag: the renderer first runs the action with this flag and shows the
// printed impact in the confirm dialog before the real run.
// Kept Electron-free so gui/smoke.cjs can load it with plain node.

const STAGE_ACTIONS = [
  {
    id: "init-episode",
    stage: "rights",
    label: "Episodeを作る",
    command: "init-episode",
    network: "なし",
    reason: "Episode のフォルダと、権利記録のひな形を作ります。",
    fixed: [["--episode-id", "{epId}"], ["--root", "{epRoot}"]],
    fields: [{ name: "force", flag: "--force", type: "checkbox", label: "いまの権利記録を上書きする" }],
  },
  {
    id: "validate-rights",
    stage: "rights",
    label: "権利記録を検査",
    command: "validate-rights",
    network: "なし",
    reason: "権利記録の不備を一覧にします。ファイルは変わりません。",
    fixed: [["--rights-manifest", "{epDir}/rights_manifest.json"]],
    fields: [],
  },
  {
    id: "search-streams",
    stage: "discovery",
    label: "元配信を探す",
    command: "search-streams",
    network: "YouTube 公開メタデータのみ",
    reason: "出演者と、話題または期間を指定します。検索上位10件と、配信者名が一致した最初のチャンネルの配信一覧10件まで。結果は episodes/_search に保存します。",
    fixed: [],
    fields: [
      { name: "performer", flag: "--performer", type: "text", label: "出演者（配信者名または題名の一部）", required: true },
      { name: "topic", flag: "--topic", type: "text", label: "話題（題名の一部）" },
      { name: "start", flag: "--start", type: "date", label: "開始日（日本時間）" },
      { name: "end", flag: "--end", type: "date", label: "終了日（当日を含む）" },
    ],
  },
  {
    id: "fetch-source-video",
    stage: "source_media",
    label: "映像を取得",
    command: "fetch-source-video",
    network: "URL を選んだときだけ YouTube から取得",
    reason: "元の映像を素材として登録し、取得元と長さを記録します。",
    fixed: [["--episode-id", "{epId}"], ["--root", "{epRoot}"]],
    fields: [
      { name: "mode", flag: "--mode", type: "select", options: ["local-media-video", "yt-dlp-video"], default: "local-media-video", required: true, label: "方法" },
      { name: "source_path", flag: "--source-path", type: "text", label: "この端末の動画ファイル" },
      { name: "source_url", flag: "--source-url", type: "text", label: "元配信のURL" },
      { name: "section", flag: "--section", type: "text", label: "取得する区間（例 1:23:00-1:26:30）" },
      { name: "material_id", flag: "--material-id", type: "text", default: "src_video_{epId}", required: true, label: "素材の名前" },
      { name: "registered_by", flag: "--registered-by", type: "text", placeholder: "user:yourname", required: true, label: "記録に残す名前", remember: true },
      { name: "force", flag: "--force", type: "checkbox", label: "同じ ID の素材を上書きする" },
    ],
  },
  {
    id: "adopt-episode-media",
    stage: "source_media",
    label: "素材を採用",
    command: "adopt-episode-media",
    network: "なし",
    reason: "映像と音声を一つずつ選び、新しい版にします。入力が変わると、いまの出力は履歴へ移りますが、いつでも開けます。",
    fixed: [["--episode-dir", "{epDir}"]],
    previewFlag: "--dry-run",
    fields: [
      { name: "video_material_id", flag: "--video-material-id", type: "text", default: "{adoptVideoId}", required: true, label: "使う映像", choices: "source_video" },
      { name: "audio_material_id", flag: "--audio-material-id", type: "text", default: "{adoptAudioId}", required: true, label: "使う音声", choices: "source_audio" },
      { name: "align_retake", flag: "--align-retake", type: "checkbox", label: "同じ配信を広く取り直した素材（音で位置を合わせ、編集と字幕を引き継ぐ）" },
      { name: "adopted_by", flag: "--adopted-by", type: "text", placeholder: "user:yourname", required: true, label: "記録に残す名前", remember: true },
      { name: "reason", flag: "--reason", type: "textarea", label: "選んだ理由（任意）" },
    ],
  },
  {
    id: "reselect-episode-version",
    stage: "selection",
    label: "この版に戻す",
    command: "reselect-episode-version",
    network: "なし",
    reason: "前の版から新しい版を作ります。前の版と出力は変わりません。編集が同じなら、その出力が「いまの出力」に戻ります。",
    fixed: [["--episode-dir", "{epDir}"]],
    previewFlag: "--dry-run",
    fields: [
      { name: "version_id", flag: "--version-id", type: "text", default: "{reselectVersionId}", required: true, label: "戻す版" },
      { name: "selected_by", flag: "--selected-by", type: "text", placeholder: "user:yourname", required: true, label: "記録に残す名前", remember: true },
      { name: "reason", flag: "--reason", type: "textarea", label: "理由（任意）" },
    ],
  },
  {
    id: "fetch-source-audio",
    stage: "source_media",
    label: "音声を取り出す",
    command: "fetch-source-audio",
    network: "URL を選んだときだけ YouTube から取得",
    reason: "映像から、文字起こしと位置合わせに使う音声（16 kHz モノラル）を作ります。",
    fixed: [["--episode-id", "{epId}"], ["--root", "{epRoot}"]],
    fields: [
      { name: "mode", flag: "--mode", type: "select", options: ["local-media-audio", "yt-dlp-audio", "fake"], default: "local-media-audio", required: true, label: "方法" },
      { name: "local_media", flag: "--local-media", type: "text", default: "{sourceVideo}", label: "音声を取り出す映像" },
      { name: "source_url", flag: "--source-url", type: "text", label: "元配信のURL" },
      { name: "material_id", flag: "--material-id", type: "text", default: "src_audio_{epId}", required: true, label: "素材の名前" },
      { name: "registered_by", flag: "--registered-by", type: "text", placeholder: "user:yourname", required: true, label: "記録に残す名前", remember: true },
      { name: "force", flag: "--force", type: "checkbox", label: "同じ ID の素材を上書きする" },
    ],
  },
  {
    id: "transcribe-audio",
    stage: "transcript",
    label: "文字起こし",
    command: "transcribe-audio",
    network: "なし",
    reason: "音声を文字起こしし、transcript.json に保存します。",
    fixed: [["--episode-id", "{epId}"]],
    fields: [
      { name: "source_audio", flag: "--source-audio", type: "text", default: "{sourceAudio}", required: true, label: "音声ファイル" },
      { name: "output", flag: "--output", type: "text", default: "{epDir}/transcript.json", required: true, label: "保存先" },
      { name: "engine", flag: "--engine", type: "select", options: ["whisper-cpp", "vosk", "fake"], default: "whisper-cpp", required: true, label: "文字起こしの方式" },
      { name: "model", flag: "--model", type: "text", label: "文字起こしのモデル" },
      { name: "vad_model", flag: "--vad-model", type: "text", label: "発話を見つけるモデル（任意）" },
      { name: "fixture_segments", flag: "--fixture-segments", type: "text", label: "試験用の字幕データ（fake のときだけ）" },
      { name: "language", flag: "--language", type: "text", default: "ja", label: "言語" },
      { name: "material_ledger", flag: "--material-ledger", type: "text", default: "{epDir}/material_ledger.json", label: "素材の台帳" },
      { name: "material_id", flag: "--material-id", type: "text", default: "{sourceAudioId}", label: "素材の名前" },
      { name: "force", flag: "--force", type: "checkbox", label: "いまの文字起こしを上書きする" },
    ],
  },
  {
    id: "init-edit-pack",
    stage: "cuts",
    label: "編集データを作る",
    command: "init-edit-pack",
    network: "なし",
    reason: "空の編集データ（edit_pack.json）を作ります。",
    fixed: [["--episode-id", "{epId}"], ["--root", "{epRoot}"]],
    fields: [{ name: "force", flag: "--force", type: "checkbox", label: "いまの編集データを上書きする" }],
  },
  {
    id: "generate-cuts",
    stage: "cuts",
    label: "カット候補を作る",
    command: "generate-cuts",
    network: "なし",
    reason: "文字起こしから、カットの候補を編集データに足します。",
    fixed: [],
    fields: [
      { name: "transcript", flag: "--transcript", type: "text", default: "{epDir}/transcript.json", required: true, label: "文字起こし" },
      { name: "edit_pack", flag: "--edit-pack", type: "text", default: "{epDir}/edit_pack.json", required: true, label: "編集データ" },
      { name: "target_duration", flag: "--target-duration-seconds", type: "number", label: "目標の長さ（秒）" },
      { name: "max_candidates", flag: "--max-candidates", type: "number", label: "候補の数" },
      { name: "replace_auto", flag: "--replace-auto", type: "checkbox", label: "前に自動で作ったカットと入れ替える" },
      { name: "select_generated", flag: "--select-generated", type: "checkbox", label: "作ったカットを選んだ状態にする" },
    ],
  },
  {
    id: "check-cut-context",
    stage: "context_check",
    label: "前後の文脈を検査",
    command: "check-cut-context",
    network: "なし",
    reason: "各カットの前後の発言を調べ、話が途中で切れていないかを記録します。",
    fixed: [],
    fields: [
      { name: "transcript", flag: "--transcript", type: "text", default: "{epDir}/transcript.json", required: true, label: "文字起こし" },
      { name: "edit_pack", flag: "--edit-pack", type: "text", default: "{epDir}/edit_pack.json", required: true, label: "編集データ" },
      { name: "selected_cuts_only", flag: "--selected-cuts-only", type: "checkbox", label: "選んだカットだけ" },
    ],
  },
  {
    id: "generate-subtitles",
    stage: "subtitles",
    label: "字幕の下書きを作る",
    command: "generate-subtitles",
    network: "なし",
    reason: "文字起こしから、字幕の下書きを編集データに書きます。",
    fixed: [],
    fields: [
      { name: "transcript", flag: "--transcript", type: "text", default: "{epDir}/transcript.json", required: true, label: "文字起こし" },
      { name: "edit_pack", flag: "--edit-pack", type: "text", default: "{epDir}/edit_pack.json", required: true, label: "編集データ" },
      { name: "selected_cuts_only", flag: "--selected-cuts-only", type: "checkbox", label: "選んだカットだけ", default: true },
      { name: "wrap_eaw", flag: "--wrap-eaw", type: "number", default: "40", label: "一行の幅（半角の文字数）" },
      { name: "replace_auto", flag: "--replace-auto", type: "checkbox", label: "前に自動で作った字幕と入れ替える" },
    ],
  },
  {
    id: "render-selected-output",
    stage: "render",
    label: "この編集で出力",
    command: "render-selected-output",
    network: "なし",
    reason: "採用した素材と、いまの編集から動画を作ります。中止や失敗をしても、前に成功した出力は残ります。",
    fixed: [["--episode-dir", "{epDir}"]],
    fields: [
      { name: "output_id", flag: "--output-id", type: "text", default: "diag_{stamp}", required: true, label: "出力の名前" },
      { name: "mode", flag: "--mode", type: "select", options: ["auto", "uses", "production", "tiny"], default: "auto", label: "出力の種類" },
      { name: "duration_sec", flag: "--duration-sec", type: "number", default: "10", label: "長さ（冒頭だけのとき・秒）" },
      { name: "burn_in", flag: "--burn-in-subtitles", type: "select", options: ["diagnostic", "off"], default: "diagnostic", label: "字幕の焼き込み" },
    ],
  },
  {
    id: "replay-selected-output",
    stage: "render",
    label: "作り直して照合",
    command: "replay-selected-output",
    network: "なし",
    reason: "保存してある手順で同じ出力をもう一度作り、元と同じかを比べます。版・出力・判定は変わりません。",
    fixed: [["--episode-dir", "{epDir}"]],
    fields: [{ name: "output_id", flag: "--output-id", type: "text", default: "{currentOutputId}", required: true, label: "出力の名前" }],
  },
  {
    id: "build-real-video",
    stage: "render",
    label: "長尺動画を作る",
    command: "build-real-video",
    network: "なし",
    reason: "時間順の長い動画を作り、検査して、確認用のまとめを書きます。時間がかかります。",
    fixed: [],
    fields: [
      { name: "source", flag: "--source", type: "text", default: "{sourceVideo}", required: true, label: "元の映像" },
      { name: "rights_manifest", flag: "--rights-manifest", type: "text", default: "{epDir}/rights_manifest.json", label: "権利記録" },
      { name: "edit_pack", flag: "--edit-pack", type: "text", default: "{epDir}/edit_pack.json", label: "編集データ" },
      { name: "caption_mode", flag: "--caption-mode", type: "select", options: ["auto", "native", "sidecar", "none"], default: "auto", label: "字幕の付け方" },
      { name: "output_dir", flag: "--output-dir", type: "text", default: "{epDir}/renders/real_{stamp}", required: true, label: "保存先のフォルダ" },
      { name: "target_duration", flag: "--target-duration", type: "number", label: "目標の長さ（秒）" },
      { name: "resume", flag: "--resume", type: "checkbox", label: "途中で止まった続きから" },
    ],
  },
  {
    id: "export-nle",
    stage: "nle_export",
    label: "NLE用に書き出す",
    command: "export-nle",
    network: "なし",
    reason: "外部の編集ソフトで読む nle_cut_list.csv を書き出します。",
    fixed: [],
    fields: [
      { name: "edit_pack", flag: "--edit-pack", type: "text", default: "{epDir}/edit_pack.json", required: true, label: "編集データ" },
      { name: "output_dir", flag: "--output-dir", type: "text", default: "{epDir}/exports/{epId}", required: true, label: "保存先のフォルダ" },
      { name: "transcript", flag: "--transcript", type: "text", default: "{epDir}/transcript.json", label: "文字起こし" },
    ],
  },
  {
    id: "make-preview-entry",
    stage: "thumbnail",
    label: "試写ページを作る",
    command: "make-preview-entry",
    network: "なし",
    reason: "いまの出力の1コマを縮小画像にし、題名つきの試写ページを作ります。動画は変わりません。題名ごとに別のページになります。",
    fixed: [["--episode-dir", "{epDir}"]],
    fields: [
      { name: "title", flag: "--title", type: "text", required: true, label: "題名" },
      { name: "frame_time", flag: "--frame-time", type: "number", label: "縮小画像にする位置（出力の秒。空なら1/3の位置）" },
      { name: "made_by", flag: "--made-by", type: "text", default: "user:local", required: true, label: "記録に残す名前" },
    ],
  },
  {
    id: "import-viewing-notes",
    stage: "thumbnail",
    label: "所見を取り込む",
    command: "import-viewing-notes",
    network: "なし",
    reason: "試写ページで保存した所見を読み込み、元の配信の時刻と結びつけて記録します。",
    fixed: [["--episode-dir", "{epDir}"]],
    fields: [
      { name: "notes", flag: "--notes", type: "text", required: true, label: "所見のファイル" },
      { name: "viewer", flag: "--viewer", type: "text", default: "user:local", required: true, label: "見た人" },
      { name: "setting", flag: "--setting", type: "text", label: "見た条件（例 スマホ・音あり・等速）" },
    ],
  },
  {
    id: "finalize-thumbnail",
    stage: "thumbnail",
    label: "サムネ画像を検査",
    command: "finalize-thumbnail",
    network: "なし",
    reason: "YMM4 で書き出した画像が YouTube のサムネの条件に合うかを検査します。",
    fixed: [],
    fields: [
      { name: "image", flag: "--image", type: "text", label: "YMM4 で書き出した画像", required: true },
      { name: "output", flag: "--output", type: "text", default: "{epDir}/thumbnail_final.jpg", required: true, label: "保存先" },
      { name: "output_result", flag: "--output-result", type: "text", default: "{epDir}/thumbnail_export.json", required: true, label: "検査結果の保存先" },
      { name: "patch_result", flag: "--patch-result", type: "text", default: "{epDir}/thumbnail_patch_result.json", label: "差し込み結果" },
    ],
  },
  {
    id: "build-publish-draft",
    stage: "publish_draft",
    label: "投稿の下書きを作る",
    command: "build-publish-draft",
    network: "なし（YouTube に接続しません）",
    reason: "最新の試写ページの題名と画像、いまの仕上げ出力から、投稿の下書きを作ります。手で指定するときは試写ページの欄を空にし、動画と題名を入れます。二つの申告はご自身で選んでください。",
    fixed: [["--episode-dir", "{epDir}"]],
    fields: [
      { name: "entry_id", flag: "--entry-id", type: "text", default: "latest", label: "使う試写ページ（latest で最新）" },
      { name: "media", flag: "--media", type: "text", label: "動画を手で指定" },
      { name: "thumbnail", flag: "--thumbnail", type: "text", label: "サムネを手で指定（.jpg / .png）" },
      { name: "title", flag: "--title", type: "text", label: "題名を手で指定" },
      { name: "description", flag: "--description", type: "textarea", label: "説明文" },
      { name: "privacy", flag: "--privacy", type: "select", options: ["private", "unlisted"], default: "private", required: true, label: "公開範囲" },
      { name: "made_for_kids", flag: "--made-for-kids", type: "select", options: ["", "no", "yes"], required: true, label: "子ども向けの動画か（ご自身の申告）" },
      { name: "synthetic_media", flag: "--synthetic-media", type: "select", options: ["", "no", "yes"], required: true, label: "本物に見える合成・改変を含むか（ご自身の申告）" },
      { name: "force", flag: "--force", type: "checkbox", label: "いまの下書きを上書きする" },
    ],
  },
  {
    id: "upload-youtube-dry-run",
    stage: "upload_receipt",
    label: "投稿前の検査（送信なし）",
    command: "upload-youtube",
    network: "なし（検査だけで、送信のボタンはありません）",
    reason: "下書きと権利の承諾を検査し、投稿できる状態かと足りないものを表示します。YouTube には接続しません。",
    fixed: [["--publish-draft", "{epDir}/publish_draft.json"]],
    fixedFlags: ["--dry-run"],
    fields: [
      { name: "rights_acceptance", flag: "--rights-acceptance", type: "text", default: "{latestRightsDecision}", required: true, label: "権利の承諾の記録" },
    ],
  },
  {
    id: "propose-edit-plan",
    stage: "cuts",
    label: "編集案を作る",
    command: "propose-edit-plan",
    network: "なし",
    reason: "字幕から一つの出来事を選び、発端・反応・返し・余韻の区間と理由を保存します。いまの版は変わりません。",
    fixed: [["--episode-dir", "{epDir}"]],
    fields: [
      { name: "candidate", flag: "--candidate", type: "select", options: ["1", "2", "3", "4", "5"], default: "1", required: true, label: "候補の順位" },
    ],
  },
  {
    id: "apply-edit-plan",
    stage: "cuts",
    label: "編集案を採用",
    command: "edit-episode-uses",
    network: "なし",
    reason: "画面に出ている案を新しい版として採用します。いまの版と出力は履歴に残り、いつでも戻せます。",
    fixed: [["--episode-dir", "{epDir}"], ["--apply-plan", "{planPath}"]],
    previewFlag: "--dry-run",
    fields: [
      { name: "edited_by", flag: "--edited-by", type: "text", placeholder: "user:yourname", required: true, label: "記録に残す名前", remember: true },
      { name: "reason", flag: "--reason", type: "textarea", label: "この案を選んだ理由（任意）" },
    ],
  },
  {
    id: "edit-episode-uses",
    stage: "cuts",
    label: "使う区間を直す",
    command: "edit-episode-uses",
    network: "なし",
    reason: "使う区間を一か所だけ直し、新しい版にします。範囲の変更、途中を切る、切った所を戻す、の三つです。いまの出力は履歴に残ります。時刻は素材の先頭からの秒数です。",
    fixed: [["--episode-dir", "{epDir}"]],
    previewFlag: "--dry-run",
    fields: [
      { name: "op", flag: "--op", type: "select", options: ["set-range", "cut-gap", "restore-gap"], default: "set-range", required: true, label: "直し方" },
      { name: "use_id", flag: "--use-id", type: "text", default: "use_001", label: "区間の ID（戻すときは不要）" },
      { name: "start", flag: "--start", type: "number", label: "開始（秒）" },
      { name: "end", flag: "--end", type: "number", label: "終了（秒）" },
      { name: "gap_id", flag: "--gap-id", type: "text", label: "戻す切れ目の ID" },
      { name: "edited_by", flag: "--edited-by", type: "text", placeholder: "user:yourname", required: true, label: "記録に残す名前", remember: true },
      { name: "reason", flag: "--reason", type: "textarea", label: "直した理由（任意）" },
    ],
  },
  {
    id: "use-timeline-status",
    stage: "subtitles",
    label: "切れ目の字幕を検査",
    command: "use-timeline-status",
    network: "なし",
    reason: "区間・外した範囲・切れ目にかかる字幕を一覧にします。何も変わりません。",
    fixed: [["--episode-dir", "{epDir}"]],
    fields: [],
  },
  {
    id: "make-episode",
    stage: "source_media",
    label: "一本まとめて作る",
    command: "make-episode",
    network: "URL の区間を YouTube から取得。その後はこの端末だけ",
    reason: "取得、文字起こし、字幕の下書き、出力、仮の判定まで続けて進めます。途中で止まっても、もう一度実行すると済んだ所は飛ばします。権利や投稿の承認はしません。",
    fixed: [["--episode-id", "{epId}"], ["--root", "{epRoot}"]],
    fields: [
      { name: "source_url", flag: "--source-url", type: "text", label: "元配信のURL" },
      { name: "section", flag: "--section", type: "text", label: "使う区間（例 1:23:00-1:26:30）" },
      { name: "source_path", flag: "--source-path", type: "text", label: "またはこの端末の動画ファイル" },
      { name: "registered_by", flag: "--registered-by", type: "text", placeholder: "user:yourname", required: true, label: "記録に残す名前", remember: true },
      { name: "engine", flag: "--engine", type: "select", options: ["whisper-cpp", "vosk", "fake"], default: "whisper-cpp", required: true, label: "文字起こしの方式" },
      { name: "model", flag: "--model", type: "text", label: "文字起こしのモデル（空なら標準のもの）" },
      { name: "vad_model", flag: "--vad-model", type: "text", label: "発話を見つけるモデル（空なら標準のもの）" },
      { name: "output_id", flag: "--output-id", type: "text", default: "full_{stamp}", required: true, label: "出力の名前" },
    ],
  },
  {
    id: "make-from-clip",
    stage: "source_media",
    label: "切り抜きURLから作る",
    command: "trace-clip-source",
    network: "YouTube から音声を取得して照合し、選んだ区間を取得",
    reason: "切り抜きの説明欄か音声から元配信と区間を探し、そのまま一本作ります。どの方法で見つけたかは記録に残ります。",
    fixedFlags: ["--make"],
    fixed: [["--episode-id", "{epId}"], ["--root", "{epRoot}"], ["--cache-dir", "{epRoot}/_trace"]],
    fields: [
      { name: "clip_url", flag: "--clip-url", type: "text", label: "切り抜き動画のURL", required: true },
      { name: "source_url", flag: "--source-url", type: "text", label: "元配信のURL（分かっているときだけ）" },
      { name: "registered_by", flag: "--registered-by", type: "text", placeholder: "user:yourname", required: true, label: "記録に残す名前", remember: true },
      { name: "output_id", flag: "--output-id", type: "text", default: "full_{stamp}", required: true, label: "出力の名前" },
    ],
  },
  {
    id: "pull-episode",
    stage: "source_media",
    label: "共有から受け取る",
    command: "pull-episode",
    network: "共有フォルダからの複製だけ",
    reason: "共有フォルダからこの Episode を受け取ります。この端末で変えたファイルがあれば、上書きせずに止まります。",
    fixed: [["--episode-id", "{epId}"], ["--episodes-dir", "{epRoot}"]],
    fields: [{ name: "shared_root", flag: "--shared-root", type: "text", label: "共有フォルダ（空なら設定済みの場所）" }],
  },
  {
    id: "push-episode",
    stage: "source_media",
    label: "共有へ送る",
    command: "push-episode",
    network: "共有フォルダへの複製だけ",
    reason: "ほかの端末で続けられるように、この Episode を共有フォルダへ送ります。別の端末がより新しい物を送っていれば止まります。",
    fixed: [["--episode-dir", "{epDir}"]],
    fields: [{ name: "shared_root", flag: "--shared-root", type: "text", label: "共有フォルダ（空なら設定済みの場所）" }],
  },
  {
    id: "build-episode-pack",
    stage: "pack",
    label: "episode_packを作る",
    command: "build-episode-pack",
    network: "なし",
    reason: "成果物と判定の記録を episode_pack.json にまとめます。承認はしません。",
    fixed: [["--episode-dir", "{epDir}"]],
    fields: [],
  },
];

const ACTIONS_BY_ID = new Map(STAGE_ACTIONS.map((spec) => [spec.id, spec]));

function isBlank(value) {
  return value === undefined || value === null || String(value).trim() === "";
}

// values: { field name: string | boolean }, fixedValues: { flag: value } already
// expanded by the renderer for the spec's fixed flags.
function buildStageActionArgs(actionId, values = {}, fixedValues = {}, options = {}) {
  const spec = ACTIONS_BY_ID.get(actionId);
  if (!spec) throw new Error(`unknown stage action: ${actionId}`);
  if (options.preview && !spec.previewFlag) throw new Error(`${actionId} has no preview`);
  const args = [spec.command];
  for (const [flag] of spec.fixed) {
    const value = fixedValues[flag];
    if (isBlank(value)) throw new Error(`missing required value for ${flag}`);
    args.push(flag, String(value));
  }
  for (const flag of spec.fixedFlags || []) args.push(flag);
  if (options.preview) args.push(spec.previewFlag);
  for (const field of spec.fields) {
    const value = values[field.name];
    if (field.type === "checkbox") {
      if (value === true) args.push(field.flag);
      continue;
    }
    if (isBlank(value)) {
      if (field.required) throw new Error(`missing required field: ${field.name}`);
      continue;
    }
    if (field.type === "select" && !field.options.includes(String(value))) {
      throw new Error(`${field.name} must be one of ${field.options.join(", ")}`);
    }
    if (field.type === "number" && !Number.isFinite(Number(value))) {
      throw new Error(`${field.name} must be a number`);
    }
    args.push(field.flag, String(value).trim());
  }
  return args;
}

// SH-11 GUI form → record-decision argv. The reviewer is always typed by a
// person in the form; nothing here fills it in.
function buildRecordDecisionArgs(payload = {}) {
  const { kind, verdict, reviewer, reviewed_at: reviewedAt, notes, scope, subjects, output } = payload;
  if (isBlank(kind)) throw new Error("missing required field: kind");
  if (isBlank(verdict)) throw new Error("missing required field: verdict");
  if (isBlank(reviewer)) throw new Error("missing required field: reviewer");
  if (isBlank(reviewedAt)) throw new Error("missing required field: reviewed_at");
  if (isBlank(output)) throw new Error("missing required field: output");
  const list = Array.isArray(subjects) ? subjects.filter((s) => s && !isBlank(s.role) && !isBlank(s.path)) : [];
  if (list.length === 0) throw new Error("at least one subject (role and path) is required");
  const decision = { verdict: String(verdict), reviewer: String(reviewer).trim(), reviewed_at: String(reviewedAt), notes: String(notes || "") };
  if (!isBlank(scope)) decision.scope = String(scope);
  const args = ["record-decision", "--kind", String(kind), "--decision-inline", JSON.stringify(decision)];
  for (const subject of list) {
    args.push("--subject", `${String(subject.role).trim()}=${String(subject.path).trim()}`);
  }
  args.push("--output", String(output), "--format", "json");
  return args;
}

module.exports = { STAGE_ACTIONS, buildStageActionArgs, buildRecordDecisionArgs };
