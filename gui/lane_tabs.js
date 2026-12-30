// Rights / Materials / Editing / Preview Pack / Thumbnail / Settings tabs. Each one says
// what is missing in a sentence, shows the things themselves, then offers the stage actions
// the Episode tab already uses. States come from status-episode; only their wording is here.
// Loaded before renderer.js and sharing its scope, like editor_flow.js.

const STATE_WORDS = { ready: "そろっています", blocked: "不備あり", manual_needed: "材料待ち", missing: "まだなし" };
const MATERIAL_KINDS = {
  source_video: "元の映像", source_audio: "元の音声", character_image: "人物", background_image: "背景",
  logo: "ロゴ", bgm: "BGM", se: "効果音", other: "その他",
};
const FIELD_WORDS = {
  url: "URL", title: "題名", channel: "チャンネル名", channel_id: "チャンネルID", platform: "配信サイト",
};
// Plain wording for the problems people actually meet; anything else keeps the CLI's own message.
const ISSUE_WORDS = {
  TALENTS_EMPTY: () => "出演者が書かれていません。",
  SOURCE_VIDEO_MISSING: () => "元配信の情報がありません。",
  SOURCE_VIDEO_FIELD_MISSING: (field) => `元配信の${FIELD_WORDS[field.split(".").pop()] || field} が書かれていません。`,
  COMPLIANCE_CHECK_MISSING: () => "権利の確認の記録がありません。",
  VOD_STATUS_REVIEW: () => "元配信の公開状態を確かめてください。",
  THIRD_PARTY_IP_REVIEW: () => "ほかの権利者の素材が含まれます。扱いを確かめてください。",
  LEDGER_FILE_NOT_FOUND: () => "素材のファイルが見つかりません。",
  LEDGER_HASH_MISMATCH: () => "素材の中身が、登録した時から変わっています。",
  LEDGER_SIDECAR_NOT_FOUND: () => "出典の記録（sidecar.json）が見つかりません。",
};

const ARTIFACT_WORDS = {
  "Preview manifest": "一覧ファイル", "Preview report": "まとめのページ", "Source WAV": "元の音声", "Fetch receipt": "取得の記録",
  Sidecar: "出典の記録", "Material ledger": "素材の台帳", Transcript: "文字起こし", "Edit pack": "編集データ",
};
// Stage labels for the pipeline list; ids come from episode_pipeline.py.
const STAGE_WORDS = {
  rights: "権利の記録", source_media: "元の映像と音声", transcript: "文字起こし", cuts: "カット候補", context_check: "前後の文脈",
  subtitles: "字幕の下書き", render: "出力", nle_export: "編集ソフトへの書き出し", thumbnail: "サムネイル", publish_draft: "投稿の下書き", upload_receipt: "非公開投稿の記録",
};
const DECISION_WORDS = {
  rights_acceptance: "権利の承諾", editorial: "編集の判定", production_render: "仕上げ出力の判定",
  accept: "承諾・合格", reject: "不合格", bounded_repair: "直してから使う", manifest: "作った時の記録", private_upload: "非公開の投稿まで",
  rights_manifest: "権利の記録", publish_draft: "投稿の下書き", rendered_video: "出力した動画", artifact: "対象のファイル",
};

function stateWord(value) {
  return STATE_WORDS[value] || value || "不明";
}

function setLane(name, laneState, says) {
  const badge = document.querySelector(`#${name}-state`);
  badge.textContent = stateWord(laneState);
  badge.className = `badge ${stateClass(laneState)}`;
  document.querySelector(`#${name}-says`).textContent = says;
}

function renderIssues(name, issues) {
  const shown = issues.slice(0, 6).map((issue) => {
    const field = String(issue.field || "");
    const words = ISSUE_WORDS[issue.code]?.(field);
    const row = node("div", "issue-row", words || issue.message || issue.code);
    row.append(node("code", "", `${issue.code || "ISSUE"} @ ${field || "?"}: ${issue.message || ""}`));
    return row;
  });
  if (issues.length > 6) shown.push(node("p", "muted small", `ほかに ${issues.length - 6}件`));
  document.querySelector(`#${name}-issues`).replaceChildren(...shown);
}

// lead: the first button moves this Episode forward; otherwise nothing here is due, so none stands out.
function laneActions(name, buttons, lead = true) {
  document.querySelector(`#${name}-actions`).replaceChildren(
    ...buttons.filter(Boolean).map(([label, run], index) => flowButton(label, index === 0 && lead ? "btn-action" : "btn-plain", run)),
  );
}

function renderRights(rights) {
  const issues = [...(rights.schema_issues || []), ...(rights.review_notes || [])];
  const accepted = (state.status?.decisions || []).some((d) => d.kind === "rights_acceptance" && d.state === "current" && d.verdict === "accept");
  const lead = rights.state === "missing" ? "この Episode には権利の記録がまだありません。"
    : issues.length ? `書き足す所が ${issues.length}件あります。` : "元配信の情報はそろっています。";
  setLane("rights", rights.state, `${lead}編集・出力・試写はこのまま進められます。投稿の前に、権利の承諾の記録が要ります。`);
  renderIssues("rights", issues);
  const source = rights.source_video || {};
  const check = { passed: "問題なし", pending: "確認中", failed: "問題あり" }[rights.compliance_status] || "未記録";
  const vod = { public: "公開", unlisted: "限定公開", private: "非公開", deleted: "削除済み", members_only: "メンバー限定" }[source.vod_status] || source.vod_status || "未記入";
  renderDetails("#rights-content", rights.state === "missing" ? [] : [
    ["元配信", source.title || "未記入"],
    ["チャンネル", source.channel || "未記入"],
    ["URL", source.url || "未記入"],
    ["元配信の公開状態", source.membership_only && source.vod_status !== "members_only" ? `${vod}（メンバー限定）` : vod],
    ["出演者", (rights.talents || []).filter(Boolean).join("、") || "未記入"],
    ["権利の確認", rights.checked_by ? `${check}（${rights.checked_by}）` : check],
    ["権利の承諾", accepted ? "記録あり" : "まだ記録がありません"],
  ]);
  laneActions("rights", rights.state === "missing"
    ? [["Episodeを作る…", () => openAction("init-episode")]]
    : [["権利の承諾を記録…", () => openDecisionForm("rights")], ["記録の不備を検査…", () => openAction("validate-rights")]], rights.state === "missing");
}

function renderMaterials(materials) {
  const items = materials.items || [];
  const issues = materials.audit_issues || [];
  const selection = state.status?.selection || {};
  const media = selection.current_version?.media || {};
  const adopted = new Set(Object.values(media).map((m) => m.material_id));
  const waiting = items.filter((m) => ["source_video", "source_audio"].includes(m.kind) && !adopted.has(m.id));
  setLane("materials", materials.state, !items.length ? "素材がまだありません。元配信から一本作ると、映像と音声が入ります。"
    : issues.length ? `登録した素材に、直す所が ${issues.length}件あります。`
      : `素材は ${items.length}件です。${adopted.size ? "" : "使う映像と音声は、まだ決めていません。"}`);
  renderIssues("materials", issues);
  document.querySelector("#materials-content").replaceChildren(...[...items].sort((a, b) => adopted.has(b.id) - adopted.has(a.id)).map((m) => {
    const row = node("div", "material-row");
    const [word, tone] = !m.exists ? ["ファイルなし", "blocked"] : adopted.has(m.id) ? ["使用中", "ok"]
      : waiting.includes(m) ? ["未採用", "missing"] : ["登録済み", "ok"];
    const size = m.byte_size ? ` ・ ${(m.byte_size / 1e6).toFixed(m.byte_size < 1e7 ? 1 : 0)} MB` : "";
    row.append(node("span", "muted", MATERIAL_KINDS[m.kind] || m.kind), node("strong", "", m.id), node("span", `badge ${tone}`, word),
      node("span", "path", `${m.path || "場所の記録なし"}${size}`));
    return row;
  }));
  const kinds = new Set(waiting.map((m) => m.kind));
  const canAdopt = waiting.length && (adopted.size || kinds.size === 2);
  laneActions("materials", items.length
    ? [canAdopt && ["使う素材を選ぶ…", () => openFlowStep("adopt-episode-media")], ["映像を取得…", () => openAction("fetch-source-video")], ["音声を取り出す…", () => openFlowStep("fetch-source-audio")]]
    : [["元配信から一本作る…", () => openAction("make-episode")], ["映像を取得…", () => openAction("fetch-source-video")]], !adopted.size);
}

function renderEditing(editing, pack) {
  const issues = [...(editing.schema_issues || []), ...(editing.transcript?.schema_issues || [])];
  const words = editing.transcript || {};
  const hasWords = Boolean(words.segments_count);
  const cuts = editing.cut_candidates_count || 0;
  const subtitles = editing.subtitles_count || 0;
  // The lane state asks for cut candidates; an edit made from a plan on the Episode tab needs none.
  const planned = editing.state === "manual_needed" && subtitles > 0;
  setLane("editing", planned ? "ready" : editing.state, issues.length ? `編集データに直す所が ${issues.length}件あります。`
    : !hasWords ? "文字起こしがまだありません。編集案と字幕のもとになります。"
      : !pack.exists ? "文字起こしはあります。次に編集データを作ります。"
        : !subtitles ? "字幕がまだありません。文字起こしから下書きを作れます。"
          : `字幕は ${subtitles}枚あります。どこを使うかは Episode の「編集案」で決めます。`);
  renderIssues("editing", issues);
  const context = editing.context_checks || {};
  const unread = words.segment_review_counts?.unreviewed_count || 0;
  renderDetails("#editing-content", [
    ["文字起こし", hasWords ? `${words.segments_count}行${unread ? `（うち ${unread}行は人が未確認）` : ""}` : "なし"],
    ["字幕", subtitles ? `${subtitles}枚` : "なし"],
    ["カット候補", cuts ? `${cuts}件（選んだもの ${editing.selected_cuts_count || 0}件）` : "なし（編集案を使うときは要りません）"],
    ...(cuts ? [["カットの前後の文脈", `問題なし ${context.passed_count || 0}・要確認 ${context.needs_review_count || 0}・問題あり ${context.failed_count || 0}・未確認 ${context.not_checked_count || 0}`]] : []),
    ["編集データ", pack.exists ? pack.path : "まだありません"],
  ]);
  const cut = ["カット候補を作る…", () => openAction("generate-cuts")];
  const context_ = cuts && ["前後の文脈を検査…", () => openAction("check-cut-context")];
  const draft = ["字幕の下書きを作る…", () => openAction("generate-subtitles")];
  laneActions("editing", !hasWords ? [["文字起こし…", () => openAction("transcribe-audio")]]
    : !pack.exists ? [["編集データを作る…", () => openAction("init-edit-pack")]]
      : !subtitles ? [draft, cut, context_]
        : [["Episode の編集案へ", () => { selectTab("episode"); openFlowStep("review-plan"); }], draft, cut, context_]);
}

let thumbnailRequest = 0;

async function renderThumbnail(thumbnail) {
  const issues = [...(thumbnail.input_schema_issues || []), ...(thumbnail.result_errors || []).map((e) => (typeof e === "string" ? { code: "PATCH", message: e } : e))];
  const slots = thumbnail.slots_count || 0;
  const patched = (thumbnail.readback || []).length;
  setLane("thumbnail", thumbnail.state, issues.length ? `差し込みに直す所が ${issues.length}件あります。`
    : thumbnail.entry_id ? `試写ページ ${thumbnail.entry_id} の画像です。投稿の下書きにもこの画像を使います。`
      : slots ? `YMM4 への差し込みの指定が ${slots}か所あります。${patched ? `${patched}か所に入りました。` : "まだ差し込んでいません。"}`
        : "サムネイルはまだありません。出力の一場面から、試写ページと一緒に作れます。");
  renderIssues("thumbnail", issues);
  renderDetails("#thumbnail-content", thumbnail.path ? [["画像の場所", thumbnail.path]] : []);
  const output = Boolean(state.status?.selection?.current_output);
  laneActions("thumbnail", [
    output && [thumbnail.entry_id ? "題名と画像を選び直す…" : "試写ページと画像を作る…", () => openAction("make-preview-entry")],
    ["YMM4 で書き出した画像を検査…", () => openAction("finalize-thumbnail")],
  ], output && !thumbnail.entry_id);
  const image = document.querySelector("#thumbnail-image");
  const request = ++thumbnailRequest;
  image.hidden = true;
  if (!thumbnail.path) return;
  try {
    const url = await window.clipPipe.outputUrl(thumbnail.path);
    if (request !== thumbnailRequest) return;
    image.src = url;
    image.hidden = false;
  } catch (_error) {
    if (request === thumbnailRequest) document.querySelector("#thumbnail-says").textContent = "サムネイルの画像を開けません。ファイルが移動していないか確かめてください。";
  }
}

function renderWorkspace(ws) {
  renderDetails("#workspace-content", [
    ["作業フォルダ", ws.workspaceRoot || "不明"],
    ["決め方", ws.source === "CLIPPIPEGEN_WORKSPACE" ? "環境変数 CLIPPIPEGEN_WORKSPACE で指定" : "アプリの場所（標準）"],
    ["アプリの場所", ws.repoRoot || "不明"],
    ["使う Python", ws.python || "不明"],
  ]);
}

function renderSettings(settings) {
  const bridge = settings.bridge_config || {};
  setLane("settings", bridge.ready ? "ready" : "missing", bridge.ready
    ? "YMM4 のサムネイルへ差し込む時に使います。NLMYTGen が見つかっています。"
    : "NLMYTGen が見つかりません。YMM4 への差し込みだけが使えません。ほかの工程はそのまま進められます。");
  renderDetails("#settings-content", [
    ["設定ファイル", bridge.exists ? bridge.path : `${bridge.path || "不明"}（なし。自動で探します）`],
    ...(bridge.ready ? [] : [["見つからない理由", bridge.message || "不明"]]),
  ]);
}

function renderPreview(preview) {
  if (!document.querySelector("#preview-state")) return;
  const manifest = preview?.manifest;
  const missing = !preview || preview.state === "missing";
  setLane("preview", preview?.state || "missing", missing
    ? "この Episode に試写パックはありません。なくても困りません。ふだんの試写は、Episode の「出力と試写」で行います。"
    : manifest ? "取得から字幕までの動きを確かめるための一式です。見るだけの画面で、ここから作り直しはしません。"
      : "試写パックを読めません。");
  renderWarningList(missing ? [] : previewWarnings(preview));
  renderDetails("#preview-summary", missing || !manifest ? [] : previewReadbackRows(preview));
  document.querySelector("#preview-details").hidden = !preview?.artifacts?.length;
  renderArtifactLinks(preview?.artifacts || []);
  laneActions("preview", missing ? [["Episode の試写へ", () => selectTab("episode")]] : []);
}

function previewReadbackRows(preview) {
  const manifest = preview.manifest || {};
  const counts = manifest.cuts?.context_counts || {};
  return [
    ["Episode", manifest.episode_id || "未記入"],
    ["もとのファイル", manifest.input?.path || "未記入"],
    ["素材", manifest.material?.material_id || "未記入"],
    ["文字起こし", `${manifest.transcript?.segment_count ?? 0}行`],
    ["カット候補", `${manifest.cuts?.candidate_count ?? 0}件（問題なし ${counts.passed ?? 0}・要確認 ${counts.needs_review ?? 0}・問題あり ${counts.failed ?? 0}・未確認 ${counts.not_checked ?? 0}）`],
    ["字幕", `${manifest.subtitles?.subtitle_count ?? 0}枚`],
    ["一覧ファイル", preview.relativePath || relativePath(preview.manifestPath)],
  ];
}

function previewWarnings(preview) {
  const lines = (preview.validationIssues || []).map((issue) => `形式の不備: ${issue}`);
  if (preview.error) lines.push(preview.error);
  if (preview.manifest?.transcript?.not_for_acceptance === true) lines.push("試験用の文字起こしです。中身の採否には使えません。");
  const absent = (preview.artifacts || []).filter((a) => !a.exists).map((a) => ARTIFACT_WORDS[a.label] || a.label);
  if (absent.length) lines.push(`見つからないファイル: ${absent.join("、")}`);
  (preview.manifest?.warnings || []).forEach((warning) => lines.push(String(warning)));
  (preview.candidateManifests || []).slice(0, preview.manifest ? 0 : 5).forEach((c) => lines.push(`候補: ${c.relativePath}`));
  return [...new Set(lines)];
}

function renderWarningList(warnings) {
  document.querySelector("#preview-warnings").replaceChildren(...warnings.map((text) => node("div", "warning-item", text)));
}

function renderArtifactLinks(artifacts) {
  document.querySelector("#preview-artifacts").replaceChildren(...artifacts.map((artifact) => {
    const row = node("div", "artifact-row");
    const link = node("a", "", artifact.path || artifact.fullPath || "場所の記録なし");
    link.href = artifact.url || "#";
    link.target = "_blank";
    link.rel = "noreferrer";
    row.append(node("span", "", ARTIFACT_WORDS[artifact.label] || artifact.label), link, node("span", `badge ${artifact.exists ? "ok" : "missing"}`, artifact.exists ? "あり" : "なし"));
    return row;
  }));
}
