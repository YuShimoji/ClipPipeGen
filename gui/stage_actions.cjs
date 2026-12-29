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
    network: "local only",
    reason: "Creates the episode directory with a rights_manifest.json skeleton (fill source details in the Rights tab).",
    fixed: [["--episode-id", "{epId}"], ["--root", "{epRoot}"]],
    fields: [{ name: "force", flag: "--force", type: "checkbox", label: "overwrite rights_manifest.json" }],
  },
  {
    id: "validate-rights",
    stage: "rights",
    label: "権利記録を検査",
    command: "validate-rights",
    network: "local only",
    reason: "Lists the rights_manifest schema issues behind a blocked Rights row (readback; it changes nothing).",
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
    network: "yt-dlp-video mode downloads from the URL; local-media-video copies a local file",
    reason: "Registers the source video as a material with sidecar, fetch_receipt, and FFprobe readback.",
    fixed: [["--episode-id", "{epId}"], ["--root", "{epRoot}"]],
    fields: [
      { name: "mode", flag: "--mode", type: "select", options: ["local-media-video", "yt-dlp-video"], default: "local-media-video", required: true },
      { name: "source_path", flag: "--source-path", type: "text", label: "local video path (local-media-video)" },
      { name: "source_url", flag: "--source-url", type: "text", label: "元配信のURL（yt-dlp-video）" },
      { name: "section", flag: "--section", type: "text", label: "START-END (yt-dlp). For a retake, use a new ID and extract audio from the new file under a new ID." },
      { name: "material_id", flag: "--material-id", type: "text", default: "src_video_{epId}", required: true },
      { name: "registered_by", flag: "--registered-by", type: "text", placeholder: "user:yourname", required: true, label: "記録に残す名前", remember: true },
      { name: "force", flag: "--force", type: "checkbox", label: "overwrite an existing material" },
    ],
  },
  {
    id: "adopt-episode-media",
    stage: "source_media",
    label: "素材を採用",
    command: "adopt-episode-media",
    network: "local only",
    reason: "Adopts one source video and one source audio as a new selection version. The current output leaves 'current' when its input changes and stays openable in history. Registering material alone never changes the adoption.",
    fixed: [["--episode-dir", "{epDir}"]],
    previewFlag: "--dry-run",
    fields: [
      { name: "video_material_id", flag: "--video-material-id", type: "text", default: "{adoptVideoId}", required: true, label: "使う映像", choices: "source_video" },
      { name: "audio_material_id", flag: "--audio-material-id", type: "text", default: "{adoptAudioId}", required: true, label: "使う音声", choices: "source_audio" },
      { name: "align_retake", flag: "--align-retake", type: "checkbox", label: "同じ配信を広く取り直した素材（音で位置を合わせ、編集と字幕を引き継ぐ）" },
      { name: "adopted_by", flag: "--adopted-by", type: "text", placeholder: "user:yourname", required: true, label: "記録に残す名前", remember: true },
      { name: "reason", flag: "--reason", type: "textarea", label: "why this media" },
    ],
  },
  {
    id: "reselect-episode-version",
    stage: "selection",
    label: "この版に戻す",
    command: "reselect-episode-version",
    network: "local only",
    reason: "Branches a new current version from an earlier adoption. The earlier version and its outputs are not edited; its output becomes current again when the edit is unchanged.",
    fixed: [["--episode-dir", "{epDir}"]],
    previewFlag: "--dry-run",
    fields: [
      { name: "version_id", flag: "--version-id", type: "text", default: "{reselectVersionId}", required: true },
      { name: "selected_by", flag: "--selected-by", type: "text", placeholder: "user:yourname", required: true, label: "記録に残す名前", remember: true },
      { name: "reason", flag: "--reason", type: "textarea" },
    ],
  },
  {
    id: "fetch-source-audio",
    stage: "source_media",
    label: "音声を取り出す",
    command: "fetch-source-audio",
    network: "yt-dlp-audio mode downloads from the URL; local-media-audio reads a local file",
    reason: "Creates source.wav (PCM 16 kHz mono) with sidecar, fetch_receipt, and ledger entry.",
    fixed: [["--episode-id", "{epId}"], ["--root", "{epRoot}"]],
    fields: [
      { name: "mode", flag: "--mode", type: "select", options: ["local-media-audio", "yt-dlp-audio", "fake"], default: "local-media-audio", required: true },
      { name: "local_media", flag: "--local-media", type: "text", default: "{sourceVideo}", label: "local media path (local-media-audio)" },
      { name: "source_url", flag: "--source-url", type: "text", label: "URL (yt-dlp-audio)" },
      { name: "material_id", flag: "--material-id", type: "text", default: "src_audio_{epId}", required: true },
      { name: "registered_by", flag: "--registered-by", type: "text", placeholder: "user:yourname", required: true, label: "記録に残す名前", remember: true },
      { name: "force", flag: "--force", type: "checkbox", label: "overwrite an existing material" },
    ],
  },
  {
    id: "transcribe-audio",
    stage: "transcript",
    label: "文字起こし",
    command: "transcribe-audio",
    network: "local only",
    reason: "Writes transcript.json from the local source audio (Vosk needs a local model path).",
    fixed: [["--episode-id", "{epId}"]],
    fields: [
      { name: "source_audio", flag: "--source-audio", type: "text", default: "{sourceAudio}", required: true },
      { name: "output", flag: "--output", type: "text", default: "{epDir}/transcript.json", required: true },
      { name: "engine", flag: "--engine", type: "select", options: ["whisper-cpp", "vosk", "fake"], default: "whisper-cpp", required: true },
      { name: "model", flag: "--model", type: "text", label: "model (whisper.cpp: ggml .bin file / Vosk: model directory)" },
      { name: "vad_model", flag: "--vad-model", type: "text", label: "whisper.cpp voice-activity model (.bin, optional)" },
      { name: "fixture_segments", flag: "--fixture-segments", type: "text", label: "fixture segments JSON (fake engine only)" },
      { name: "language", flag: "--language", type: "text", default: "ja" },
      { name: "material_ledger", flag: "--material-ledger", type: "text", default: "{epDir}/material_ledger.json" },
      { name: "material_id", flag: "--material-id", type: "text", default: "{sourceAudioId}" },
      { name: "force", flag: "--force", type: "checkbox", label: "overwrite transcript.json" },
    ],
  },
  {
    id: "init-edit-pack",
    stage: "cuts",
    label: "編集データを作る",
    command: "init-edit-pack",
    network: "local only",
    reason: "Writes an empty edit_pack.json skeleton for this episode.",
    fixed: [["--episode-id", "{epId}"], ["--root", "{epRoot}"]],
    fields: [{ name: "force", flag: "--force", type: "checkbox", label: "overwrite edit_pack.json" }],
  },
  {
    id: "generate-cuts",
    stage: "cuts",
    label: "カット候補を作る",
    command: "generate-cuts",
    network: "local only",
    reason: "Adds transcript-based cut candidates to edit_pack.json.",
    fixed: [],
    fields: [
      { name: "transcript", flag: "--transcript", type: "text", default: "{epDir}/transcript.json", required: true },
      { name: "edit_pack", flag: "--edit-pack", type: "text", default: "{epDir}/edit_pack.json", required: true },
      { name: "target_duration", flag: "--target-duration-seconds", type: "number", label: "target duration (s)" },
      { name: "max_candidates", flag: "--max-candidates", type: "number" },
      { name: "replace_auto", flag: "--replace-auto", type: "checkbox", label: "replace earlier auto cuts" },
      { name: "select_generated", flag: "--select-generated", type: "checkbox", label: "select generated cuts" },
    ],
  },
  {
    id: "check-cut-context",
    stage: "context_check",
    label: "前後の文脈を検査",
    command: "check-cut-context",
    network: "local only",
    reason: "Records context_check results for each cut against adjacent transcript segments.",
    fixed: [],
    fields: [
      { name: "transcript", flag: "--transcript", type: "text", default: "{epDir}/transcript.json", required: true },
      { name: "edit_pack", flag: "--edit-pack", type: "text", default: "{epDir}/edit_pack.json", required: true },
      { name: "selected_cuts_only", flag: "--selected-cuts-only", type: "checkbox", label: "selected cuts only" },
    ],
  },
  {
    id: "generate-subtitles",
    stage: "subtitles",
    label: "字幕の下書きを作る",
    command: "generate-subtitles",
    network: "local only",
    reason: "Writes subtitle drafts into edit_pack.subtitles from transcript segments.",
    fixed: [],
    fields: [
      { name: "transcript", flag: "--transcript", type: "text", default: "{epDir}/transcript.json", required: true },
      { name: "edit_pack", flag: "--edit-pack", type: "text", default: "{epDir}/edit_pack.json", required: true },
      { name: "selected_cuts_only", flag: "--selected-cuts-only", type: "checkbox", label: "selected cuts only", default: true },
      { name: "wrap_eaw", flag: "--wrap-eaw", type: "number", default: "40", label: "wrap width (EAW units)" },
      { name: "replace_auto", flag: "--replace-auto", type: "checkbox", label: "replace earlier auto subtitles" },
    ],
  },
  {
    id: "render-selected-output",
    stage: "render",
    label: "この編集で出力",
    command: "render-selected-output",
    network: "local only (FFmpeg)",
    reason: "Renders a diagnostic MP4 from the adopted video/audio and the current edit_pack, then binds it to that pinned input. A cancelled or failed run is quarantined under renders/_interrupted and the last successful output stays. Not production acceptance.",
    fixed: [["--episode-dir", "{epDir}"]],
    fields: [
      { name: "output_id", flag: "--output-id", type: "text", default: "diag_{stamp}", required: true },
      { name: "mode", flag: "--mode", type: "select", options: ["auto", "uses", "production", "tiny"], default: "auto", label: "出力の種類（auto: 確認用 / production: 仕上げの字幕と画質 / tiny: 冒頭だけ）" },
      { name: "duration_sec", flag: "--duration-sec", type: "number", default: "10", label: "duration (tiny mode only)" },
      { name: "burn_in", flag: "--burn-in-subtitles", type: "select", options: ["diagnostic", "off"], default: "diagnostic" },
    ],
  },
  {
    id: "replay-selected-output",
    stage: "render",
    label: "作り直して照合",
    command: "replay-selected-output",
    network: "local only (FFmpeg)",
    reason: "Renders a bound output again from the recipe saved beside it into replays/ and compares (identical bytes / same picture / differs / cannot replay). Changes no selection, output or decision.",
    fixed: [["--episode-dir", "{epDir}"]],
    fields: [{ name: "output_id", flag: "--output-id", type: "text", default: "{currentOutputId}", required: true }],
  },
  {
    id: "build-real-video",
    stage: "render",
    label: "長尺動画を作る",
    command: "build-real-video",
    network: "local only (FFmpeg); long-running",
    reason: "Builds the chronological long-form render, validates it, and writes a review package.",
    fixed: [],
    fields: [
      { name: "source", flag: "--source", type: "text", default: "{sourceVideo}", required: true },
      { name: "rights_manifest", flag: "--rights-manifest", type: "text", default: "{epDir}/rights_manifest.json" },
      { name: "edit_pack", flag: "--edit-pack", type: "text", default: "{epDir}/edit_pack.json" },
      { name: "caption_mode", flag: "--caption-mode", type: "select", options: ["auto", "native", "sidecar", "none"], default: "auto" },
      { name: "output_dir", flag: "--output-dir", type: "text", default: "{epDir}/renders/real_{stamp}", required: true },
      { name: "target_duration", flag: "--target-duration", type: "number" },
      { name: "resume", flag: "--resume", type: "checkbox", label: "resume an interrupted build" },
    ],
  },
  {
    id: "export-nle",
    stage: "nle_export",
    label: "NLE用に書き出す",
    command: "export-nle",
    network: "local only",
    reason: "Writes nle_cut_list.csv from edit_pack.json for the external NLE.",
    fixed: [],
    fields: [
      { name: "edit_pack", flag: "--edit-pack", type: "text", default: "{epDir}/edit_pack.json", required: true },
      { name: "output_dir", flag: "--output-dir", type: "text", default: "{epDir}/exports/{epId}", required: true },
      { name: "transcript", flag: "--transcript", type: "text", default: "{epDir}/transcript.json" },
    ],
  },
  {
    id: "make-preview-entry",
    stage: "thumbnail",
    label: "試写ページを作る",
    command: "make-preview-entry",
    network: "local only (FFmpeg)",
    reason: "Cuts a thumbnail from a real frame of the current output and writes a viewing page with the title. The render itself is not changed; each title is a new entry.",
    fixed: [["--episode-dir", "{epDir}"]],
    fields: [
      { name: "title", flag: "--title", type: "text", required: true, label: "題名" },
      { name: "frame_time", flag: "--frame-time", type: "number", label: "縮小画像にする位置（出力の秒。空なら1/3の位置）" },
      { name: "made_by", flag: "--made-by", type: "text", default: "user:local", required: true },
    ],
  },
  {
    id: "import-viewing-notes",
    stage: "thumbnail",
    label: "所見を取り込む",
    command: "import-viewing-notes",
    network: "none",
    reason: "Reads the JSON saved from an entry's viewing page and records each marked moment with its use id and source time.",
    fixed: [["--episode-dir", "{epDir}"]],
    fields: [
      { name: "notes", flag: "--notes", type: "text", required: true },
      { name: "viewer", flag: "--viewer", type: "text", default: "user:local", required: true },
      { name: "setting", flag: "--setting", type: "text", label: "how it was watched (phone, sound on, 1x ...)" },
    ],
  },
  {
    id: "finalize-thumbnail",
    stage: "thumbnail",
    label: "サムネ画像を検査",
    command: "finalize-thumbnail",
    network: "local only (FFmpeg re-encode when needed)",
    reason: "Checks the YMM4-exported still against YouTube thumbnail requirements and writes thumbnail_export.json.",
    fixed: [],
    fields: [
      { name: "image", flag: "--image", type: "text", label: "image exported from YMM4", required: true },
      { name: "output", flag: "--output", type: "text", default: "{epDir}/thumbnail_final.jpg", required: true },
      { name: "output_result", flag: "--output-result", type: "text", default: "{epDir}/thumbnail_export.json", required: true },
      { name: "patch_result", flag: "--patch-result", type: "text", default: "{epDir}/thumbnail_patch_result.json" },
    ],
  },
  {
    id: "build-publish-draft",
    stage: "publish_draft",
    label: "投稿の下書きを作る",
    command: "build-publish-draft",
    network: "local only (does not contact YouTube)",
    reason: "Use the latest preview title and frame with the current production video (private). For manual input, clear the entry and supply video and title. Both declarations are required.",
    fixed: [["--episode-dir", "{epDir}"]],
    fields: [
      { name: "entry_id", flag: "--entry-id", type: "text", default: "latest", label: "preview entry (latest or entry ID)" },
      { name: "media", flag: "--media", type: "text", label: "manual video" },
      { name: "thumbnail", flag: "--thumbnail", type: "text", label: "manual thumbnail (.jpg / .png, optional)" },
      { name: "title", flag: "--title", type: "text", label: "manual title" },
      { name: "description", flag: "--description", type: "textarea" },
      { name: "privacy", flag: "--privacy", type: "select", options: ["private", "unlisted"], default: "private", required: true },
      { name: "made_for_kids", flag: "--made-for-kids", type: "select", options: ["", "no", "yes"], required: true, label: "made for kids (your declaration)" },
      { name: "synthetic_media", flag: "--synthetic-media", type: "select", options: ["", "no", "yes"], required: true, label: "synthetic media (your declaration)" },
      { name: "force", flag: "--force", type: "checkbox", label: "overwrite publish_draft.json" },
    ],
  },
  {
    id: "upload-youtube-dry-run",
    stage: "upload_receipt",
    label: "投稿前の検査（送信なし）",
    command: "upload-youtube",
    network: "none (--dry-run only checks; the GUI has no real upload button)",
    reason: "Checks the publish draft and the rights_acceptance decision without contacting YouTube and prints ready / blockers. Exit 1 means not ready.",
    fixed: [["--publish-draft", "{epDir}/publish_draft.json"]],
    fixedFlags: ["--dry-run"],
    fields: [
      { name: "rights_acceptance", flag: "--rights-acceptance", type: "text", default: "{latestRightsDecision}", required: true, label: "rights_acceptance receipt" },
    ],
  },
  {
    id: "propose-edit-plan",
    stage: "cuts",
    label: "編集案を作る",
    command: "propose-edit-plan",
    network: "local only",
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
    network: "local only",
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
    network: "local only",
    reason: "One interval edit as a new selection version: set a use's source range (trim / extend head or tail), cut an interior gap (the later part gets a new use id), or restore a gap. The current output leaves 'current' and stays in history. Times are seconds on the source.",
    fixed: [["--episode-dir", "{epDir}"]],
    previewFlag: "--dry-run",
    fields: [
      { name: "op", flag: "--op", type: "select", options: ["set-range", "cut-gap", "restore-gap"], default: "set-range", required: true },
      { name: "use_id", flag: "--use-id", type: "text", default: "use_001", label: "use id (set-range / cut-gap)" },
      { name: "start", flag: "--start", type: "number", label: "start seconds (set-range: use start / cut-gap: gap start)" },
      { name: "end", flag: "--end", type: "number", label: "end seconds (set-range: use end / cut-gap: gap end)" },
      { name: "gap_id", flag: "--gap-id", type: "text", label: "gap id (restore-gap)" },
      { name: "edited_by", flag: "--edited-by", type: "text", placeholder: "user:yourname", required: true, label: "記録に残す名前", remember: true },
      { name: "reason", flag: "--reason", type: "textarea", label: "why (e.g. shorten the wait before the reply)" },
    ],
  },
  {
    id: "use-timeline-status",
    stage: "subtitles",
    label: "切れ目の字幕を検査",
    command: "use-timeline-status",
    network: "local only",
    reason: "Readback: uses on the output timeline, excluded gaps, and every subtitle placed on each use it touches (split / partly excluded / excluded), with subtitles near a cut to listen to. Changes nothing.",
    fixed: [["--episode-dir", "{epDir}"]],
    fields: [],
  },
  {
    id: "make-episode",
    stage: "source_media",
    label: "一本まとめて作る",
    command: "make-episode",
    network: "yt-dlp downloads the section from the URL (or copies a local file); then local only",
    reason: "Fetch -> transcribe -> subtitle drafts -> full render -> review request with a provisional verdict -> shared folder, in one run. Re-running skips what is already there. Approves nothing.",
    fixed: [["--episode-id", "{epId}"], ["--root", "{epRoot}"]],
    fields: [
      { name: "source_url", flag: "--source-url", type: "text", label: "元配信のURL" },
      { name: "section", flag: "--section", type: "text", label: "使う区間（例 1:23:00-1:26:30）" },
      { name: "source_path", flag: "--source-path", type: "text", label: "またはこの端末の動画ファイル" },
      { name: "registered_by", flag: "--registered-by", type: "text", placeholder: "user:yourname", required: true, label: "記録に残す名前", remember: true },
      { name: "engine", flag: "--engine", type: "select", options: ["whisper-cpp", "vosk", "fake"], default: "whisper-cpp", required: true },
      { name: "model", flag: "--model", type: "text", label: "whisper.cpp ggml .bin / Vosk model directory (blank: pinned model fetched once)" },
      { name: "vad_model", flag: "--vad-model", type: "text", label: "whisper.cpp voice-activity model (blank: pinned model fetched once)" },
      { name: "output_id", flag: "--output-id", type: "text", default: "full_{stamp}", required: true },
    ],
  },
  {
    id: "make-from-clip",
    stage: "source_media",
    label: "切り抜きURLから作る",
    command: "trace-clip-source",
    network: "yt-dlp reads the clip and stream (audio only, for matching), then fetches the chosen section",
    reason: "Finds the original stream and section by itself (description time, else the clip's audio inside the stream, else the most-replayed part, else the clip itself), logs which rule it used, then runs the one-run make. You judge the render.",
    fixedFlags: ["--make"],
    fixed: [["--episode-id", "{epId}"], ["--root", "{epRoot}"], ["--cache-dir", "{epRoot}/_trace"]],
    fields: [
      { name: "clip_url", flag: "--clip-url", type: "text", label: "clip (kirinuki) URL", required: true },
      { name: "source_url", flag: "--source-url", type: "text", label: "original stream, only if already picked" },
      { name: "registered_by", flag: "--registered-by", type: "text", placeholder: "user:yourname", required: true, label: "記録に残す名前", remember: true },
      { name: "output_id", flag: "--output-id", type: "text", default: "full_{stamp}", required: true },
    ],
  },
  {
    id: "pull-episode",
    stage: "source_media",
    label: "共有から受け取る",
    command: "pull-episode",
    network: "local copy from the shared (Drive) folder",
    reason: "Restores this episode from the shared folder (CLIPPIPEGEN_SHARED_ROOT) before working here. Stops instead of overwriting files changed on this machine; deletes nothing.",
    fixed: [["--episode-id", "{epId}"], ["--episodes-dir", "{epRoot}"]],
    fields: [{ name: "shared_root", flag: "--shared-root", type: "text", label: "shared folder (blank: CLIPPIPEGEN_SHARED_ROOT)" }],
  },
  {
    id: "push-episode",
    stage: "source_media",
    label: "共有へ送る",
    command: "push-episode",
    network: "local copy to the shared (Drive) folder",
    reason: "Copies this episode to the shared folder so another machine (J / U9 / Planner007) can carry on. Stops when another machine sent a newer copy since the last sync; deletes nothing.",
    fixed: [["--episode-dir", "{epDir}"]],
    fields: [{ name: "shared_root", flag: "--shared-root", type: "text", label: "shared folder (blank: CLIPPIPEGEN_SHARED_ROOT)" }],
  },
  {
    id: "build-episode-pack",
    stage: "pack",
    label: "episode_packを作る",
    command: "build-episode-pack",
    network: "local only",
    reason: "Writes episode_pack.json linking every artifact and decision receipt by SHA-256 (readback, approves nothing).",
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
