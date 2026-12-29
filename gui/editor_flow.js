// Episode tab, editor side: steps and next move, edit plan, viewing pages, and
// handing one action's result to the next. Facts come from status.editor_flow
// (src/pipeline/editor_flow.py); this file decides nothing about the episode.
// Loaded before renderer.js and sharing its scope: its state and helpers are only used inside functions.

const ROLE_LABELS = { setup: "発端", reaction: "反応", reply: "返し", afterglow: "余韻" };
const PLAN_STATES = {
  ready: ["未採用", "manual"],
  applied: ["採用済み", "ok"],
  stale: ["古い案", "missing"],
  empty: ["場面なし", "missing"],
  invalid: ["読めません", "blocked"],
};
const followUp = document.querySelector("#follow-up");

function node(tag, className, text) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text !== undefined) el.textContent = text;
  return el;
}

function flowButton(label, className, onClick) {
  const button = node("button", className, label);
  button.type = "button";
  button.addEventListener("click", onClick);
  return button;
}

function openAction(id, preset = {}, overrides = {}) {
  if (activeRunId) return;
  const spec = state.actionSpecs.find((item) => item.id === id);
  if (spec) openStageAction(spec, overrides, preset);
}

function materialChoices(kind) {
  const selection = state.status?.selection || {};
  const adopted = selection.current_version?.media?.[kind === "source_video" ? "video" : "audio"]?.material_id;
  const waiting = (selection.unadopted_materials || []).filter((m) => m.kind === kind).map((m) => m.material_id);
  return [...waiting, adopted].filter(Boolean);
}

// One entry point for every step named by editor_flow.next.
function openFlowStep(action) {
  if (action === "review-plan") {
    const panel = document.querySelector("#plan-panel");
    panel.scrollIntoView({ block: "center" });
    panel.focus({ preventScroll: true });
  } else if (action === "render-production") {
    openAction("render-selected-output", { mode: "production", output_id: `finish_${episodeContext().stamp}` });
  } else if (action === "adopt-episode-media") {
    document.querySelector("#selection-adopt").click();
  } else if (action === "fetch-source-audio") {
    const videos = (state.status?.selection?.unadopted_materials || []).filter((m) => m.kind === "source_video");
    openAction(action, videos.length === 1 ? audioFrom(videos[0]) : {});
  } else {
    openAction(action);
  }
}

function audioFrom(video) {
  const id = video.material_id.startsWith("src_video_") ? video.material_id.replace("src_video_", "src_audio_") : `${video.material_id}_audio`;
  return { mode: "local-media-audio", local_media: video.path, material_id: id };
}

function renderEditorFlow(status) {
  const flow = status.editor_flow || { steps: [], entries: [] };
  document.querySelector("#flow-episode").textContent = episodeContext().epId;
  const version = status.selection?.current_version_id;
  const output = status.selection?.current_output?.output_id;
  document.querySelector("#flow-target").textContent = version ? `いまの版 ${version} ・ ${output ? `出力 ${output}` : "この版の出力はまだありません"}` : "素材は未採用";
  const words = { done: "済", next: "いま", todo: "" };
  document.querySelector("#flow-steps").replaceChildren(...flow.steps.map((step) => {
    const item = node("li", `flow-step ${step.state}`);
    if (step.state === "next") item.setAttribute("aria-current", "step");
    item.append(node("span", "flow-mark", words[step.state]), node("span", "", step.label));
    return item;
  }));
  const next = document.querySelector("#flow-next");
  next.replaceChildren();
  if (flow.next) {
    const text = node("div");
    text.append(node("strong", "", `次: ${flow.next.title}`), node("p", "muted small", flow.next.why));
    next.append(text, flowButton(flow.next.action === "review-plan" ? "編集案へ" : "始める…", "btn-action", () => openFlowStep(flow.next.action)));
  } else if (flow.steps.length) {
    next.append(node("strong", "", "投稿の下書きまで済みました。権利の承諾と投稿は、下の「全工程と個別の操作」で確かめます。"));
  }
  document.querySelector("#player-empty").hidden = Boolean(output || status.selection?.history?.outputs?.length);
  document.querySelector("#retake").disabled = !version;
  renderPlan(flow.edit_plan, status);
  renderEntries(flow.entries || []);
}

function playbackCaption(text) {
  document.querySelector("#playback-caption").textContent = text;
}

function playSource(range, label) {
  const video = state.status?.selection?.current_version?.media?.video;
  document.querySelector("#selection-playback").hidden = false;
  document.querySelector("#player-empty").hidden = true;
  playbackCaption(`元の素材 ${label} ${rangeLabel(range)}（字幕なし・終わりで止まります）`);
  showEpisodeVideo({ path: video.path, range });
}

function planRow(title, range, texts, reason) {
  const row = node("div", "plan-row");
  const head = node("div", "plan-row-head");
  head.append(node("strong", "", title));
  const play = flowButton(`▶ ${rangeLabel(range)}`, "btn-small", () => playSource(range, title));
  play.setAttribute("aria-label", `${title} ${rangeLabel(range)} を元の素材で再生`);
  head.append(play, node("span", "muted small", `長さ ${clockLabel(range[1] - range[0])}`));
  row.append(head);
  const joined = texts.filter(Boolean).join(" / ");
  if (joined) {
    // Long scenes stay one line until opened, so all four roles fit beside the player.
    const cues = node("details", "plan-cues");
    cues.append(node("summary", "", joined), node("p", "small", texts.join("\n")), node("p", "muted small", reason));
    row.append(cues);
  } else {
    row.append(node("p", "muted small", reason));
  }
  return row;
}

function renderPlan(plan, status) {
  const badge = document.querySelector("#plan-state");
  const body = document.querySelector("#plan-body");
  body.replaceChildren();
  const [word, tone] = PLAN_STATES[plan?.state] || ["なし", "missing"];
  badge.textContent = word;
  badge.className = `badge ${tone}`;
  const canPropose = Boolean(status.selection?.current_version_id) && (status.editing?.subtitles_count || 0) > 0;
  if (!plan) {
    body.append(node("p", "muted small", canPropose ? "字幕から一つの出来事を選び、発端・反応・返し・余韻に分けた案を作ります。" : "素材の採用と字幕ができると、案を作れます。"));
    if (canPropose) body.append(flowButton("編集案を作る…", "btn-plain", () => openAction("propose-edit-plan")));
    return;
  }
  if (plan.event) body.append(node("p", "plan-event", plan.event));
  if (plan.state !== "ready") body.append(node("p", "muted small", plan.reason));
  if ((plan.segments || []).length) {
    const total = plan.segments.reduce((sum, s) => sum + s.source_range[1] - s.source_range[0], 0);
    body.append(node("p", "muted small", `場面 ${plan.segments.length} ・ 合計 ${clockLabel(total)}`));
  }
  const live = plan.state === "ready" || plan.state === "applied";
  for (const segment of live ? plan.segments || [] : []) {
    body.append(planRow(ROLE_LABELS[segment.role] || segment.role, segment.source_range, segment.texts, segment.reason));
  }
  if (live && plan.missing_roles?.length) {
    body.append(node("p", "plan-missing", `見つからない役割: ${plan.missing_roles.map((r) => ROLE_LABELS[r] || r).join("・")}`));
  }
  if (live && plan.excluded?.length) {
    const box = node("details", "plan-excluded");
    box.append(node("summary", "", `外した範囲 ${plan.excluded.length}件と理由`));
    plan.excluded.forEach((item) => box.append(planRow("外す", item.source_range, item.texts, item.reason)));
    body.append(box);
  }
  const actions = node("div", "stage-action-buttons");
  if (plan.state === "ready") {
    actions.append(flowButton("この案を採用…", "btn-action", () => openAction("apply-edit-plan", {}, { planPath: plan.path })));
  }
  if (canPropose && plan.state !== "ready") {
    actions.append(flowButton("いまの版から作り直す…", "btn-plain", () => openAction("propose-edit-plan")));
  }
  body.append(actions);
  if (plan.state === "ready" && plan.candidates.length > 1) {
    const box = node("details", "plan-excluded");
    box.append(node("summary", "", `別の候補 ${plan.candidates.length - 1}件`));
    plan.candidates.filter((c) => !c.selected).forEach((c) => {
      const row = planRow(`候補 ${c.rank}`, c.source_range, c.texts, `${c.roles.map((r) => ROLE_LABELS[r] || r).join("・")}。${c.reason}`);
      row.append(flowButton("この候補で案を作る…", "btn-small", () => openAction("propose-edit-plan", { candidate: String(c.rank) })));
      box.append(row);
    });
    body.append(box);
  }
}

function renderEntries(entries) {
  const box = document.querySelector("#viewing-entries");
  box.replaceChildren();
  entries.forEach((entry, index) => {
    const row = node("div", "entry-row");
    const text = node("div");
    text.append(node("strong", "", entry.title), node("p", "muted small", `${entry.entry_id} ・ ${entry.current ? "いまの出力" : `前の出力 ${entry.output_id}`} ・ 所見 ${entry.viewings.length}件`));
    row.append(text, flowButton("試写ページを開く", index === 0 ? "btn-plain" : "btn-small", async () => {
      try {
        await window.clipPipe.openEntry(entry.page);
      } catch (_error) {
        playbackCaption("試写ページを開けません。ファイルが移動していないか確かめてください。");
      }
    }));
    for (const viewing of entry.viewings) {
      if (viewing.first_impression) row.append(node("p", "entry-note", `第一声: ${viewing.first_impression}`));
      viewing.notes.forEach((note) => {
        const line = node("p", "entry-note", `${clockLabel(note.output_time)} ${note.text}`);
        if (entry.current) line.append(" ", flowButton("ここを見る", "btn-small", () => {
          playbackCaption(`所見の位置 ${clockLabel(note.output_time)}`);
          const video = document.querySelector("#output-video");
          video.currentTime = note.output_time;
          video.scrollIntoView({ block: "center" });
        }));
        row.append(line);
      });
    }
    box.append(row);
  });
}

// Widen the adopted section on both sides; the person can still change it.
function widerSection(section, seconds = 15) {
  const parts = String(section || "").split("-").map((part) => part.split(":").reduce((sum, n) => sum * 60 + Number(n), 0));
  if (parts.length !== 2 || !parts.every(Number.isFinite) || parts[0] >= parts[1]) return "";
  const clock = (total) => [Math.floor(total / 3600), Math.floor(total / 60) % 60, Math.floor(total % 60)].map((n, i) => (i ? String(n).padStart(2, "0") : n)).join(":");
  return `${clock(Math.max(0, parts[0] - seconds))}-${clock(Math.ceil(parts[1] + seconds))}`;
}

document.querySelector("#retake").addEventListener("click", () => {
  const { epId, stamp } = episodeContext();
  const source = state.status?.editor_flow?.source || {};
  openAction("fetch-source-video", {
    mode: "yt-dlp-video", source_url: source.url || "", section: widerSection(source.section), material_id: `src_video_${epId}_${stamp}`,
  });
});

// After a success, offer the step that uses the result, with its values filled in.
function showFollowUp(spec, values) {
  const materials = state.status?.selection?.unadopted_materials || [];
  const adopted = Boolean(state.status?.selection?.current_version_id);
  const made = materials.find((m) => m.material_id === values.material_id);
  let label;
  let run;
  if (spec.id === "fetch-source-video" && made) {
    label = "この映像から音声を取り出す…";
    run = () => openAction("fetch-source-audio", audioFrom(made));
  } else if (spec.id === "fetch-source-audio" && made) {
    const video = materials.find((m) => m.kind === "source_video" && m.path === values.local_media);
    label = "この素材を採用する…";
    run = () => openAction("adopt-episode-media", {
      video_material_id: video?.material_id || "", audio_material_id: made.material_id, align_retake: adopted && Boolean(video),
    });
  } else if (spec.id === "propose-edit-plan") {
    label = "編集案を見る";
    run = () => { closeActionPanel(); openFlowStep("review-plan"); };
  } else {
    const next = state.status?.editor_flow?.next;
    if (!next || next.action === spec.id) return;
    label = `次へ: ${next.title}`;
    run = () => {
      if (next.action === "review-plan") closeActionPanel();
      openFlowStep(next.action);
    };
  }
  followUp.replaceChildren(flowButton(label, "btn-action", run));
}

window.clipPipe.onEntryNotes((file) => openAction("import-viewing-notes", { notes: file }));
