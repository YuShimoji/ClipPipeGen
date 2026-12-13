# CPD Content Planning Dashboards

## 公開指標と通し視聴で確かめられること

2026-12-13 に YouTube 公式資料で確認。個別作品の視聴や形式の採否は含まない。

- **比較候補を探す。** URL、チャンネル、公開日、尺、タイトル、サムネイル、取得できた公開指標と観測日を揃える。通常動画も Shorts も再生開始時に数え、テレビの共視聴推定を含む。公開再生数から完走人数は割り出せない。[動画の公開情報](https://developers.google.com/youtube/v3/docs/videos)・[視聴回数の数え方](https://support.google.com/youtube/answer/2991785?hl=ja)
- **反応の根拠を分ける。** 他チャンネルの動画に再視聴グラフがあれば、見直す区間の手掛かりになる。区間別の維持率、流入元、クリック率、Shorts で視聴を継続した割合は、権限のある分析画面で確認する。[再視聴グラフ](https://support.google.com/youtube/answer/12825599?hl=ja)・[パフォーマンス指標](https://support.google.com/youtube/answer/12220281?hl=ja)
- **映像と音を確かめる。** 参考作と試写版で、冒頭の前提、視点の切替、字幕、声の重なり、結末を時刻付きで対照する。画面や音から確認した事実と、タイトルへの期待が満たされたかという観察者の感想を分ける。[視聴者維持率と冒頭の見方](https://support.google.com/youtube/answer/9314415?hl=ja)
- **比較の限界。** 形式を横断して見せ方を探し、選んだ形式では尺、題材、公開からの期間が近い反例も探す。露出や視聴者層が異なるため、再生差で特定の編集の効果を断定できない。企画や再試写で確かめたい仮説に留める。[流入と視聴者の違い](https://support.google.com/youtube/answer/7628154?hl=ja)

## What This Is

CPD-01 is a local/offline-first planning surface for deciding what ClipPipeGen
should inspect next. It converts fixture or manual seed metadata into candidate
cards, transparent scoring, channel strategy cards, JSON output, and a static
HTML dashboard.

CPD-02 bridges those candidate cards into draft episode seed records. The seed
drafts show what would be inspected, fetched, transcribed, edited, and
thumbnailed later, but they do not perform those operations.

CPD-03 resolves source metadata for those draft episode seeds at the planning
boundary. It parses already-known source URLs, marks missing/invalid URLs, and
writes a manual source registry template for operator intake without contacting
YouTube or downloading media.

CPD-04 turns source-resolved records into dry-run episode initialization plans.
It shows the exact episode root and later artifact paths that would be used, but
does not create those folders or files.

CPD-05 turns ready CPD-04 dry-run plans into source inspection packet records,
a blank decision registry template, and a static dashboard. It lets an operator
review the source URL and decide whether a later gated slice should proceed,
without opening the URL or authorizing fetch inside this slice.

CPD-06 consolidates CPD-01 through CPD-05 into the single human-facing operator
cockpit. It puts the one source-backed candidate first, separates missing-URL
ideas from blocked/hold items, and moves the individual CPD dashboards into an
internal appendix.

CPD-07 revises that same operator cockpit into a vertical Primary Review Card
with native dark mode. It is a UX layer only, not a new fetch/init/source review
pipeline stage.

CPD-08 turns the polished CPD-07 surface into an Operator Home. It keeps dark
mode and the Primary Review Card, then adds visible funnel meters, an Action
Queue, and links from the top-level state to the detailed candidate sections.
It is information architecture only, not a source review result.

CPD-09 keeps the same entrypoint but changes the first screen into a Briefing
Board. It replaces the card-heavy home with an annotated flow, one Primary
Review Script, usage-frequency navigation, and a compact Candidate Ledger for
source-missing and hold items.

CPD-10 keeps the accepted Briefing Board and repairs the visible Candidate
Ledger so Japanese titles stay readable as phrases. It replaces the previous
wide ledger table with stacked, responsive rows, Japanese operator-facing state
labels, and de-emphasized machine IDs.

CPD-11 turns that same cockpit into a reusable Review Workbench view shell. It
keeps the current source action and readable Candidate Ledger, but moves
source-waiting items into Backlog mode, closed gates into System mode, and
reduces case-specific explanatory copy in the default view.

CPD-12 turns the same cockpit into a minimal Review Console. It shows CPD-12 and
the artifact id near the top, makes the fixed shell and generated data slots
visible, switches Review / Backlog / System as true local modes, and labels the
current title as a planning label with provenance badges instead of presenting
it as a verified video title.

EWS-01 consumes the CPD-12 current work item and writes a downstream local
episode workspace plan plus a thin automation contract. It does not fetch or
open the source; it only makes the next local skeleton initialization explicit
and separates allowed local actions from deferred local actions and true
external gates.

EWS-02 reads a materialized local/temp episode workspace skeleton and emits a
machine-readable readiness/status report. It is a read-only manifest consumer:
it checks the expected skeleton files, source identity state, readiness level,
and thin gate categories without opening the source or creating media.

EWS-03 creates the local source identity decision intake. It prepares a pending
decision template and records a human-provided `pending` / `ok` / `ng` / `hold`
decision into the explicit workspace without opening the source, authorizing
fetch, or approving rights/public use.

EWS-04 turns that explicit workspace plus `source_identity.decision.json` into
a local source fetch-prep plan. Missing, `pending`, `ng`, and `hold` decisions
remain blocked; only `ok` with `allows_fetch_prep=true` becomes ready for a
future private/local fetch plan, with fetch/media/rights/public gates still
false.

EWS-05 packages the human operator's source identity OK report and the EWS-04
ready-state readback into tracked JSON/Markdown. The report says the URL opens,
the candidate intent is consistent, and the content matches the explanation.
This authorizes only future private/local fetch-prep planning, not fetch,
rights, production, public use, or upload.

EWS-06 (2026-12-09) runs the deferred `source_fetch_download` action:
`run-source-fetch --workspace episodes/<episode_id>` re-reads
`source_fetch_prep_plan.json` and `source_identity.decision.json`, and only when
both are still `ok` / ready it runs `fetch-source-video`, `fetch-source-audio`,
and `fetch-source-subtitles` for the plan's `source_url` (`--only` narrows it,
`--check` reports readiness without fetching). It writes the aggregate receipt
at the path EWS-04 planned (`materials/source/source_fetch_receipt.json`, one
attempt per run) and each fetch keeps `materials/<id>/fetch_receipt.json`.
Material ids already in the ledger are skipped unless `--force`. Rights stay a
readback (`rights_approved=false`); a missing `rights_manifest.json` is created
as a pending skeleton only with `--init-rights-skeleton`. The workspace
inspector no longer counts ledger-registered media as unexpected.

If you are reviewing as a human, open the CPD-12 operator cockpit first. The
older CPD HTML pages are retained as internal readback and should not be used as
separate report surfaces unless debugging a specific planning stage.

This is upstream planning only. It does not download video/audio, render media,
publish, use OAuth, set thumbnails, approve rights, or mark any candidate as
production/public usable.

## Current Artifacts

| Field | Value |
|---|---|
| CPD-01 artifact_id | `clip-cpd01-content-candidate-dashboard-v0-001` |
| CPD-02 artifact_id | `clip-cpd02-candidate-to-episode-seed-bridge-v0-001` |
| CPD-03 artifact_id | `clip-cpd03-source-metadata-resolver-v0-001` |
| CPD-04 artifact_id | `clip-cpd04-init-episode-dry-run-plan-v0-001` |
| CPD-05 artifact_id | `clip-cpd05-source-inspection-packet-v0-001` |
| CPD-06 artifact_id | `clip-cpd06-operator-cockpit-consolidation-v0-001` |
| CPD-07 artifact_id | `clip-cpd07-operator-cockpit-ux-v2-dark-mode-v0-001` |
| CPD-08 artifact_id | `clip-cpd08-operator-home-funnel-meters-v0-001` |
| CPD-09 artifact_id | `clip-cpd09-operator-briefing-board-v0-001` |
| CPD-10 artifact_id | `clip-cpd10-candidate-ledger-readability-v0-001` |
| CPD-11 artifact_id | `clip-cpd11-operator-view-shell-v0-001` |
| CPD-12 artifact_id | `clip-cpd12-minimal-review-console-v0-001` |
| EWS-01 artifact_id | `clip-ews01-episode-workspace-spine-v0-001` |
| EWS-01 contract artifact_id | `clip-ews01-thin-gate-contract-v0-001` |
| EWS-02 artifact_id | `clip-ews02-episode-workspace-inspector-v0-001` |
| EWS-03 artifact_id | `clip-ews03-source-identity-decision-intake-v0-001` |
| EWS-04 artifact_id | `clip-ews04-source-fetch-prep-planner-v0-001` |
| EWS-05 artifact_id | `clip-ews05-human-ok-fetch-prep-ready-package-v0-001` |
| fixture | `samples/content_planning/content_candidates_fixture.json` |
| operator cockpit HTML | `docs/content_planning/operator_cockpit.html` |
| operator cockpit JSON | `docs/content_planning/operator_cockpit.json` |
| episode workspace plan JSON | `docs/content_planning/episode_workspace_plan.json` |
| automation contract JSON | `docs/content_planning/automation_contract.json` |
| source identity human OK decision JSON | `docs/content_planning/source_identity_human_ok_decision.json` |
| source fetch-prep ready package JSON | `docs/content_planning/source_fetch_prep_ready_package.json` |
| source fetch-prep ready package Markdown | `docs/content_planning/source_fetch_prep_ready_package.md` |
| content candidate JSON | `docs/content_planning/content_candidates.json` |
| channel strategy JSON | `docs/content_planning/channel_strategy.json` |
| content dashboard HTML | `docs/content_planning/content_dashboard.html` |
| episode seed draft JSON | `docs/content_planning/episode_seed_drafts.json` |
| episode seed dashboard HTML | `docs/content_planning/episode_seed_dashboard.html` |
| source resolution JSON | `docs/content_planning/episode_seed_source_resolution.json` |
| source resolution dashboard HTML | `docs/content_planning/source_resolution_dashboard.html` |
| manual source registry template | `docs/content_planning/source_metadata_registry.template.json` |
| episode init dry-run plan JSON | `docs/content_planning/episode_init_plan.json` |
| episode init dry-run dashboard HTML | `docs/content_planning/episode_init_plan_dashboard.html` |
| source inspection packet JSON | `docs/content_planning/source_inspection_packet.json` |
| source inspection dashboard HTML | `docs/content_planning/source_inspection_packet_dashboard.html` |
| source inspection decision template | `docs/content_planning/source_inspection_decisions.template.json` |

## Regenerate

Content candidate dashboard:

```powershell
uvx python -m src.cli.main build-content-candidate-dashboard --format json
```

Episode seed drafts:

```powershell
uvx python -m src.cli.main build-episode-seed-drafts --format json
```

Source resolution records and manual source intake template:

```powershell
uvx python -m src.cli.main resolve-episode-seed-sources --format json
```

Episode initialization dry-run plans:

```powershell
uvx python -m src.cli.main build-episode-init-plan --format json
```

Source inspection packets and blank decision registry template:

```powershell
uvx python -m src.cli.main build-source-inspection-packet --format json
```

Operator cockpit:

```powershell
uvx python -m src.cli.main build-operator-cockpit --format json
```

Episode workspace spine and thin gate contract:

```powershell
python -m src.cli.main build-episode-workspace-plan --format json
```

Explicit-target local workspace skeleton:

```powershell
python -m src.cli.main init-episode-workspace --plan docs/content_planning/episode_workspace_plan.json --target <tempdir> --materialize --format json
```

Inspect an explicit local workspace skeleton:

```powershell
python -m src.cli.main inspect-episode-workspace --workspace <tempdir>\ep_seed_cpd01_bancho_marine_misunderstanding --format json
```

Prepare and record a local source identity decision:

```powershell
python -m src.cli.main prepare-source-identity-decision --workspace <workspace> --format json
python -m src.cli.main record-source-identity-decision --workspace <workspace> --decision <decision.json> --format json
```

Plan the next source fetch-prep step without authorizing fetch:

```powershell
python -m src.cli.main plan-source-fetch-prep --workspace <workspace> --format json
```

Apply the tracked human OK decision in an explicit tempdir smoke before opening
any real fetch lane:

```powershell
python -m src.cli.main record-source-identity-decision --workspace <workspace> --decision docs/content_planning/source_identity_human_ok_decision.json --format json
python -m src.cli.main plan-source-fetch-prep --workspace <workspace> --format json
```

Optional output location:

```powershell
uvx python -m src.cli.main build-content-candidate-dashboard `
  --input samples/content_planning/content_candidates_fixture.json `
  --output-dir docs/content_planning `
  --format json
```

Optional seed selection:

```powershell
uvx python -m src.cli.main build-episode-seed-drafts `
  --input docs/content_planning/content_candidates.json `
  --output docs/content_planning/episode_seed_drafts.json `
  --dashboard docs/content_planning/episode_seed_dashboard.html `
  --candidate-id cpd01_bancho_marine_misunderstanding `
  --format json
```

Optional manual source registry input:

```powershell
uvx python -m src.cli.main resolve-episode-seed-sources `
  --input docs/content_planning/episode_seed_drafts.json `
  --registry docs/content_planning/source_metadata_registry.json `
  --registry-template docs/content_planning/source_metadata_registry.template.json `
  --output docs/content_planning/episode_seed_source_resolution.json `
  --dashboard docs/content_planning/source_resolution_dashboard.html `
  --format json
```

Optional episode init plan paths:

```powershell
uvx python -m src.cli.main build-episode-init-plan `
  --input docs/content_planning/episode_seed_source_resolution.json `
  --seed-input docs/content_planning/episode_seed_drafts.json `
  --output docs/content_planning/episode_init_plan.json `
  --dashboard docs/content_planning/episode_init_plan_dashboard.html `
  --format json
```

Optional source inspection packet paths:

```powershell
uvx python -m src.cli.main build-source-inspection-packet `
  --input docs/content_planning/episode_init_plan.json `
  --output docs/content_planning/source_inspection_packet.json `
  --dashboard docs/content_planning/source_inspection_packet_dashboard.html `
  --decision-template docs/content_planning/source_inspection_decisions.template.json `
  --format json
```

Optional operator cockpit paths:

```powershell
uvx python -m src.cli.main build-operator-cockpit `
  --candidates docs/content_planning/content_candidates.json `
  --seeds docs/content_planning/episode_seed_drafts.json `
  --source-resolution docs/content_planning/episode_seed_source_resolution.json `
  --episode-init-plan docs/content_planning/episode_init_plan.json `
  --source-inspection-packet docs/content_planning/source_inspection_packet.json `
  --decision-template docs/content_planning/source_inspection_decisions.template.json `
  --output docs/content_planning/operator_cockpit.json `
  --dashboard docs/content_planning/operator_cockpit.html `
  --format json
```

## Review Boundary

- `rights_readback.status=pending`, `unverified`, or `unknown` is allowed as
  readback for candidate planning.
- Public use, publishing, monetization, production render, production subtitle
  design, and rights acceptance remain separate gates.
- Manual seed candidates are not source truth. They require public source
  metadata and human review before episode seed creation.
- Strategy cards are directional planning records, not executable prompts.
- Episode seed drafts use planned later paths only. They do not create
  `episodes/` folders, material files, transcripts, edit packs, renders,
  thumbnails, or upload state.
- Source resolution records parse existing URLs and prepare human intake for
  missing URLs only. They do not search the web, call YouTube APIs, fetch media,
  initialize episode skeletons, or approve source/rights/public use.
- `source_metadata_registry.template.json` is a blank operator intake template.
  Fill it only with real, human-confirmed public source metadata before rerunning
  CPD-03 with `--registry`.
- Episode init plans are dry-run records. `planned_episode_root` and
  `planned_artifacts` are strings only; CPD-04 does not create `episodes/`
  folders, `rights_manifest.json`, `material_ledger.json`, fetch receipts,
  transcripts, edit packs, thumbnail briefs, preview packs, renders, or uploads.
- Source inspection packets are pre-review records only. CPD-05 does not open
  source URLs, authorize future private/local fetch, create real episode
  artifacts, approve rights, or mark sources as production/public usable.
- `source_inspection_decisions.template.json` starts with `decision=pending`,
  `approve_future_private_fetch=false`, and null review result fields. Fill it
  only after a human/operator source inspection.
- The operator cockpit is the normal human entry point. The individual CPD
  HTML/JSON files remain linked as internal artifacts only; they should not be
  treated as separate human report requests.
- CPD-12 cockpit HTML defaults to native dark mode, includes a local
  Light/Dark toggle, and starts with a reusable Review Console. Review,
  Backlog, and System are true local modes; without JavaScript, the same
  sections remain reachable as anchor content.
- The current item uses `Planning label` / `planning_label_unverified`
  provenance. The source URL is present in local data, but identity remains
  unverified, fetch is unauthorized, and the worker did not open or fetch the
  URL.
- EWS-01 local workspace initialization is an allowed local action when an
  explicit target is provided. It creates only empty skeleton files and does
  not open source URLs, fetch media, create source receipts from real sources,
  generate transcripts, render media, create thumbnails, approve rights, or
  publish.
- EWS-02 workspace inspection is read-only. It consumes a materialized skeleton
  and reports readiness/status JSON; it does not open source URLs, fetch media,
  create transcripts, edit packs, renders, thumbnails, uploads, credentials, or
  rights/public-use decisions.
- EWS-03 source identity decision intake is local JSON only. The template always
  starts with `identity_decision=pending`; the record command accepts only
  `pending`, `ok`, `ng`, or `hold`, and `ok` allows future fetch-prep planning
  only while keeping `fetch_authorized=false`, `rights_approved=false`, and
  `public_ready=false`.
- EWS-04 source fetch-prep planning is also local JSON only. Missing,
  `pending`, `ng`, and `hold` decisions produce blocked plans; only `ok` with
  `allows_fetch_prep=true` returns `ready_for_future_private_fetch_plan`, and
  it still keeps `fetch_authorized=false`, `media_downloaded=false`,
  `rights_approved=false`, and `public_ready=false`.
- EWS-05 records a human operator source identity OK report and packages the
  resulting EWS-04 ready-state readback. It proves only
  `prep_state=ready_for_future_private_fetch_plan` for a future private/local
  fetch-prep plan; it does not open the source URL in the worker, fetch media,
  process media, generate transcripts/renders/thumbnails, upload, approve
  rights, or mark the item production/public ready.
- `automation_contract.json` is the compact gate reference. It keeps local JSON
  generation, local CLI, tempdir/ignored skeletons, local decision records,
  docs/readme pointers, and targeted tests in `allowed_local_actions`; source
  opening, fetch/download, transcript, render, thumbnail proof, and media processing remain
  `deferred_local_actions`; public upload, credentials, payment, rights/legal
  claims, destructive git, cross-repo edits, and irreversible source overwrite
  remain `true_external_gates`.
- Older CPD-01 through CPD-05 dashboards remain developer readback surfaces.
- The JP/EN phrase-gap idea is currently `source_missing_idea_backlog`, not a
  source-backed video candidate. It needs a real `source_url` and source
  metadata before any fetch/init lane can continue.

## Next Useful Moves

1. Open `docs/content_planning/operator_cockpit.html` first. It shows the
   CPD-12 Review Console, artifact/version chip, status rail, true Review /
   Backlog / System mode controls, provenance badges, and the collapsed
   responsive Candidate Ledger with native dark mode.
2. Review the single ready source URL as a human/operator source identity
   check from Review mode only. This is still just OK / NG / HOLD source
   identity judgement, not fetch or approval.
3. Run `build-episode-workspace-plan` when a local production spine needs a
   repeatable plan before any source/media lane opens.
4. Use `init-episode-workspace` with a tempdir or explicit ignored target to
   inspect the empty skeleton contract without touching tracked `episodes/`.
5. Run `inspect-episode-workspace` against that explicit skeleton to get
   parseable readiness/status JSON for downstream local pipeline consumers.
6. Use `docs/content_planning/source_identity_human_ok_decision.json` only as
   the recorded human OK input for this reviewed candidate; do not reuse it for
   other candidates.
7. Run `plan-source-fetch-prep` to regenerate the ready-state plan in an
   explicit tempdir or ignored workspace, then decide whether a separate
   private/local fetch smoke should be opened.
8. Fill `source_inspection_decisions.template.json` only after that review, then
   decide whether a later gated slice may run real source inspection/fetch/init.
9. Fill real source URLs for unresolved seed records in a local
   `source_metadata_registry.json`, then rerun CPD-03 and CPD-04.
10. Add a read-only public metadata adapter behind an explicit flag, keeping
   fixture tests offline.
