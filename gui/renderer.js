const state = {
  actionSpecs: [],
  decisionKinds: null,
  workspace: null,
  episodes: [],
  status: null,
  preview: null,
  currentTab: "episode",
  errors: {
    status: null,
    preview: null,
  },
  loading: {
    status: false,
    preview: false,
  },
};

const tabs = Array.from(document.querySelectorAll(".tab"));
const views = Array.from(document.querySelectorAll(".view"));
const title = document.querySelector("#view-title");
const form = document.querySelector("#episode-form");
const episodeDirInput = document.querySelector("#episode-dir");
const errorPanel = document.querySelector("#error-panel");

const tabTitles = {
  episode: "Episode",
  rights: "Rights",
  materials: "Materials",
  editing: "Editing",
  preview: "Preview Pack",
  thumbnail: "Thumbnail",
  settings: "Settings",
};

tabs.forEach((tab) => {
  tab.addEventListener("click", () => {
    selectTab(tab.dataset.tab);
  });
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  await Promise.all([loadEpisodeList(), refreshStatus()]);
});

function selectTab(tabName) {
  state.currentTab = tabName;
  tabs.forEach((tab) => tab.classList.toggle("active", tab.dataset.tab === tabName));
  views.forEach((view) => view.classList.toggle("active", view.id === `view-${tabName}`));
  title.textContent = tabTitles[tabName] || "Episode";
  renderFeedbackPanel();
}

async function refreshStatus() {
  const episodeDirRaw = episodeDirInput.value.trim() || "samples/episode_example";
  const episodeDir = stripPairedQuotes(episodeDirRaw);
  const manifestOnlyInput = episodeDir.toLowerCase().endsWith("preview_manifest.json");
  const shouldRunStatus = state.currentTab !== "preview" && !manifestOnlyInput;
  if (shouldRunStatus) {
    state.loading.status = true;
    state.errors.status = null;
  }
  state.loading.preview = true;
  state.errors.preview = null;
  renderFeedbackPanel();

  const [response, previewResponse] = await Promise.all([
    shouldRunStatus
      ? window.clipPipe.statusEpisode(episodeDir).catch((error) => ({
          ok: false,
          error: String(error?.message || error || "status-episode failed"),
        }))
      : Promise.resolve({ ok: null }),
    window.clipPipe.readPreviewPack(episodeDir).catch((error) => ({
      ok: false,
      state: "blocked",
      error: String(error?.message || error || "preview pack read failed"),
      validationIssues: [],
      artifacts: [],
      warnings: [],
    })),
  ]);
  if (response.ok === false) {
    state.errors.status = response.error || response.stderr || "status-episode failed";
  } else if (response.ok === true) {
    state.errors.status = null;
    state.status = response.status;
    renderStatus(response.status);
  }
  if (!previewResponse) {
    state.errors.preview = "preview pack read failed";
  }
  if (shouldRunStatus) {
    state.loading.status = false;
  }
  state.loading.preview = false;
  state.preview = previewResponse;
  renderPreview(previewResponse);
  renderFeedbackPanel();
}

function renderStatus(status) {
  renderEpisode(status);
  renderRights(status.rights);
  renderMaterials(status.materials);
  renderEditing(status.editing || {}, status.artifacts?.edit_pack || {});
  renderThumbnail(status.thumbnail);
  renderSettings(status.settings);
  prefillActionForms(status);
}

function renderEditing(editing, edit_pack_artifact) {
  document.querySelector("#editing-state").textContent = editing.state || "missing";
  document.querySelector("#editing-state").className = `badge ${stateClass(editing.state)}`;
  const rows = [
    ["edit_pack", edit_pack_artifact.path || "(missing)"],
    ["cut_candidates_count", editing.cut_candidates_count ?? 0],
    ["selected_cuts_count", editing.selected_cuts_count ?? 0],
    ["subtitles_count", editing.subtitles_count ?? 0],
    ["context_passed_count", editing.context_checks?.passed_count ?? 0],
    ["context_needs_review_count", editing.context_checks?.needs_review_count ?? 0],
    ["context_failed_count", editing.context_checks?.failed_count ?? 0],
    ["context_not_checked_count", editing.context_checks?.not_checked_count ?? 0],
    ["schema_issues_count", editing.schema_issues_count ?? 0],
  ];
  renderDetails("#editing-content", rows, editing.schema_issues || []);
}

// ---------- workspace and episode list ----------

async function loadWorkspace() {
  try {
    state.workspace = await window.clipPipe.workspaceInfo();
  } catch (error) {
    state.workspace = null;
  }
  const ws = state.workspace || {};
  document.querySelector("#workspace-eyebrow").textContent = ws.workspaceRoot
    ? `Operator console · workspace ${ws.workspaceRoot}`
    : "Operator console";
  renderDetails("#workspace-content", [
    ["workspace_root", ws.workspaceRoot || "(unknown)"],
    ["source", ws.source || "(unknown)"],
    ["repo_root", ws.repoRoot || "(unknown)"],
    ["python", ws.python || "(unknown)"],
  ]);
}

async function loadEpisodeList() {
  let listing = { episodes: [] };
  try {
    listing = await window.clipPipe.listEpisodes();
  } catch (error) {
    listing = { episodes: [], error: String(error?.message || error) };
  }
  state.episodes = listing.episodes || [];
  renderEpisodeList();
}

function normalizeDir(value) {
  return stripPairedQuotes(value).replace(/\\/g, "/").replace(/\/+$/, "").toLowerCase();
}

function renderEpisodeList() {
  const container = document.querySelector("#episode-list");
  const current = normalizeDir(episodeDirInput.value || "");
  container.replaceChildren();
  document.querySelector("#episode-count").textContent = `${state.episodes.length} found`;
  if (state.episodes.length === 0) {
    const empty = document.createElement("p");
    empty.className = "muted small";
    empty.textContent = "Episode がなくても元配信を検索できます。";
    container.append(empty);
    return;
  }
  state.episodes.forEach((episode) => {
    const row = document.createElement("button");
    row.type = "button";
    row.className = "episode-row";
    row.setAttribute("role", "option");
    const selected = normalizeDir(episode.dir) === current;
    row.classList.toggle("active", selected);
    row.setAttribute("aria-selected", selected ? "true" : "false");
    const name = document.createElement("span");
    name.className = "episode-row-id";
    name.textContent = episode.id;
    const when = document.createElement("span");
    when.className = "episode-row-time";
    when.textContent = episode.mtimeMs ? new Date(episode.mtimeMs).toISOString().slice(0, 10) : "";
    row.append(name, when);
    row.addEventListener("click", async () => {
      episodeDirInput.value = episode.dir;
      resetDerivedFields();
      renderEpisodeList();
      await refreshStatus();
    });
    container.append(row);
  });
}

function resetDerivedFields() {
  document.querySelectorAll('[data-derived="true"]').forEach((el) => {
    el.value = "";
  });
}

function renderPipeline(pipeline) {
  const summary = document.querySelector("#pipeline-summary");
  const list = document.querySelector("#pipeline-stages");
  list.replaceChildren();
  if (!pipeline || !Array.isArray(pipeline.stages)) {
    summary.textContent = "unknown";
    summary.className = "badge missing";
    document.querySelector("#pipeline-target").textContent =
      "status-episode did not return pipeline stages (older CLI?).";
    return;
  }
  summary.textContent = `${pipeline.ready_count}/${pipeline.stage_count} ready`;
  summary.className = `badge ${pipeline.end_to_end_ready ? "ok" : "manual"}`;
  const first = pipeline.first_incomplete_stage;
  document.querySelector("#pipeline-target").textContent =
    `Goal: ${pipeline.completion_target}. ` +
    (first ? `First incomplete stage: ${first}.` : "Every stage is present.") +
    " Readback only; states do not approve rights, production, or publishing.";
  pipeline.stages.forEach((stage, index) => {
    const row = document.createElement("div");
    row.className = "stage-row";
    if (stage.id === first) row.classList.add("first-incomplete");

    const order = document.createElement("span");
    order.className = "stage-order";
    order.textContent = String(index + 1);

    const badge = document.createElement("span");
    badge.className = `badge ${stateClass(stage.state)}`;
    badge.textContent = stage.state;

    const body = document.createElement("div");
    body.className = "stage-body";
    const head = document.createElement("div");
    head.className = "stage-head";
    const label = document.createElement("strong");
    label.textContent = stage.label;
    const ids = document.createElement("span");
    ids.className = "muted small";
    ids.textContent = (stage.feature_ids || []).join(" / ") + (stage.implemented ? "" : " · not implemented yet");
    head.append(label, ids);
    body.append(head);
    if (stage.detail) {
      const detail = document.createElement("p");
      detail.className = "stage-detail";
      detail.textContent = stage.detail;
      body.append(detail);
    }
    if ((stage.evidence || []).length > 0) {
      const evidence = document.createElement("p");
      evidence.className = "stage-evidence";
      const extra = stage.evidence.length > 1 ? `  (+${stage.evidence.length - 1})` : "";
      evidence.textContent = stage.evidence[0] + extra;
      evidence.title = stage.evidence.join("\n");
      body.append(evidence);
    }

    row.append(order, badge, body, stageActionsCell(stage));
    list.append(row);
  });
}

// ---------- SH-03d stage actions / SH-11 decision form ----------

const DECISION_KIND_BY_STAGE = {
  rights: "rights_acceptance",
  cuts: "editorial",
  context_check: "editorial",
  subtitles: "editorial",
  render: "production_render",
  nle_export: "editorial",
  publish_draft: "rights_acceptance",
};

const stageActionPanel = document.querySelector("#stage-action-panel");
const stageActionForm = document.querySelector("#stage-action-form");
const stageActionLog = document.querySelector("#stage-action-log");
const stageActionRun = document.querySelector("#stage-action-run");
const stageActionCancel = document.querySelector("#stage-action-cancel");
let activeAction = null; // { type: "stage" | "decision", spec?, kind? }
let activeRunId = null;

window.clipPipe.onActionOutput(({ runId, stream, chunk }) => {
  if (runId !== activeRunId) return;
  stageActionLog.hidden = false;
  stageActionLog.textContent = tail(`${stageActionLog.textContent}${chunk}`, 200);
  stageActionLog.scrollTop = stageActionLog.scrollHeight;
});

const streamResults = document.querySelector("#stream-results");
const searchButton = document.querySelector("#search-streams");
async function loadActionSpecs() {
  try {
    state.actionSpecs = await window.clipPipe.stageActionSpecs();
    const search = state.actionSpecs.find((spec) => spec.id === "search-streams");
    if (search) {
      searchButton.disabled = false;
      searchButton.onclick = () => openStageAction(search);
    }
  } catch (_error) {
    state.actionSpecs = [];
  }
  if (state.status) renderPipeline(state.status.pipeline);
}

async function loadDecisionKinds() {
  if (state.decisionKinds) return state.decisionKinds;
  const response = await window.clipPipe.decisionKinds();
  if (!response.ok) throw new Error(response.error || "could not read decision kinds");
  state.decisionKinds = response.kinds;
  return state.decisionKinds;
}

function stageActionsCell(stage) {
  const cell = document.createElement("div");
  cell.className = "stage-actions";
  const specs = (state.actionSpecs || []).filter((spec) => spec.stage === stage.id);
  specs.forEach((spec) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "btn-small";
    button.textContent = spec.label;
    button.addEventListener("click", () => openStageAction(spec));
    cell.append(button);
  });
  if (DECISION_KIND_BY_STAGE[stage.id]) {
    const decide = document.createElement("button");
    decide.type = "button";
    decide.className = "btn-small btn-decision";
    decide.textContent = "判定を記録…";
    decide.addEventListener("click", () => openDecisionForm(stage.id));
    cell.append(decide);
  }
  if (specs.length === 0 && stage.state !== "ready") {
    const command = document.createElement("code");
    command.className = "stage-command";
    command.textContent = stage.next_command;
    cell.append(command);
  }
  return cell;
}

function latestDecisionPath(kind) {
  const current = (state.status?.decisions || []).filter((d) => d.kind === kind && d.state === "current");
  current.sort((a, b) => String(b.reviewed_at || "").localeCompare(String(a.reviewed_at || "")));
  return current[0]?.path || "";
}

function episodeContext() {
  const raw = stripPairedQuotes(episodeDirInput.value || "samples/episode_example").replace(/\\/g, "/").replace(/\/+$/, "");
  const parts = raw.split("/");
  const epId = parts[parts.length - 1] || "";
  const epRoot = parts.slice(0, -1).join("/") || ".";
  // Only the explicit adoption feeds later stages; with nothing adopted the
  // fields stay empty instead of falling back to the first ledger entry.
  const selection = state.status?.selection || {};
  const adoptedMedia = selection.current_version?.media || {};
  const video = adoptedMedia.video ? { path: adoptedMedia.video.path, id: adoptedMedia.video.material_id } : {};
  const audio = adoptedMedia.audio ? { path: adoptedMedia.audio.path, id: adoptedMedia.audio.material_id } : {};
  const now = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  const stamp = `${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}_${pad(now.getHours())}${pad(now.getMinutes())}${pad(now.getSeconds())}`;
  return {
    epDir: raw,
    epId,
    epRoot,
    sourceVideo: video.path || "",
    sourceVideoId: video.id || "",
    sourceAudio: audio.path || "",
    sourceAudioId: audio.id || "",
    currentOutput: selection.current_output?.path || "",
    currentOutputId: selection.current_output?.output_id || "",
    adoptVideoId: video.id || "",
    adoptAudioId: audio.id || "",
    reselectVersionId: "",
    latestRightsDecision: latestDecisionPath("rights_acceptance"),
    rightsManifest: state.status?.artifacts?.rights_manifest?.path || `${raw}/rights_manifest.json`,
    stamp,
  };
}

function expandTemplate(template, ctx) {
  return String(template ?? "").replace(/\{(\w+)\}/g, (_m, key) => (ctx[key] ?? ""));
}

// Shown instead of the CLI's option values; the value sent stays the same.
const OPTION_LABELS = {
  "": "選んでください", yes: "はい", no: "いいえ",
  "local-media-video": "この端末の動画を使う", "yt-dlp-video": "YouTube から取得",
  "local-media-audio": "取得済みの映像から取り出す", "yt-dlp-audio": "YouTube から取得",
  "whisper-cpp": "whisper.cpp（標準）", vosk: "Vosk", fake: "試験用",
  auto: "確認用（標準）", uses: "使う区間だけ", production: "仕上げ（本番の字幕と画質）", tiny: "冒頭だけ",
  diagnostic: "焼き込む", off: "なし", native: "動画に焼き込む", sidecar: "別ファイル", none: "なし",
  private: "非公開", unlisted: "限定公開",
  "set-range": "範囲を変える", "cut-gap": "途中を切る", "restore-gap": "切った所を戻す",
};

function fieldControl(field, value) {
  let control;
  const choices = field.choices ? materialChoices(field.choices) : [];
  if (choices.length) {
    control = document.createElement("select");
    control.append(new Option("選んでください", ""), ...choices.map((id) => new Option(id, id)));
    control.value = value || "";
  } else if (field.type === "select") {
    control = document.createElement("select");
    field.options.forEach((option) => {
      const opt = document.createElement("option");
      opt.value = option;
      opt.textContent = OPTION_LABELS[option] ?? option;
      control.append(opt);
    });
    control.value = value || field.options[0];
  } else if (field.type === "checkbox") {
    control = document.createElement("input");
    control.type = "checkbox";
    control.checked = value === true;
  } else if (field.type === "textarea") {
    control = document.createElement("textarea");
    control.rows = 3;
    control.value = value || "";
  } else {
    control = document.createElement("input");
    control.type = ["number", "date"].includes(field.type) ? field.type : "text";
    if (field.type === "number") control.step = "any";
    control.spellcheck = false;
    control.value = value ?? "";
  }
  if (field.placeholder) control.placeholder = field.placeholder;
  control.dataset.field = field.name;
  return control;
}

function fieldRow(field, control) {
  const wrap = document.createElement("div");
  wrap.className = "field";
  const label = document.createElement("label");
  if (field.type === "checkbox") {
    label.append(control, ` ${field.label || field.name}`);
    wrap.append(label);
    return wrap;
  }
  label.textContent = field.label || field.name;
  if (field.required) {
    const req = document.createElement("span");
    req.className = "muted small";
    req.textContent = "（必須）";
    label.append(req);
  }
  control.id = `stage-field-${field.name}`;
  label.htmlFor = control.id;
  wrap.append(label, control);
  return wrap;
}

function showActionPanel(title, reason) {
  streamResults.replaceChildren();
  document.querySelector("#stage-action-title").textContent = title;
  document.querySelector("#stage-action-reason").textContent = reason;
  stageActionLog.hidden = true;
  stageActionLog.textContent = "";
  stageActionLog.classList.remove("ok", "fail");
  stageActionPanel.classList.remove("hidden");
  stageActionPanel.scrollTop = 0;
  followUp.replaceChildren();
  (stageActionForm.querySelector("input:not([type=checkbox]), select, textarea") || stageActionRun).focus();
}

function openStageAction(spec, overrides = {}, preset = {}) {
  const ctx = { ...episodeContext(), ...overrides };
  activeAction = { type: "stage", spec, ctx };
  stageActionForm.replaceChildren();
  spec.fields.forEach((field) => {
    const remembered = field.remember ? localStorage.getItem("clippipe.actor") : "";
    const value = field.name in preset ? preset[field.name]
      : field.type === "checkbox" ? field.default === true : expandTemplate(field.default, ctx) || remembered;
    stageActionForm.append(fieldRow(field, fieldControl(field, value)));
  });
  if (spec.fixed.length > 0 || (spec.fixedFlags || []).length > 0) {
    const fixed = document.createElement("details");
    fixed.className = "muted small action-fixed";
    fixed.innerHTML = "<summary>自動で入る値</summary><p></p>";
    fixed.lastElementChild.textContent =
      [...spec.fixed.map(([flag, tpl]) => `${flag} ${expandTemplate(tpl, ctx)}`), ...(spec.fixedFlags || [])].join("  ");
    stageActionForm.append(fixed);
  }
  stageActionRun.textContent = spec.id === "search-streams" ? "配信を検索" : "内容を確かめて実行";
  showActionPanel(spec.label, `${spec.reason} 通信: ${spec.network}`);
}

async function openDecisionForm(stageId) {
  let kinds;
  try {
    kinds = await loadDecisionKinds();
  } catch (error) {
    showActionPanel("Record decision", String(error.message || error));
    stageActionForm.replaceChildren();
    return;
  }
  const ctx = episodeContext();
  activeAction = { type: "decision", ctx, stageId };
  renderDecisionForm(kinds, DECISION_KIND_BY_STAGE[stageId] || kinds[0].kind, ctx, {});
  stageActionRun.textContent = "Record decision";
  showActionPanel(
    "Record decision",
    "Records your verdict bound to the SHA-256 of the files below (record-decision). Only a person fills this in; the receipt is never overwritten and goes stale if the files change.",
  );
}

function decisionSubjectDefault(role, ctx) {
  if (role === "rights_manifest") return ctx.rightsManifest;
  if (role === "rendered_video" || role === "artifact") return ctx.currentOutput;
  if (role === "publish_draft") return `${ctx.epDir}/publish_draft.json`;
  return "";
}

function renderDecisionForm(kinds, kindName, ctx, keep) {
  const kind = kinds.find((k) => k.kind === kindName) || kinds[0];
  activeAction.kind = kind;
  stageActionForm.replaceChildren();
  const kindField = { name: "kind", type: "select", options: kinds.map((k) => k.kind), label: "kind", required: true };
  const kindControl = fieldControl(kindField, kind.kind);
  kindControl.addEventListener("change", () => {
    renderDecisionForm(kinds, kindControl.value, ctx, collectDecisionValues());
  });
  stageActionForm.append(fieldRow(kindField, kindControl));
  const desc = document.createElement("p");
  desc.className = "muted small";
  desc.textContent = `${kind.feature_id}: ${kind.description}`;
  stageActionForm.append(desc);
  stageActionForm.append(
    fieldRow({ name: "verdict", label: "verdict", required: true }, fieldControl({ name: "verdict", type: "select", options: kind.verdicts }, keep.verdict)),
  );
  if ((kind.scopes || []).length > 0) {
    stageActionForm.append(
      fieldRow({ name: "scope", label: "scope", required: true }, fieldControl({ name: "scope", type: "select", options: kind.scopes }, keep.scope)),
    );
  }
  stageActionForm.append(
    fieldRow(
      { name: "reviewer", label: "reviewer (your name)", required: true },
      fieldControl({ name: "reviewer", type: "text", placeholder: "user:yourname" }, keep.reviewer || ""),
    ),
  );
  stageActionForm.append(fieldRow({ name: "notes", label: "notes" }, fieldControl({ name: "notes", type: "textarea" }, keep.notes || "")));
  const roles = kind.required_roles.length > 0 ? kind.required_roles : ["artifact"];
  roles.forEach((role) => {
    const name = `subject:${role}`;
    stageActionForm.append(
      fieldRow({ name, label: `subject ${role} (file path)`, required: true }, fieldControl({ name, type: "text" }, decisionSubjectDefault(role, ctx))),
    );
  });
  const output = `${ctx.epDir}/review/decisions/${kind.kind}_${ctx.stamp}.json`;
  stageActionForm.append(fieldRow({ name: "output", label: "receipt path", required: true }, fieldControl({ name: "output", type: "text" }, output)));
}

function collectFormValues() {
  const values = {};
  stageActionForm.querySelectorAll("[data-field]").forEach((el) => {
    values[el.dataset.field] = el.type === "checkbox" ? el.checked : el.value.trim();
  });
  return values;
}

function collectDecisionValues() {
  return collectFormValues();
}

function renderStreamResults(report) {
  streamResults.replaceChildren();
  function line(text, parent = streamResults) {
    const p = document.createElement("p");
    p.textContent = text;
    parent.append(p);
  }
  const labels = { found: "候補あり", empty: "調べた範囲に該当なし", failed: "取得失敗", partial: "一部取得失敗" };
  line(`${labels[report.status]} · 候補 ${report.candidates.length}件 · 除外 ${report.excluded.length}件`);
  for (const item of report.candidates) {
    const row = document.createElement("article");
    row.className = "selection-block";
    line(item.title, row);
    line(`${item.channel} · ${item.datetime.slice(0, 19).replace("T", " ")} JST · ${item.video_id}`, row);
    line(`${item.reason}　${item.url}`, row);
    const pick = document.createElement("button");
    pick.type = "button";
    pick.className = "btn-plain";
    pick.textContent = "映像だけ取得する…";
    pick.onclick = () => {
      if (activeRunId) return;
      if (!episodeDirInput.value.trim() || /^(samples\/)|preview_manifest\.json$/i.test(episodeContext().epDir)) {
        episodeDirInput.value = `episodes/stream_${item.video_id}`;
      }
      openStageAction(state.actionSpecs.find((spec) => spec.id === "fetch-source-video"));
      stageActionForm.querySelector('[data-field="mode"]').value = "yt-dlp-video";
      stageActionForm.querySelector('[data-field="source_url"]').value = item.url;
    };
    const make = document.createElement("button");
    make.type = "button";
    make.className = "btn-action";
    make.textContent = "この配信から一本作る…";
    make.onclick = () => {
      if (activeRunId) return;
      episodeDirInput.value = `episodes/stream_${item.video_id}`;
      openStageAction(state.actionSpecs.find((spec) => spec.id === "make-episode"), {}, { source_url: item.url });
    };
    row.append(make, " ", pick);
    streamResults.append(row);
  }
  const range = document.createElement("details");
  range.className = "muted small";
  range.append(node("summary", "", "調べた範囲と取得できなかった所"));
  for (const scope of report.scopes) {
    const result = scope.status === "searched" ? `${scope.count}件（上限${scope.limit}件）` :
      scope.status === "failed" ? "取得失敗" : "未検索";
    line(`${scope.target} — ${result}`, range);
  }
  for (const failure of report.failures) line(failure, range);
  line(`条件・結果・除外理由の保存先　${report.path}`, range);
  streamResults.append(range);
  streamResults.scrollIntoView({ block: "start" });
}

stageActionForm.addEventListener("input", () => streamResults.replaceChildren());

async function runActiveAction() {
  if (!activeAction || activeRunId) return;
  const pendingAction = activeAction;
  const searching = activeAction.spec?.id === "search-streams";
  const values = collectFormValues();
  if (searching && !values.topic && !(values.start && values.end)) {
    return showLocalError("話題または開始日・終了日を入力してください。");
  }
  let summaryLines;
  let invoke;
  let title;
  let reason;
  let commandLine;
  const runId = `run_${Date.now()}`;
  if (activeAction.type === "stage") {
    const { spec, ctx } = activeAction;
    if (ctx.epDir !== episodeContext().epDir) {
      return showLocalError("選んでいる Episode が変わりました。操作を開き直してください。");
    }
    if (spec.id === "edit-episode-uses" && values.op === "cut-gap") {
      if (!values.start || !values.end || !(Number(values.start) < Number(values.end))) {
        return showLocalError("bad_range: 開始と終了を秒で入れ、開始を終了より前にしてください。");
      }
    }
    const fixedValues = Object.fromEntries(spec.fixed.map(([flag, tpl]) => [flag, expandTemplate(tpl, ctx)]));
    const missing = spec.fields.filter((f) => f.required && f.type !== "checkbox" && !values[f.name]).map((f) => f.name);
    if (missing.length > 0) return showLocalError(`未入力の必須欄: ${spec.fields.filter((f) => missing.includes(f.name)).map((f) => f.label || f.name).join("、")}`);
    summaryLines = [
      ...Object.entries(fixedValues).map(([k, v]) => `  ${k} ${v}`),
      ...(spec.fixedFlags || []).map((flag) => `  ${flag}`),
      ...summarisePayload(values).split("\n"),
    ];
    commandLine = `python -m src.cli.main ${spec.command}`;
    title = spec.label;
    reason = spec.reason;
    invoke = () => window.clipPipe.runStageAction({ runId, actionId: spec.id, values, fixedValues });
  } else {
    const kind = activeAction.kind;
    const subjects = Object.entries(values)
      .filter(([k]) => k.startsWith("subject:"))
      .map(([k, v]) => ({ role: k.slice("subject:".length), path: v }));
    const payload = {
      kind: kind.kind,
      verdict: values.verdict,
      scope: values.scope,
      reviewer: values.reviewer,
      notes: values.notes,
      reviewed_at: new Date().toISOString(),
      subjects,
      output: values.output,
    };
    const missing = ["verdict", "reviewer", "output"].filter((k) => !payload[k]);
    if (subjects.some((s) => !s.path)) missing.push("subject path");
    if ((kind.scopes || []).length > 0 && !payload.scope) missing.push("scope");
    if (missing.length > 0) return showLocalError(`missing required fields: ${missing.join(", ")}`);
    summaryLines = summarisePayload({ ...payload, subjects: subjects.map((s) => `${s.role}=${s.path}`) }).split("\n");
    commandLine = "python -m src.cli.main record-decision";
    title = "Record decision";
    reason = "Writes an immutable decision receipt bound to the SHA-256 of each subject file. It does not approve anything outside its kind and scope.";
    invoke = () => window.clipPipe.recordDecision({ runId, payload });
  }

  let impactText = "";
  if (activeAction.type === "stage" && activeAction.spec.previewFlag) {
    const { spec, ctx } = activeAction;
    const fixedValues = Object.fromEntries(spec.fixed.map(([flag, tpl]) => [flag, expandTemplate(tpl, ctx)]));
    const pending = activeAction;
    stageActionLog.hidden = true;
    stageActionLog.textContent = "";
    stageActionRun.disabled = true;
    let preview;
    try {
      preview = await window.clipPipe.runStageAction({ runId: `${runId}_preview`, actionId: spec.id, values, fixedValues, preview: true });
    } finally {
      stageActionRun.disabled = false;
    }
    if (pending !== activeAction || ctx.epDir !== episodeContext().epDir) return;
    if (JSON.stringify(values) !== JSON.stringify(collectFormValues())) {
      return showLocalError("確認中に入力が変わりました。もう一度実行してください。");
    }
    let data = null;
    try {
      data = JSON.parse(preview.stdout || "");
    } catch (_error) {
      data = null;
    }
    if (!preview.ok || !data || data.ok === false) {
      const code = data?.code ? `${data.code}: ` : "";
      return showLocalError(`確認で止まりました。何も変わっていません。${code}${data?.error || preview.error || preview.stderr || "unknown error"}`);
    }
    impactText = describeImpact(data);
  }

  // A search only reads public metadata and saves its own result file.
  const ok = searching || await showConfirm({
    title,
    summary:
      (activeAction.type === "stage" ? `次の内容で実行します。通信: ${activeAction.spec.network}` : "About to record your decision locally. No network call.") +
      (impactText ? `\n\n${impactText}` : ""),
    command: `${commandLine}\n${summaryLines.join("\n")}`,
    reason,
  });
  if (!ok) return;

  const actor = activeAction.spec?.fields.find((field) => field.remember);
  if (actor && values[actor.name]) localStorage.setItem("clippipe.actor", values[actor.name]);
  let succeeded = false;
  followUp.replaceChildren();
  activeRunId = runId;
  streamResults.replaceChildren();
  stageActionRun.disabled = true;
  stageActionCancel.hidden = false;
  stageActionLog.hidden = false;
  stageActionLog.classList.remove("ok", "fail");
  stageActionLog.textContent = "";
  const startedAt = Date.now();
  const idleLabel = stageActionRun.textContent;
  const showElapsed = () => { stageActionRun.textContent = `実行中… ${clockLabel(Math.floor((Date.now() - startedAt) / 1000))}`; };
  showElapsed();
  const ticker = setInterval(showElapsed, 1000);
  try {
    const result = await invoke();
    if (searching) {
      if (activeAction !== pendingAction) return;
      stageActionLog.hidden = true;
      if (JSON.stringify(values) !== JSON.stringify(collectFormValues())) {
        return showLocalError("検索条件が変わりました。もう一度検索してください。");
      }
      let report;
      try { report = JSON.parse(result.stdout); } catch { /* cancellation or process error */ }
      if (!report?.scopes) return showLocalError(report?.error || result.error || result.stderr || "取得失敗・中断");
      renderStreamResults(report);
      return;
    }
    const lines = [
      `$ ${(result.command || []).join(" ")}`,
      `exit: ${result.code === null || result.code === undefined ? "(not started)" : result.code}`,
    ];
    if (result.error) lines.push(`error: ${result.error}`);
    const verdict = jsonVerdict(result.stdout);
    if (verdict) lines.push(verdict);
    if (result.stdout) lines.push("--- stdout ---", headAndTail(result.stdout, 15, 30));
    if (result.stderr) lines.push("--- stderr ---", tail(result.stderr, 40));
    stageActionLog.textContent = lines.join("\n");
    stageActionLog.classList.add(result.ok ? "ok" : "fail");
    succeeded = result.ok;
    // The command, exit code and verdict sit at the top; show them first.
    stageActionLog.scrollTop = 0;
  } finally {
    clearInterval(ticker);
    stageActionRun.textContent = idleLabel;
    const took = clockLabel(Math.round((Date.now() - startedAt) / 1000));
    activeRunId = null;
    stageActionRun.disabled = false;
    stageActionCancel.hidden = true;
    if (!searching) {
      await Promise.all([loadEpisodeList(), refreshStatus()]);
      if (succeeded && pendingAction.spec) showFollowUp(pendingAction.spec, values);
      followUp.prepend(node("p", `run-result ${succeeded ? "ok" : "fail"}`, succeeded ? `できました（${took}）` : `止まりました（${took}）。理由は下の記録にあります。`));
    }
  }
}

// Impact of an adoption change, printed by the --dry-run preview.
function describeImpact(data) {
  const impact = data.impact || {};
  const version = data.version || {};
  const media = version.media || {};
  const lines = [
    `新しい版 ${version.version_id}（元: ${data.previous_version || "なし"}） 映像 ${media.video?.material_id}・音声 ${media.audio?.material_id}`,
  ];
  lines.push(
    impact.current_output_leaves
      ? `いまの出力 ${impact.current_output_leaves.output_id} は履歴へ移ります（いつでも開けます）。`
      : "入れ替わる出力はありません。",
  );
  if (impact.current_output_after) lines.push(`出力 ${impact.current_output_after.output_id} が、いまの出力に戻ります。`);
  if ((impact.decisions_no_longer_current || []).length) lines.push(`いまの出力の判定ではなくなるもの: ${impact.decisions_no_longer_current.join("、")}`);
  if (impact.publish_draft_leaves) lines.push("投稿の下書きは前の出力を指します。投稿の前に作り直してください。");
  if ((impact.uses_to_recheck || []).length) lines.push(`確かめ直す区間: ${impact.uses_to_recheck.join("、")}`);
  return lines.join("\n");
}

// One-line summary for CLIs that print a JSON object with a `ready` or `state`
// verdict (upload-youtube --dry-run, record-decision, validate-*).
function jsonVerdict(stdout) {
  let data;
  try {
    data = JSON.parse(stdout || "");
  } catch (_error) {
    return "";
  }
  if (!data || typeof data !== "object") return "";
  if (typeof data.ready === "boolean") {
    const blockers = Array.isArray(data.blockers) && data.blockers.length > 0 ? data.blockers.join("; ") : "none";
    return `ready: ${data.ready} · blockers: ${blockers}`;
  }
  if (typeof data.state === "string") return `state: ${data.state}`;
  return "";
}

function showLocalError(message) {
  stageActionLog.hidden = false;
  stageActionLog.classList.remove("ok");
  stageActionLog.classList.add("fail");
  stageActionLog.textContent = message;
}

stageActionRun.addEventListener("click", runActiveAction);
stageActionCancel.addEventListener("click", async () => {
  if (activeRunId) await window.clipPipe.cancelAction(activeRunId);
});
function closeActionPanel() {
  if (activeRunId) return;
  stageActionPanel.classList.add("hidden");
  activeAction = null;
}
document.querySelector("#stage-action-close").addEventListener("click", closeActionPanel);
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && confirmModal.classList.contains("hidden")) closeActionPanel();
});
stageActionForm.addEventListener("submit", (event) => {
  event.preventDefault();
  runActiveAction();
});
document.querySelector("#pack-build").addEventListener("click", () => {
  const spec = (state.actionSpecs || []).find((s) => s.id === "build-episode-pack");
  if (spec) openStageAction(spec);
});

function renderReviewSurface(operator) {
  const el = document.querySelector("#review-surface");
  if (!operator || !operator.surface_present) {
    el.textContent = "Review surface: none under review/ (cut review reports appear here once generated).";
    return;
  }
  const missing = (operator.missing_review_artifacts || []).length;
  const others = (operator.surfaces || []).length - 1;
  el.textContent =
    `Review surface: ${operator.review_surface_path || operator.review_surface} · ${operator.reviewability}` +
    (missing ? ` · ${missing} missing` : "") +
    (others > 0 ? ` · ${others} other surface(s)` : "");
}

function renderPackAndDecisions(status) {
  renderReviewSurface(status.operator_review);
  const pack = status.episode_pack || { state: "missing" };
  const badge = document.querySelector("#pack-state");
  badge.textContent = pack.state || "missing";
  badge.className = `badge ${({ current: "ok", stale: "manual", invalid: "blocked" })[pack.state] || "missing"}`;
  const done = pack.completeness || {};
  const changes = (pack.changes || []).map((c) => `${c.slot} ${c.change}`).join("; ");
  document.querySelector("#pack-detail").textContent =
    pack.state === "missing"
      ? "No episode_pack.json yet. Build it to link every artifact and decision by SHA-256."
      : `${pack.path} · built ${pack.generated_at || "?"} · linked ${done.linked_count ?? "?"}/${done.slot_count ?? "?"} · north star ${done.north_star_linked ? "linked" : "not linked"}` +
        (changes ? ` · changed since build: ${changes}` : "");
  const list = document.querySelector("#decision-list");
  list.replaceChildren();
  const decisions = status.decisions || [];
  if (decisions.length === 0) {
    const empty = document.createElement("p");
    empty.className = "muted small";
    empty.textContent = "No decision receipts under review/decisions/ yet. Use Record decision on a stage.";
    list.append(empty);
    return;
  }
  decisions.forEach((d) => {
    const row = document.createElement("div");
    row.className = "decision-row";
    const stateBadge = document.createElement("span");
    stateBadge.className = `badge ${({ current: "ok", stale: "manual" })[d.state] || "blocked"}`;
    stateBadge.textContent = d.state;
    const text = document.createElement("span");
    const target = { current_output: " · on current output", history_output: " · on a history output (not carried over)" }[d.target] || "";
    text.textContent = `${d.kind}: ${d.verdict}${d.scope ? ` (${d.scope})` : ""} · ${d.reviewer} · ${d.reviewed_at}${target}`;
    const path = document.createElement("code");
    path.className = "stage-command";
    path.textContent = d.path;
    row.append(stateBadge, text, path);
    list.append(row);
  });
}

function short(sha) {
  return sha ? `${String(sha).slice(0, 10)}…` : "";
}

function selectionLine(label, text, stateWord) {
  const row = document.createElement("div");
  row.className = "detail-row";
  const key = document.createElement("span");
  key.textContent = label;
  const value = document.createElement("strong");
  value.textContent = text;
  row.append(key, value);
  if (stateWord) {
    const badge = document.createElement("span");
    badge.className = `badge ${({ verified: "ok", current: "ok" })[stateWord] || "blocked"}`;
    badge.textContent = { verified: "確認済み", current: "いまの出力", missing: "見つからない", changed: "変わっている" }[stateWord] || stateWord;
    value.append(" ", badge);
  }
  return row;
}

function renderSelection(selection) {
  const sel = selection || { state: "missing" };
  const badge = document.querySelector("#selection-state");
  badge.textContent = sel.current_version_id ? `${sel.current_version_id} · ${sel.state}` : sel.state || "missing";
  badge.className = `badge ${stateClass(sel.state === "unverified" ? "manual_needed" : sel.state)}`;
  document.querySelector("#selection-reason").textContent = sel.reason || "";

  const current = document.querySelector("#selection-current");
  current.replaceChildren();
  const version = sel.current_version;
  if (version) {
    current.append(
      selectionLine(
        "いまの版",
        `${version.version_id}${version.parent ? `（元 ${version.parent}）` : ""}${version.branched_from ? `・${version.branched_from} から分岐` : ""} · ${version.created_by}${version.reason ? ` · ${version.reason}` : ""}`,
      ),
    );
    ["video", "audio"].forEach((role) => {
      const m = version.media?.[role] || {};
      current.append(selectionLine({ video: "映像", audio: "音声" }[role], `${m.material_id} · sha ${short(m.sha256)}`, m.state));
    });
    (version.uses || []).forEach((use) => {
      current.append(selectionLine("使う区間", `${use.use_id} · ${use.source_range ? rangeLabel(use.source_range) : "全体"}${use.recheck ? ` · 要確認（${use.recheck}）` : ""}`));
    });
    const out = sel.current_output;
    current.append(
      out
        ? selectionLine("いまの出力", `${out.output_id} · ${out.path} · sha ${short(out.sha256)}`, "current")
        : selectionLine("いまの出力", "この版の出力はまだありません"),
    );
    const review = sel.current_review_target;
    current.append(
      selectionLine(
        "判定の対象",
        review ? `${review.review_id} · 題名 ${review.title_version || "未設定"} · 画像 ${review.image_version || "未設定"}` : "なし（いまの出力が要ります）",
      ),
    );
  }
  document.querySelector("#selection-render").disabled = !version;

  const unadopted = document.querySelector("#selection-unadopted");
  unadopted.replaceChildren();
  const candidates = sel.unadopted_materials || [];
  const unbound = sel.unbound_outputs || [];
  if (candidates.length || unbound.length) {
    const head = document.createElement("h4");
    head.textContent = "採用していない素材・版と結びつかない動画";
    unadopted.append(head);
    candidates.forEach((m) => {
      unadopted.append(selectionLine({ source_video: "映像", source_audio: "音声" }[m.kind] || m.kind, `${m.material_id} · ${m.path}`));
    });
    unbound.forEach((path) => unadopted.append(selectionLine("結びつかない動画", path)));
  }

  const history = document.querySelector("#selection-history");
  history.replaceChildren();
  const versions = sel.history?.versions || [];
  const outputs = sel.history?.outputs || [];
  renderPlayback([sel.current_output, ...outputs].filter(Boolean));
  const interrupted = sel.interrupted || [];
  if (versions.length || outputs.length || interrupted.length) {
    const head = document.createElement("h4");
    head.textContent = "履歴";
    history.append(head);
  }
  versions.forEach((v) => {
    const row = selectionLine(
      "版",
      `${v.version_id} · 映像 ${v.media.video.material_id} · 音声 ${v.media.audio.material_id} · ${v.created_by}${v.reason ? ` · ${v.reason}` : ""}`,
    );
    const button = document.createElement("button");
    button.type = "button";
    button.className = "btn-small";
    button.textContent = "この版に戻す…";
    button.addEventListener("click", () => {
      const spec = (state.actionSpecs || []).find((s) => s.id === "reselect-episode-version");
      if (spec) openStageAction(spec, { reselectVersionId: v.version_id });
    });
    row.querySelector("strong").append(" ", button);
    history.append(row);
  });
  outputs.forEach((o) => {
    history.append(selectionLine("出力", `${o.output_id} · ${o.path} · ${o.selection_version} から`));
  });
  interrupted.forEach((path) => history.append(selectionLine("途中で止まった出力", path)));
}

document.querySelector("#selection-adopt").addEventListener("click", () => {
  const spec = (state.actionSpecs || []).find((s) => s.id === "adopt-episode-media");
  if (!spec) return;
  const candidates = state.status?.selection?.unadopted_materials || [];
  const pick = (kind) => candidates.filter((m) => m.kind === kind).map((m) => m.material_id);
  const overrides = {};
  // Prefill only when exactly one candidate of a kind is waiting; otherwise the
  // editor types the id shown in the list.
  if (pick("source_video").length === 1) overrides.adoptVideoId = pick("source_video")[0];
  if (pick("source_audio").length === 1) overrides.adoptAudioId = pick("source_audio")[0];
  openStageAction(spec, overrides);
});

document.querySelector("#selection-render").addEventListener("click", () => {
  const spec = (state.actionSpecs || []).find((s) => s.id === "render-selected-output");
  if (spec) openStageAction(spec);
});

let playbackRequest = 0;
let playbackNote;

async function showEpisodeVideo(clip, comparison) {
  const request = ++playbackRequest;
  if (playbackNote) playbackNote.textContent = "";
  playbackNote = comparison?.note;
  const video = document.querySelector("#output-video");
  const error = document.querySelector("#output-error");
  video.pause();
  video.removeAttribute("src");
  video.load();
  error.hidden = true;
  if (!clip) return;
  try {
    if (comparison) {
      const { dir, gap, review, note, label } = comparison;
      note.textContent = "素材・字幕と出力を確認中…";
      const response = await window.clipPipe.statusEpisode(dir);
      if (request !== playbackRequest) return;
      const latest = response.status?.selection?.join_reviews?.[gap.gap_id];
      if (!response.ok || JSON.stringify(latest) !== JSON.stringify(review)) {
        note.textContent = latest?.reason || "比較対象が変わったか確認できません。「読み直す」で更新してください。";
        return;
      }
      note.textContent = `${label} · ${clockLabel(clip.range[1])} で自動停止`;
    }
    const url = await window.clipPipe.outputUrl(clip.path);
    if (request !== playbackRequest) return;
    // Chromium's temporal media fragment also stops playback in a background window.
    video.src = clip.range ? `${url}#t=${clip.range.join(",")}` : url;
    if (clip.range) {
      await video.play();
      // The native fragment end can lag by one timeupdate interval.
      const stopAtEnd = () => {
        if (request !== playbackRequest || video.paused) return;
        const remaining = clip.range[1] - video.currentTime;
        if (remaining <= 0) video.pause();
        else setTimeout(stopAtEnd, Math.min(100, remaining * 1000 / video.playbackRate));
      };
      stopAtEnd();
    }
  } catch {
    if (request === playbackRequest) {
      error.hidden = false;
      if (comparison) comparison.note.textContent = "比較対象を確認または再生できません。";
    }
  }
}

function renderPlayback(outputs) {
  const choice = document.querySelector("#output-choice");
  const video = document.querySelector("#output-video");
  const error = document.querySelector("#output-error");
  document.querySelector("#selection-playback").hidden = !outputs.length;
  choice.replaceChildren(...outputs.map((o) => new Option(
    `${o.selection_version} · ${o.output_id} · ${o.why_not_current ? "前の出力" : "いまの出力"}`, o.path,
  )));
  choice.onchange = () => { playbackCaption(""); showEpisodeVideo(choice.value && { path: choice.value }); };
  video.onerror = () => { error.hidden = false; };
  choice.onchange();
}

function addIntervalAction(row, label, defaults) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "btn-small";
  button.textContent = label;
  button.onclick = () => {
    const spec = state.actionSpecs.find((s) => s.id === "edit-episode-uses");
    openStageAction(spec);
    for (const [key, value] of Object.entries(defaults)) {
      stageActionForm.querySelector(`[data-field="${key}"]`).value = value;
    }
  };
  row.querySelector("strong").append(button);
}

function clockLabel(seconds) {
  if (typeof seconds !== "number" || !Number.isFinite(seconds)) return "?";
  seconds = Math.round(seconds * 10) / 10;
  const whole = Math.floor(seconds);
  const m = Math.floor(whole / 60);
  const s = String(whole % 60).padStart(2, "0");
  const frac = (seconds - whole).toFixed(1).slice(1);
  return `${m}:${s}${frac === ".0" ? "" : frac}`;
}

function rangeLabel(range) {
  return Array.isArray(range) && range.length === 2 ? `${clockLabel(range[0])}–${clockLabel(range[1])}` : "whole range";
}

function renderJoin(gap, review) {
  const card = document.createElement("section");
  card.className = "join-review";
  const heading = selectionLine(`切れ目 ${gap.gap_id}\n${(gap.between || []).join(" → ")}`, `${rangeLabel(gap.source_range)} · ${gap.reason || "理由は未記録"}`);
  addIntervalAction(heading, "区間を戻す…", { op: "restore-gap", gap_id: gap.gap_id, use_id: "" });
  card.append(heading);
  for (const [kind, label] of [["excluded", "消える字幕"], ["partially_excluded", "表示が短くなる字幕"]]) {
    const lines = (gap.cues || []).filter((cue) => cue.state === kind).map((cue) => `${cue.id}　${cue.text}`);
    card.append(selectionLine(label, lines.join("\n") || "なし"));
  }
  const note = document.createElement("div");
  note.className = "small muted";
  note.setAttribute("role", "status");
  if (!review?.before || !review.after) {
    note.textContent = review?.reason || "比較できる出力がありません。";
  } else {
    const dir = stripPairedQuotes(episodeDirInput.value.trim());
    for (const [key, label] of [["before", "切る前"], ["after", "切った後"]]) {
      const clip = review[key];
      const button = document.createElement("button");
      button.type = "button";
      button.className = "btn-small";
      button.textContent = `▶ ${label}　${rangeLabel(clip.range)}`;
      button.onclick = () => {
        const choice = document.querySelector("#output-choice");
        choice.value = clip.path;
        showEpisodeVideo(clip, { dir, gap, review, note, label });
      };
      card.append(button);
    }
  }
  card.append(note);
  return card;
}

function renderUseTimeline(timeline) {
  const box = document.querySelector("#selection-timeline");
  box.replaceChildren();
  const tl = timeline || { state: "missing" };
  // Nothing to edit before media is adopted; the next step says what to do.
  box.closest(".panel").hidden = !state.status?.selection?.current_version_id;
  const head = document.createElement("h4");
  head.textContent = `使う区間と切れ目（${tl.current_version_id || "版なし"}）`;
  box.append(head);
  if (tl.state !== "ok") {
    box.append(selectionLine("状態", tl.reason || tl.state));
    return;
  }
  (tl.uses || []).forEach((u) => {
    box.append(
      selectionLine(
        u.use_id,
        `素材 ${clockLabel(u.source_start)}–${clockLabel(u.source_end)} → 出力 ${clockLabel(u.output_start)}–${clockLabel(u.output_end)}（長さ ${clockLabel(u.length)}）`,
      ),
    );
    addIntervalAction(box.lastElementChild, "間を切る…", { op: "cut-gap", use_id: u.use_id });
  });
  if (tl.excluded?.length) {
    box.append(selectionLine("切れ目の前後3秒", "切った区間は無音とは限りません。字幕の変化は表示時間についての情報です。"));
    const selection = state.status?.selection;
    for (const gap of tl.excluded) {
      box.append(renderJoin(gap, selection?.current_version_id === tl.current_version_id && selection.join_reviews?.[gap.gap_id]));
    }
  }
  if (typeof tl.output_duration === "number") box.append(selectionLine("出力の長さ", clockLabel(tl.output_duration)));
  const subs = tl.subtitles;
  if (!subs) {
    box.append(selectionLine("字幕", "まだありません"));
    return;
  }
  const counts = subs.state_counts || {};
  box.append(
    selectionLine(
      "字幕",
      `そのまま ${counts.whole || 0}・一部が外れる ${counts.partially_excluded || 0}・外れる ${counts.excluded || 0}・重なり ${subs.output_overlap_count || 0}・長さなし ${subs.zero_length_count || 0}`,
    ),
  );
  (subs.partially_excluded || []).forEach((c) => {
    box.append(selectionLine("一部が外れる字幕", `${c.subtitle_id} · ${rangeLabel(c.source_range)} · 切れ目 ${(c.gaps || []).join(", ")}`));
  });
  (subs.boundary_listen || []).forEach((b) => {
    box.append(selectionLine("耳で確かめる切れ目", `出力 ${clockLabel(b.output_time)}・${b.after_use_id} の後 · ${(b.subtitle_ids || []).join(", ")}`));
  });
}

function renderEpisode(status) {
  renderEditorFlow(status);
  renderSelection(status.selection);
  renderUseTimeline(status.use_timeline);
  renderPipeline(status.pipeline);
  renderPackAndDecisions(status);
  const grid = document.querySelector("#status-grid");
  grid.replaceChildren(
    statusCard("Rights", status.rights.state, status.artifacts.rights_manifest.path),
    statusCard("Materials", status.materials.state, status.artifacts.material_ledger.path),
    statusCard("Editing", status.editing?.state || "missing", status.artifacts.edit_pack?.path),
    statusCard("Thumbnail", status.thumbnail.state, status.artifacts.thumbnail_patch_input.path),
    statusCard("Bridge", status.settings.bridge_config.ready ? "ready" : "missing", status.settings.bridge_config.path),
  );

  const action = status.next_action || {};
  document.querySelector("#next-owner").textContent = action.owner || "unknown";
  document.querySelector("#next-owner").className = `badge ${stateClass(action.owner)}`;
  document.querySelector("#next-action").textContent = action.action || "No action";
  document.querySelector("#next-reason").textContent = action.reason || "";
}

function statusCard(label, cardState, path) {
  const article = document.createElement("article");
  article.className = "status-card";
  const top = document.createElement("div");
  top.className = "card-top";
  const h3 = document.createElement("h3");
  h3.textContent = label;
  const badge = document.createElement("span");
  badge.className = `badge ${stateClass(cardState)}`;
  badge.textContent = cardState || "unknown";
  top.append(h3, badge);
  const p = document.createElement("p");
  p.textContent = path || "";
  article.append(top, p);
  return article;
}

function renderRights(rights) {
  document.querySelector("#rights-state").textContent = rights.state || "unknown";
  document.querySelector("#rights-state").className = `badge ${stateClass(rights.state)}`;
  const rows = [
    ["compliance_status", rights.compliance_status || "(none)"],
    ["schema_issues", (rights.schema_issues || []).length],
    ["review_notes", (rights.review_notes || []).length],
  ];
  renderDetails("#rights-content", rows, [...(rights.schema_issues || []), ...(rights.review_notes || [])]);
}

function renderMaterials(materials) {
  document.querySelector("#materials-state").textContent = materials.state || "unknown";
  document.querySelector("#materials-state").className = `badge ${stateClass(materials.state)}`;
  const rows = [
    ["materials_count", materials.materials_count ?? 0],
    ["audit_issues_count", materials.audit_issues_count ?? 0],
  ];
  renderDetails("#materials-content", rows, materials.audit_issues || []);
}

function renderThumbnail(thumbnail) {
  document.querySelector("#thumbnail-state").textContent = thumbnail.state || "unknown";
  document.querySelector("#thumbnail-state").className = `badge ${stateClass(thumbnail.state)}`;
  const rows = [
    ["slots_count", thumbnail.slots_count ?? 0],
    ["input_schema_issues", (thumbnail.input_schema_issues || []).length],
    ["result_errors", (thumbnail.result_errors || []).length],
  ];
  renderDetails("#thumbnail-content", rows, thumbnail.input_schema_issues || []);
}

function renderSettings(settings) {
  const bridge = settings.bridge_config || {};
  document.querySelector("#settings-state").textContent = bridge.ready ? "ready" : "missing";
  document.querySelector("#settings-state").className = `badge ${stateClass(bridge.ready ? "ready" : "missing")}`;
  renderDetails("#settings-content", [
    ["path", bridge.path || ""],
    ["exists", bridge.exists ? "yes" : "no"],
    ["ready", bridge.ready ? "yes" : "no"],
    ["message", bridge.message || ""],
  ]);
}

function renderPreview(preview) {
  const stateBadge = document.querySelector("#preview-state");
  if (!stateBadge) return;
  const previewState = preview?.state || "missing";
  stateBadge.textContent = previewState;
  stateBadge.className = `badge ${stateClass(previewState)}`;

  if (!preview?.ok) {
    renderDetails(
      "#preview-summary",
      previewReadbackRows(preview, [["state", previewState], ["error", preview?.error || "preview pack read failed"]]),
      preview?.validationIssues || [],
    );
    renderWarningList([preview?.error || "preview pack read failed"]);
    renderArtifactLinks([]);
    return;
  }

  const manifest = preview.manifest || {};
  const contextCounts = manifest.cuts?.context_counts || {};
  const rows = previewReadbackRows(preview, [
    ["manifest", relativePath(preview.manifestPath || "")],
    ["validation_issues", (preview.validationIssues || []).length],
    ["episode_id", manifest.episode_id || "(missing)"],
    ["input_kind", manifest.input?.kind || "(missing)"],
    ["input_path", manifest.input?.path || "(missing)"],
    ["material_id", manifest.material?.material_id || "(missing)"],
    ["transcript_source", manifest.transcript?.source || "(missing)"],
    ["not_for_acceptance", manifest.transcript?.not_for_acceptance === true ? "yes" : "no"],
    ["transcript_segments", manifest.transcript?.segment_count ?? 0],
    ["cut_candidate_count", manifest.cuts?.candidate_count ?? 0],
    [
      "context_status",
      `passed=${contextCounts.passed ?? 0}, needs_review=${contextCounts.needs_review ?? 0}, failed=${contextCounts.failed ?? 0}, not_checked=${contextCounts.not_checked ?? 0}`,
    ],
    ["subtitle_count", manifest.subtitles?.subtitle_count ?? 0],
    ["report", manifest.report?.path || "(missing)"],
  ]);
  renderDetails("#preview-summary", rows, (preview.validationIssues || []).map((message) => ({ code: "SCHEMA", field: "preview_manifest", message })));
  renderWarningList(previewWarnings(preview));
  renderArtifactLinks(preview.artifacts || []);
}

function previewReadbackRows(preview, rows) {
  const out = [...rows];
  if (preview?.repoRoot) out.push(["repoRoot", relativePath(preview.repoRoot)]);
  if (preview?.selectedPath) out.push(["selectedPath", relativePath(preview.selectedPath)]);
  if (preview?.relativePath) out.push(["relativePath", preview.relativePath]);
  if (preview?.expectedManifestPath) out.push(["expected_manifest", relativePath(preview.expectedManifestPath)]);
  (preview?.candidateManifests || []).slice(0, 5).forEach((candidate, index) => {
    out.push([`candidate_manifest_${index + 1}`, candidate.relativePath || relativePath(candidate.path)]);
  });
  return out;
}

function previewWarnings(preview) {
  const warnings = new Set();
  (preview.validationIssues || []).forEach((issue) => warnings.add(`Schema issue: ${issue}`));
  (preview.warnings || []).forEach((warning) => warnings.add(String(warning)));
  if (preview.expectedManifestPath && preview.state === "missing") {
    warnings.add(`Expected preview_manifest.json at ${relativePath(preview.expectedManifestPath)}.`);
  }
  if (preview.error) {
    warnings.add(preview.error);
  }
  if (preview.manifest?.transcript?.not_for_acceptance === true) {
    warnings.add("Transcript is visible for review flow only and is not acceptance material.");
  }
  if ((preview.manifest?.warnings || []).some((warning) => String(warning).toLowerCase().includes("rights"))) {
    warnings.add("Rights status is displayed as readback only; it is not a hard gate here.");
  }
  if (warnings.size === 0 && preview.state === "ready") {
    warnings.add("No blocking preview pack issues were found.");
  }
  return Array.from(warnings);
}

function renderWarningList(warnings) {
  const container = document.querySelector("#preview-warnings");
  container.replaceChildren();
  warnings.forEach((warning) => {
    const row = document.createElement("div");
    row.className = "warning-item";
    row.textContent = warning;
    container.append(row);
  });
}

function renderArtifactLinks(artifacts) {
  const container = document.querySelector("#preview-artifacts");
  container.replaceChildren();
  if (artifacts.length === 0) {
    const empty = document.createElement("p");
    empty.className = "muted small";
    empty.textContent = "No preview artifacts are available.";
    container.append(empty);
    return;
  }
  artifacts.forEach((artifact) => {
    const row = document.createElement("div");
    row.className = "artifact-row";

    const label = document.createElement("span");
    label.textContent = artifact.label;

    const link = document.createElement("a");
    link.href = artifact.url || "#";
    link.target = "_blank";
    link.rel = "noreferrer";
    link.textContent = artifact.path || artifact.fullPath || "(missing path)";

    const badge = document.createElement("span");
    badge.className = `badge ${artifact.exists ? "ok" : "missing"}`;
    badge.textContent = artifact.exists ? "exists" : "missing";

    row.append(label, link, badge);
    container.append(row);
  });
}

function relativePath(fullPath) {
  const value = String(fullPath || "");
  return value.replace(/\\/g, "/");
}

function stripPairedQuotes(value) {
  const raw = String(value || "").trim();
  if (raw.length >= 2) {
    const first = raw[0];
    const last = raw[raw.length - 1];
    if ((first === '"' && last === '"') || (first === "'" && last === "'")) {
      return raw.slice(1, -1).trim();
    }
  }
  return raw;
}

function renderDetails(selector, rows, issues = []) {
  const container = document.querySelector(selector);
  container.replaceChildren();
  rows.forEach(([key, value]) => {
    const row = document.createElement("div");
    row.className = "detail-row";
    const k = document.createElement("span");
    k.textContent = key;
    const v = document.createElement("strong");
    v.textContent = String(value);
    row.append(k, v);
    container.append(row);
  });
  issues.slice(0, 6).forEach((issue) => {
    const row = document.createElement("div");
    row.className = "issue-row";
    if (typeof issue === "string") {
      row.textContent = issue;
    } else {
      row.textContent = `${issue.code || "ISSUE"} @ ${issue.field || "?"}: ${issue.message || ""}`;
    }
    container.append(row);
  });
}

function stateClass(value) {
  if (["ready", "done", "passed", "assistant"].includes(value)) return "ok";
  if (["manual_needed", "user"].includes(value)) return "manual";
  if (["blocked", "failed", "both"].includes(value)) return "blocked";
  return "missing";
}

function activeFeedbackGroup() {
  return state.currentTab === "preview" ? "preview" : "status";
}

function renderFeedbackPanel() {
  const group = activeFeedbackGroup();
  const loadingMessage = group === "preview" ? "Loading preview pack..." : "Loading episode status...";
  const message = state.loading[group] ? loadingMessage : state.errors[group];
  errorPanel.classList.toggle("loading", Boolean(state.loading[group]));
  if (!message) {
    errorPanel.textContent = "";
    errorPanel.classList.add("hidden");
    return;
  }
  errorPanel.textContent = message;
  errorPanel.classList.remove("hidden");
}

// ---------- Phase 2 (SH-03b) — actions ----------

const actionForms = {
  "set-compliance": document.querySelector('[data-action-form="set-compliance"]'),
  "register-material": document.querySelector('[data-action-form="register-material"]'),
  "patch-thumbnail": document.querySelector('[data-action-form="patch-thumbnail"]'),
  "init-edit-pack": document.querySelector('[data-action-form="init-edit-pack"]'),
  "validate-edit-pack": document.querySelector('[data-action-form="validate-edit-pack"]'),
  "add-cut-candidate": document.querySelector('[data-action-form="add-cut-candidate"]'),
};

const actionResults = {
  "set-compliance": document.querySelector('[data-action-result="set-compliance"]'),
  "register-material": document.querySelector('[data-action-result="register-material"]'),
  "patch-thumbnail": document.querySelector('[data-action-result="patch-thumbnail"]'),
  "init-edit-pack": document.querySelector('[data-action-result="init-edit-pack"]'),
  "validate-edit-pack": document.querySelector('[data-action-result="validate-edit-pack"]'),
  "add-cut-candidate": document.querySelector('[data-action-result="add-cut-candidate"]'),
};

function fieldValue(formEl, name) {
  const el = formEl.querySelector(`[data-field="${name}"]`);
  if (!el) return "";
  return (el.value || "").trim();
}

function setFieldValue(formEl, name, value) {
  const el = formEl.querySelector(`[data-field="${name}"]`);
  if (!el) return;
  if (!el.value || el.dataset.derived === "true") {
    el.value = value;
    el.dataset.derived = "true";
  }
}

function prefillActionForms(status) {
  const epDir = (episodeDirInput.value || "samples/episode_example").trim();
  // CLI convention: episode_id == dir basename. Prefer the basename so init-edit-pack
  // (which writes to <root>/<episode_id>/) lands inside epDir rather than next to it.
  const dirBase = epDir.split(/[\\/]/).pop() || "";
  const epId = dirBase || status.episode_id || "";
  const epRoot = epDir.split(/[\\/]/).slice(0, -1).join("/") || ".";
  const rightsPath = status.artifacts?.rights_manifest?.path || `${epDir}/rights_manifest.json`;
  const editPackPath = status.artifacts?.edit_pack?.path || `${epDir}/edit_pack.json`;
  const thumbInputPath =
    status.artifacts?.thumbnail_patch_input?.path || `${epDir}/thumbnail_patch_input.json`;
  const thumbResultPath = `${epDir}/thumbnail_patch_result.json`;

  if (actionForms["set-compliance"]) {
    setFieldValue(actionForms["set-compliance"], "rights_manifest", rightsPath);
  }
  if (actionForms["register-material"]) {
    setFieldValue(actionForms["register-material"], "episode_id", epId);
  }
  if (actionForms["patch-thumbnail"]) {
    setFieldValue(actionForms["patch-thumbnail"], "input", thumbInputPath);
    setFieldValue(actionForms["patch-thumbnail"], "output_result", thumbResultPath);
  }
  if (actionForms["init-edit-pack"]) {
    setFieldValue(actionForms["init-edit-pack"], "episode_id", epId);
    setFieldValue(actionForms["init-edit-pack"], "root", epRoot);
  }
  if (actionForms["validate-edit-pack"]) {
    setFieldValue(actionForms["validate-edit-pack"], "edit_pack", editPackPath);
  }
  if (actionForms["add-cut-candidate"]) {
    setFieldValue(actionForms["add-cut-candidate"], "edit_pack", editPackPath);
  }
}

// ---------- confirm modal ----------

const confirmModal = document.querySelector("#confirm-modal");
const confirmTitle = document.querySelector("#confirm-title");
const confirmSummary = document.querySelector("#confirm-summary");
const confirmCommand = document.querySelector("#confirm-command");
const confirmReason = document.querySelector("#confirm-reason");
const confirmCancel = document.querySelector("#confirm-cancel");
const confirmOk = document.querySelector("#confirm-ok");

function showConfirm({ title, summary, command, reason }) {
  const opener = document.activeElement;
  return new Promise((resolve) => {
    confirmTitle.textContent = title;
    confirmSummary.textContent = summary;
    confirmCommand.textContent = command;
    confirmReason.textContent = reason || "";
    confirmModal.classList.remove("hidden");

    function cleanup(result) {
      confirmModal.classList.add("hidden");
      confirmCancel.removeEventListener("click", onCancel);
      confirmOk.removeEventListener("click", onOk);
      document.removeEventListener("keydown", onKey, true);
      if (opener?.isConnected) opener.focus();
      resolve(result);
    }
    function onCancel() { cleanup(false); }
    function onOk() { cleanup(true); }
    // Enter belongs to the focused button, so Enter on Cancel never confirms.
    function onKey(e) {
      if (e.key !== "Escape") return;
      e.stopImmediatePropagation();
      cleanup(false);
    }
    confirmCancel.addEventListener("click", onCancel);
    confirmOk.addEventListener("click", onOk);
    document.addEventListener("keydown", onKey, true);
    confirmOk.focus();
  });
}

// ---------- result rendering ----------

function renderActionResult(actionKey, result) {
  const pre = actionResults[actionKey];
  if (!pre) return;
  pre.hidden = false;
  pre.classList.remove("ok", "fail");
  pre.classList.add(result.ok ? "ok" : "fail");
  const cmd = (result.command || []).join(" ") || "(command not built)";
  const lines = [
    `$ ${cmd}`,
    `exit: ${result.code === null || result.code === undefined ? "(spawn error)" : result.code}`,
  ];
  if (result.error) lines.push(`error: ${result.error}`);
  if (result.stdout) {
    lines.push("--- stdout ---");
    lines.push(tail(result.stdout, 30));
  }
  if (result.stderr) {
    lines.push("--- stderr ---");
    lines.push(tail(result.stderr, 30));
  }
  pre.textContent = lines.join("\n");
}

// Keeps the first and last lines of long output: JSON results (e.g. a dry-run's
// "ready" / "blockers") put the verdict at the top, logs put it at the bottom.
function headAndTail(text, headLines, tailLines) {
  const arr = (text || "").split(/\r?\n/);
  if (arr.length <= headLines + tailLines + 1) return arr.join("\n");
  const omitted = arr.length - headLines - tailLines;
  return [...arr.slice(0, headLines), `…(${omitted} lines omitted)`, ...arr.slice(arr.length - tailLines)].join("\n");
}

function tail(text, maxLines) {
  const arr = (text || "").split(/\r?\n/);
  if (arr.length <= maxLines) return arr.join("\n");
  return ["…(truncated)", ...arr.slice(arr.length - maxLines)].join("\n");
}

// ---------- action submit handlers ----------

const actionMeta = {
  "set-compliance": {
    title: "Run set-compliance",
    reason:
      "set-compliance records rights/compliance status for readback. It does not gate downstream local processing.",
    buildPayload(formEl) {
      return {
        rights_manifest: fieldValue(formEl, "rights_manifest"),
        status: fieldValue(formEl, "status"),
        checked_by: fieldValue(formEl, "checked_by"),
      };
    },
    invoke: (payload) => window.clipPipe.setCompliance(payload),
  },
  "register-material": {
    title: "Run register-material",
    reason:
      "register-material adds an entry to material_ledger.json. Sidecar is validated; hash must match; transparent_png subkind requires PNG color_type 4 or 6.",
    buildPayload(formEl) {
      const usesRaw = fieldValue(formEl, "intended_uses");
      return {
        episode_id: fieldValue(formEl, "episode_id"),
        kind: fieldValue(formEl, "kind"),
        subkind: fieldValue(formEl, "subkind"),
        file: fieldValue(formEl, "file"),
        sidecar: fieldValue(formEl, "sidecar"),
        registered_by: fieldValue(formEl, "registered_by"),
        material_id: fieldValue(formEl, "material_id"),
        intended_uses: usesRaw
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
      };
    },
    invoke: (payload) => window.clipPipe.registerMaterial(payload),
  },
  "patch-thumbnail": {
    title: "Run patch-thumbnail",
    reason:
      "patch-thumbnail reads rights/material records, audits slots, patches the template, and writes readback.",
    buildPayload(formEl) {
      return {
        input: fieldValue(formEl, "input"),
        output_result: fieldValue(formEl, "output_result"),
      };
    },
    invoke: (payload) => window.clipPipe.patchThumbnail(payload),
  },
  "init-edit-pack": {
    title: "Run init-edit-pack",
    reason:
      "init-edit-pack writes <root>/<episode_id>/edit_pack.json skeleton. Manual; auto cut detection (ED-02) is not in MVP.",
    buildPayload(formEl) {
      return {
        episode_id: fieldValue(formEl, "episode_id"),
        root: fieldValue(formEl, "root"),
        force: formEl.querySelector('[data-field="force"]').checked,
      };
    },
    invoke: (payload) => window.clipPipe.initEditPack(payload),
  },
  "validate-edit-pack": {
    title: "Run validate-edit-pack",
    reason:
      "validate-edit-pack is read-only schema check. exit 1 means schema/range/reference issues that block downstream Editing work.",
    buildPayload(formEl) {
      return { edit_pack: fieldValue(formEl, "edit_pack") };
    },
    invoke: (payload) => window.clipPipe.validateEditPack(payload),
  },
  "add-cut-candidate": {
    title: "Run add-cut-candidate",
    reason:
      "add-cut-candidate appends one cut to edit_pack.json. context_status is recorded but not auto-checked here (manual judgement).",
    buildPayload(formEl) {
      return {
        edit_pack: fieldValue(formEl, "edit_pack"),
        start_seconds: fieldValue(formEl, "start_seconds"),
        end_seconds: fieldValue(formEl, "end_seconds"),
        cut_id: fieldValue(formEl, "cut_id"),
        source: fieldValue(formEl, "source"),
        reason: fieldValue(formEl, "reason"),
        confidence: fieldValue(formEl, "confidence"),
        context_status: fieldValue(formEl, "context_status"),
        select: formEl.querySelector('[data-field="select"]').checked,
      };
    },
    invoke: (payload) => window.clipPipe.addCutCandidate(payload),
  },
};

function summarisePayload(payload) {
  return Object.entries(payload)
    .filter(([, v]) => v !== "" && v !== undefined && v !== null && v !== false && !(Array.isArray(v) && v.length === 0))
    .map(([k, v]) => `  ${k} = ${Array.isArray(v) ? v.join(",") : v}`)
    .join("\n");
}

const optionalFieldsByAction = {
  "set-compliance": new Set(),
  "register-material": new Set(["subkind", "material_id"]),
  "patch-thumbnail": new Set(),
  "init-edit-pack": new Set(["root", "force"]),
  "validate-edit-pack": new Set(),
  "add-cut-candidate": new Set([
    "cut_id",
    "source",
    "reason",
    "confidence",
    "context_status",
    "select",
  ]),
};

Object.entries(actionForms).forEach(([key, formEl]) => {
  if (!formEl) return;
  formEl.addEventListener("submit", async (event) => {
    event.preventDefault();
    const meta = actionMeta[key];
    const payload = meta.buildPayload(formEl);

    // basic local validation
    const missing = Object.entries(payload).filter(([, v]) => {
      if (Array.isArray(v)) return v.length === 0;
      if (typeof v === "boolean") return false;
      return v === "" || v === undefined || v === null;
    });
    const optional = optionalFieldsByAction[key] || new Set();
    const trulyMissing = missing
      .map(([k]) => k)
      .filter((k) => !optional.has(k));
    if (trulyMissing.length > 0) {
      const pre = actionResults[key];
      pre.hidden = false;
      pre.classList.remove("ok");
      pre.classList.add("fail");
      pre.textContent = `missing required fields: ${trulyMissing.join(", ")}`;
      return;
    }

    const ok = await showConfirm({
      title: meta.title,
      summary: "About to run the following CLI in the repo. This is a local action only; no network calls.",
      command: `python -m src.cli.main ${key}\n${summarisePayload(payload)}`,
      reason: meta.reason,
    });
    if (!ok) return;

    const submit = formEl.querySelector("button[type=submit]");
    submit.disabled = true;
    const original = submit.textContent;
    submit.textContent = "Running…";
    try {
      const result = await meta.invoke(payload);
      renderActionResult(key, result);
      await Promise.all([loadEpisodeList(), refreshStatus()]);
    } finally {
      submit.disabled = false;
      submit.textContent = original;
    }
  });
});

loadWorkspace();
loadEpisodeList();
loadActionSpecs();
refreshStatus();
