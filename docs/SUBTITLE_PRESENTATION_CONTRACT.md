# Subtitle Presentation Contract

This contract is the tracked reference surface for diagnostic JP clip subtitle
presentation. It guides the `build-subtitle-overlay-visual-proof` diagnostic
candidate only. It does not approve production subtitle design, production
render, creative use, rights, publishing, or public use.

## Current ED-10ax Review-Frame Clarification Surface

ED-10ax records `clip-ed10ax-review-frame-clarification-surface-001` as the
current tracked review-frame surface at
`docs/style_intent/review-frame-clarification-surface.json` and
`docs/style_intent/review-frame-clarification-surface.md`. It consumes ED-10aw
and ED-10av to state what the ED-10au specimen is asking a later reviewer to
judge, what it is not asking, how the ED-10av observation should be
interpreted, and when to use each next route.

For subtitle presentation work, ED-10ax still does not change the style
contract. It keeps the later user-facing review frame freeform with at most
three look-for points and does not ask for user review now. Screenshot capture
is conditional on classifying the lower subtitle/player-UI risk; representative
micro-scene v2 is conditional on confirmed source/scene mismatch; final render
path stage-4 is conditional on a concrete render-path gap. It creates no
render, media, screenshot, `episodes/` tracking, stage-7 normalizer, production
subtitle design acceptance, production render acceptance, creative acceptance,
rights clearance, publishing acceptance, or public-use permission.

## Current ED-10aw Grill-me Adoption and Review-Frame Plan

ED-10aw records
`clip-ed10aw-grill-me-adoption-readback-and-review-frame-clarification-plan-001`
as the current tracked review-frame planning readback at
`docs/style_intent/grill-me-adoption-readback-and-ed10aw-review-frame-clarification-plan.json`
and
`docs/style_intent/grill-me-adoption-readback-and-ed10aw-review-frame-clarification-plan.md`.
It consumes ED-10av and says Grill-me may be used only as a bounded local
adversarial helper around plan, diff, report, or freeform-observation
readback. Grill-me output is capped to verdict, blockers, warnings, and
required fixes; next-Agent prompts, nested AGENT_REPORT prompts, access claims
without evidence, and approval claims are forbidden.

For subtitle presentation work, ED-10aw does not change the style contract. It
only prepares the next review-frame clarification: explain what the ED-10au/
ED-10av specimen is asking the reviewer to judge before any rerender, layout
screenshot capture, v2 specimen, or final-render-path stage-4 route. ED-10aw
creates no render, media, screenshot, `episodes/` tracking, stage-7 normalizer,
user review request, production subtitle design acceptance, production render
acceptance, creative acceptance, rights clearance, publishing acceptance, or
public-use permission.

## Current ED-10av Micro-Scene Observation Frame Readback

ED-10av records
`clip-ed10av-micro-scene-observation-frame-readback-001` as the current tracked
observation-frame readback at
`docs/style_intent/micro-scene-observation-frame-readback.json`
and
`docs/style_intent/micro-scene-observation-frame-readback.md`. It consumes the
user's freeform observation after opening the ED-10au specimen: the development
target looked different, the evaluation frame was unclear, it looked like a
real scene rather than the earlier diagnostic cue/memo, and the subtitle area
appeared large/low or possibly overlapped by media-player UI.

This is readback only, not approval. ED-10av records openability and actual
micro-scene content as pass, expectation mismatch and visual/source framing as
warning, review-purpose clarity as partial/fail, and subtitle lower-area/
player-UI overlap as `needs_classification_not_verified`. It creates no render,
replay, media, or screenshot, asks for no additional user review now, uses no
stage-7 freeform normalizer, and keeps production subtitle design, production
render, creative use, rights, publishing, monetization, public use, and
micro-scene acceptance false or pending.

## Source ED-10au Representative Micro-Scene Internal Review Specimen

ED-10au records
`clip-ed10au-representative-micro-scene-internal-review-specimen-001` as the
source tracked specimen readback at
`docs/style_intent/representative-micro-scene-internal-review-specimen.json`
and
`docs/style_intent/representative-micro-scene-internal-review-specimen.md`.
It consumes ED-10at and replaces the previous cue-label memo probe with a
9.18 second bounded internal-review MP4 using actual transcript subtitles
`sub_004` to `sub_006`: `団長、ちなみに、他の番長知ってますか？ 長？ 長って言った？`,
`倒して回ってるんです！`, and
`長…長… 船長のことかな？ マリンならあっちにいたよ`.

The ignored MP4/ASS/manifest are verified on the current host under
`episodes/jp_pilot01_hololive_bancho_20260525/review/jp_pilot01r3_cut_review/representative_micro_scene_internal_review_specimen/`,
with launcher
`scripts/operator/open_representative_micro_scene_internal_review_specimen.ps1`.
This is bounded internal-review evidence only. It asks for no user review now,
uses no stage-7 freeform normalizer, tracks no `episodes/` media, and keeps
production subtitle design, production render, creative use, rights,
publishing, monetization, and public use false or pending.

## Current ED-10at Internal Review Observation Readback

ED-10at records `clip-ed10at-internal-review-observation-readback-001` as a
tracked JSON/Markdown observation readback at
`docs/style_intent/internal-review-video-observation-readback.json` and
`docs/style_intent/internal-review-video-observation-readback.md`. It consumes
the user's freeform observation after opening the ED-10as / ED-10ar internal
review MP4: openability and short duration pass diagnostically, the visible
subtitle cue labels are `NORMAL DIALOGUE CUE`, `SHOUT HIGH INTENSITY`, and
`LOW PRESSURE WHISPER CUE`, the scenes feel abrupt or chopped together, the
artifact looks memo-like, and the user did not know how to evaluate it.

This is diagnostic subtitle render-path cue-probe readback, not representative
episode/video review. ED-10at runs no render or replay, creates no media, does
not use stage-7 freeform normalization, and does not approve production
subtitle design, production render, creative use, rights, publishing,
monetization, or public use. The next real review axis should be a
representative micro-scene specimen with actual subtitle/script content;
`final-render-path-stage-4` is only for a concrete render diagnostic gap.

## Current ED-10as Internal Review Access Sheet Fullpath

ED-10as checkpoint, 2026-06-28 JST: `clip-ed10as-internal-review-access-sheet-fullpath-001` is the latest tracked access sheet, while ED-10ar remains the internal review video candidate package (`clip-ed10ar-internal-review-video-candidate-package-001`) sourced from the ED-10aq stage-5 packet (`clip-ed10aq-production-limitation-lift-stage-5-user-decision-ready-001`). ED-10as records exact current-host full paths for the ignored MP4, ASS, and manifest and adds `scripts/operator/open_internal_review_video_candidate.ps1`. It creates no render, replay, or media, asks for no user decision now, requires no fixed form or screenshot, tracks no `episodes/` media, and keeps production/public/rights gates false or pending.

## Contract

- contract_id: `jp_clip_dialogue_reference_v0`
- active diagnostic candidate: `jp_clip_dialogue_badge_left_v0`
- scope: dialogue subtitles in local diagnostic proof artifacts under
  `src/integrations/render/`
- current baseline target cut: `cut_003`
- current dense/stress target cut: `cut_008`
- current authority boundary: keep `cut_003=22.606 -> 49.566`,
  `sub_010..sub_029` included, and `sub_030` excluded; keep `cut_008`
  as the consumed dense/stress diagnostic pass route

## Dialogue Subtitle Style

The diagnostic dialogue subtitle should be visibly different from restrained
film subtitles. The target is a large, heavy-outlined Japanese clip subtitle
that can be judged for YouTube-style readability on a smartphone review path.

The preferred non-POV speaker pattern is:

1. speaker face icon
2. large left-aligned dialogue subtitle beside that identity element
3. previous line disappears when the next subtitle appears

If real speaker face icon assets are not available in the current local
`material_ledger.json`, the allowed diagnostic fallback is a small speaker
badge or placeholder box in the same position. The fallback must be reported as
a fallback, not as final speaker identity design.

## Layout Modes

The current overlay proof generator selects one diagnostic presentation mode,
and the typography spike may repeat the same text across multiple modes for
comparison. Repeated text across modes is intentional comparison, not a
universal style rule. A generator run must read back which mode it selected;
left alignment is not a universal rule.

- `badge_left_dialogue`: recommended current mode for normal non-POV dialogue
  where a speaker identity element is coherent. The current `cut_003`
  diagnostic proof uses this mode with a fallback speaker badge because real
  face icon assets are not available.
- `bottom_center_emphasis`: large bottom-center emphasis subtitles for moments
  where a speaker badge or left anchor is not appropriate, such as emphasized
  dialogue or a strong one-liner.
- `reaction_caption`: punchline, surprise, or instant reaction treatment such
  as `来ねぇ！！`. This is tracked in the typography spike and is not the
  default for ordinary dialogue.
- `speaker_badge_stack`: comparison-only placeholder stack for multi-speaker or
  future face-icon/nameplate work. It is not production speaker identity
  design.

## Formula-Based Layout

Diagnostic subtitle sizing and placement must be derived from the probed video
frame dimensions, not from repeated hand tuning.

For `badge_left_dialogue`:

- `font_size = round(frame_height * 0.115)`
- `outline = max(2, round(font_size * 0.096))`
- `shadow = max(1, round(font_size * 0.018))`
- `horizontal_margin = round(frame_width * 0.055)`
- `bottom_margin = round(frame_height * 0.09)`
- `badge_width = round(font_size * 1.0)`
- `badge_height = round(font_size * 0.7)`
- `badge_font_size = round(font_size * 0.44)`
- `badge_text_gap = round(font_size * 0.3)`
- `line_height = round(font_size * 1.15)`
- `dialogue_x = horizontal_margin + badge_width + badge_text_gap`
- `dialogue_y = frame_height - bottom_margin - line_height * wrapped_line_count`
- `badge_center_x = horizontal_margin + round(badge_width / 2)`
- `badge_center_y = dialogue_y + round(line_height * 0.52)`

The badge vertical alignment rule is: align the badge center to the first
subtitle line's optical center. If a subtitle wraps to multiple lines, the
subtitle block moves upward to preserve the bottom margin, while the badge
stays aligned to the first line rather than drifting independently.

For `bottom_center_emphasis`:

- `font_size = round(frame_height * 0.125)`
- `outline`, `shadow`, and margins use the same font/frame-derived ratios
  unless a later tracked contract revision changes them.
- This mode is recorded for diagnostic support, but it is not selected for the
  current `cut_003` proof.

## Japanese Wrapping Readback

The diagnostic overlay proof carries the `subtitle_style_spike` wrapping
authority into its readback as `japanese_boundary_font_bbox_pixel_wrap_v1` when
Pillow is available. The selected `wrapped_lines` are passed to ASS as explicit
line breaks so the proof does not rely on uncontrolled subtitle renderer
wrapping.

The wrapper still chooses only measured-valid candidates: punctuation,
particle, and phrase-boundary preferences are applied after each candidate line
passes font bbox pixel-width measurement. It also avoids one-character orphan
lines, and now treats short suffix-only tails such as isolated `ます` or `か`
plus punctuation as suspicious when a nearby measured-safe break is available.
Reports must read back selected `wrapped_lines`, `candidate_breaks`,
`selected_break_reason`, `orphan_prevention_applied`,
`suffix_tail_prevention_applied`, and any remaining `suspicious_tail_lines`.

This is a measurement and line-break authority only. Pillow
`ImageDraw.multiline_textbbox` is the measurement renderer, while the burned-in
proof is rendered through FFmpeg/libass. Reports must expose this
`renderer_gap` and must not describe Pillow bbox measurement as final
ASS/libass, YMM4, Premiere, or production typography readiness.

ED-10v records the current line-break behavior as accepted diagnostic readback
for the Keifont dense/stress proof. The reviewed evidence is `cut_008` /
`sub_096`, where the font-bbox wrapper selected two lines:
`下界ニ呼ビ出シタノハキサ` / `マカ。`. The user reviewed the corrected
multiline/dense-stress proof and said the subtitle display is good and all pass.
This closes the current visual review loop for diagnostic dense/stress behavior,
but it does not freeze the algorithm as final production subtitle design.

Future tuning should stay policy/readback-driven rather than ad hoc to a single
frame. The bounded areas are line length, maximum line count, orphan control,
short suffix-tail control, safe-area pressure, and rapid cue replacement. Any
future change should preserve the selected `wrapped_lines`, break reason, and
renderer-gap readback so the visual proof can explain why a line broke.

## Speaker Badge Placeholder Semantics

When placeholder speaker badges appear as `SPK`, `A`, or `B`, the report must
state near the sample that they are temporary placeholders. They are not real
face icons, not production speaker identity design, and not evidence that real
member image assets have been acquired. Real face icon asset intake remains a
separate future slice.

## Explanatory Captions

Separate status/explanatory captions are explicitly deferred. They may need a
different placement and visual hierarchy later, but this contract does not
accept or require that path in the current slice.

## Deferred Patterns

- real member face icon asset acquisition
- multiple speaker icon stacks
- per-speaker color sourced from actual member image colors
- emotion-specific font switching
- animated subtitle motion
- production safe-area and typography polish

## Current Cut_003 Diagnostic Acceptance

Human review accepted only the current `cut_003` diagnostic burned-in proof
readability baseline. Record this as
`diagnostic_subtitle_wrapping_readability_acceptance=true` for `cut_003`.

The accepted scope is limited to current cut_003 diagnostic burned-in proof
readability. It covers the current diagnostic proof's
wrapping/readability/safe-area/timing impression only, and it does not approve
production subtitle design, production render, creative quality, rights,
publishing, or public use.

## Current Cut_008 Dense/Stress Diagnostic Pass

ED-10v consumes the latest review of
`clip-ed10r-keifont-dense-stress-proof-001`. The accepted diagnostic scope is:

- `cut_008` dense/stress readability
- `sub_096` multiline/wrap evidence
- current Keifont provisional subtitle route under the shown rapid cue and
  safe-area pressure

Keifont remains a diagnostic/provisional subtitle baseline. This is not a
production subtitle design acceptance, not production render acceptance, not
creative acceptance, not rights clearance, not publishing acceptance, and not
public-use permission.

The current axis is passed, so no further Review Card should be emitted for the
same `cut_008` evidence unless a new axis or changed evidence is introduced.
New review needs must be genuinely new, such as bounded decoration adjustment,
production limitation-lift, or a render-path probe.

## Current ED-10w Presentation Review Pack

ED-10w is the current new-axis review surface after the ED-10v pass. It uses
`clip-ed10r-keifont-dense-stress-proof-001` as source evidence and emits
`clip-ed10w-subtitle-presentation-review-pack-001` for one freeform judgement.
It does not reopen the general Keifont review on `cut_002` / `cut_003`, and it
does not ask for another pass/fail judgement on the same `cut_008` multiline
evidence.

The bounded presentation candidates are:

- `ed10w_current_pass_reference`
- `ed10w_lighter_outline_shadow_pressure`
- `ed10w_badge_label_pressure_adjustment`
- `ed10w_balanced_combined_low_risk`

ED-10x records a reviewability correction for these candidates. Full-frame
candidate images alone are not sufficient when the bounded deltas are difficult
to perceive. The review pack must surface compact subtitle-body crops, compact
SPK badge crops, and actual style delta readback for Candidate 0-3. Candidate
0 remains the current baseline reference; Candidate 1 must visibly change
outline/shadow readback; Candidate 2 must visibly change badge pressure
readback; Candidate 3 must combine both axes. These remain bounded diagnostic
contrasts, not a broad style gallery and not production subtitle design.

The render-path readiness card in the pack is a diagnostic planning probe only.
It may justify a later tiny render-path slice, but it does not approve
ASS/libass, YMM4, Premiere, production render, publishing, or public use.

## Current ED-10y Candidate 2 Carry-Forward

ED-10y consumes the latest freeform review of the ED-10w/ED-10x pack. The
review says Candidate 0 and Candidate 2 are acceptable/good, while Candidate 1
and Candidate 3 look too thin compared with 0 and 2. It also records that the
full-frame context was still somewhat small, so the current pack layout keeps
compact crops as the first evidence but allows larger full-frame detail views.

Current bounded-decoration state:

- lead candidate: `ed10w_badge_label_pressure_adjustment`
- fallback/reference: `ed10w_current_pass_reference`
- held references: `ed10w_lighter_outline_shadow_pressure`,
  `ed10w_balanced_combined_low_risk`
- same Candidate 0-3 comparison review allowed: `false`
- user review required now: `false`

Candidate 2 is only a provisional bounded-decoration lead for the diagnostic
Keifont route. It carries forward the current subtitle body treatment and
reduces placeholder SPK badge/label pressure. It does not approve production
subtitle design, production render, creative use, rights, publishing, or public
use.

The ED-10y pack may include a tiny FFmpeg/libass diagnostic render-path-nearer
probe for Candidate 2. That probe is readback only; it does not lift production
render or public-use gates.

## ED-10z Tiny Render-Path-Nearer Probe (historical)

SH-13 (2026-12-09) removed the ed10p / ed10r / ed10y / ed10z proof profiles
from `build-subtitle-overlay-visual-proof`; only `default` and
`ed10w_subtitle_presentation_review_pack` remain. The production subtitle
route is ED-21 (`production_subtitles.py`). The paragraphs below record what
the removed ED-10z profile did.

ED-10z preserved `clip-ed10y-candidate2-carry-forward-001` as the
source/previous artifact and records `clip-ed10z-tiny-render-path-nearer-probe-001`
as the current local diagnostic readback. The profile
`ed10z_tiny_render_path_nearer_probe` keeps Candidate 2
(`ed10w_badge_label_pressure_adjustment`) as the lead treatment and passes it
through the current FFmpeg/libass diagnostic path. Candidate 0 remains
fallback/reference, and Candidate 1 / Candidate 3 remain held references
because the consumed review says they read too thin.

The ED-10z pack must not reopen the same Candidate 0-3 comparison and must not
emit a new Review Card. When the ignored local proof files are materialized
with FFmpeg/FFprobe available, its `render_path_readiness.status` is
`ed10z_tiny_render_path_nearer_probe_completed`, which means the tiny local
probe completed as diagnostic evidence only. A production limitation-lift,
final render-path, rights, publishing, or public-use decision needs a separate
future route.

## Current ED-10ab Preset Selector

ED-10ab records `clip-ed10ab-subtitle-preset-selector-001` as a tracked
selector/readback artifact. It consumes the ED-10aa semantic axes
(`speaker_id`, `speaker_role`, `emotion`, `intensity`, `utterance_role`,
`readability_priority`) and returns token candidates for font family role, font
size scale, outline/shadow strength, badge color, accent color, backplate/box,
motion placeholder, safe-area/line-break behavior, and stable body text color.

The selector is deterministic and does not ask for raw numeric outline, shadow,
or opacity review. Character-specific color must appear first in badge/accent
tokens, not body glyph fill. Human review is required only for new style
families, new palettes, body text color policy changes, production-route
changes, rights, publishing, or public-use decisions.

ED-10ab is selector/readback only. It does not run a new render, does not
create a new visual proof, does not reopen the Candidate 0-3 comparison, and
does not approve production subtitle design, production render, creative use,
rights, publishing, or public use.

## Current ED-10ac Visual Selector Proof

ED-10ac records `clip-ed10ac-visual-selector-proof-001` as a tracked static
JSON/HTML proof. It consumes the ED-10ab examples and shows how neutral,
shout, whisper, ominous, narration, and system note presets differ by badge
token, accent token, backplate/box token, font size scale, outline/shadow
token, motion placeholder, and safe-area/line-break behavior.

The proof keeps body subtitle text color stable across every example with
`stable_default_body_text`. Character and emotion color remains badge/accent
first, not body glyph fill. ED-10ac uses L1 Existing Output First and does not
run a new render because the selector differences can be inspected in tracked
static readback.

ED-10ac does not reopen the Candidate 0-3 comparison, does not emit a required
Review Card, and does not approve production subtitle design, production
render, creative use, rights, publishing, or public use. If opened by the
operator, the only expected input is optional freeform observation, maximum 3
points.

## Current ED-10ad Style Family / Palette Axis Proof

ED-10ad records `clip-ed10ad-style-family-palette-axis-proof-001` as a
tracked static JSON/HTML proof. It consumes the ED-10ac visual selector proof
and groups the six semantic presets by style family and palette route before
any later render-path probe.

The current family groups are dialogue current Keifont, emphasis energy, quiet
soft readability, ominous inner voice, narration, and system note. The current
palette routes are speaker identity blue, high energy warm, quiet cool,
ominous dark, narration neutral green, and system neutral. These routes are
readback vocabulary only; ED-10ad does not create or approve a new style
family or new palette.

Body subtitle text color remains `stable_default_body_text` across every
example. Palette expression stays on badge, accent, and backplate surfaces.
ED-10ad uses L0 No Render / Existing Output First, does not ask the operator
for visual review, and does not approve production subtitle design,
production render, creative use, rights, publishing, or public use.

## Current ED-10ae Render Path Selector Contract Probe

ED-10ae records `clip-ed10ae-render-path-selector-contract-probe-001` as a
tracked static JSON/Markdown contract. It consumes the ED-10ad style-family /
palette axis proof and states the selector fields a later render adapter would
receive before any tiny render-path probe is opened.

The contract readback covers semantic preset id, preset key, speaker/emotion/
readability axes, family id, palette route, font family role, font size scale,
outline/shadow strength, badge color, accent color, backplate/box, stable body
text color policy, motion primitive, and safe-area / line-break behavior for
the same six semantic examples. Body subtitle text color remains
`stable_default_body_text`; speaker or emotion color remains badge/accent and
backplate first.

ED-10ae is L0 No Render. It does not create a video, audio, frame, ASS, or
episode artifact, and it does not imply FFmpeg/libass, YMM4, Premiere, or final
production-render readiness. The later L2 tiny render-path probe trigger is a
separate milestone. ED-10ae does not approve production subtitle design,
production render, creative use, rights, publishing, or public use.

## Current ED-10af L2 Render Path Selector Probe

ED-10af records `clip-ed10af-l2-render-path-selector-probe-001` as a tracked JSON/Markdown L2 diagnostic probe. It
consumes the ED-10ae render-path selector contract and selects normal dialogue,
shout / high intensity, and low-pressure whisper examples for a tiny
FFmpeg/libass readback path.

The probe carries semantic preset id, preset key, family id, palette route, font
role, size / outline metadata, badge/accent/backplate fields, stable body text
color, motion metadata, and safe-area / line-break metadata. Body subtitle text
color remains `stable_default_body_text`; speaker or emotion color remains
badge/accent and backplate first.

ED-10af generated same-machine ignored ASS, MP4, and local manifest evidence at
`episodes/jp_pilot01_hololive_bancho_20260525/review/jp_pilot01r3_cut_review/subtitle_render_path_selector_probe/subtitle_render_path_selector_probe.ass`, `episodes/jp_pilot01_hololive_bancho_20260525/review/jp_pilot01r3_cut_review/subtitle_render_path_selector_probe/subtitle_render_path_selector_probe.mp4`, and `episodes/jp_pilot01_hololive_bancho_20260525/review/jp_pilot01r3_cut_review/subtitle_render_path_selector_probe/subtitle_render_path_selector_probe.local.json`. These are diagnostic proof
outputs only and remain outside Git. ED-10af does not approve production
subtitle design, production render, creative use, rights, publishing, or public
use.

## Current ED-10ag Lineage and Observation Surface

ED-10ag records `clip-ed10ag-lineage-and-observation-surface-001` as a tracked
lineage and same-machine observation surface. The active artifact remains
`clip-ed10af-l2-render-path-selector-probe-001`; the restored
`clip-ed10af-render-contract-consumer-dry-read-001` remains predecessor evidence
rather than a deleted or invalidated route.

The dry-read remains useful because it proves all six ED-10ae contract payloads
can be normalized without media output. The ED-10af L2 selector probe supplies
bounded FFmpeg/libass render-path evidence for three representative examples:
neutral, shout, and whisper. ED-10ag applies Existing Output First, so it records
lineage and observation access without running ffmpeg again.

The ED-10ag surface lists the reused local ignored ASS, MP4, manifest, and
contact-sheet paths. Those files may be absent on another clone and are diagnostic
same-machine evidence only. ED-10ag records
`new_render_run=false`, does not request user review, does not create tracked
binary media, and does not approve production subtitle design, production
render, creative use, rights, publishing, or public-use decisions.

## Current ED-10ah Production Limitation-Lift Entry

ED-10ah additionally records
`clip-ed10ah-render-readiness-separation-readback-001` as a bounded readback at
`docs/style_intent/subtitle-render-readiness-separation.json` and
`docs/style_intent/subtitle-render-readiness-separation.md`. This is the
separation surface for render readiness: ED-10ag proves that ED-10af dry-read
coverage can connect to the existing L2 diagnostic ASS/MP4/manifest/contact
sheet evidence, but it does not prove production subtitle design, production
render, creative acceptance, rights, publishing, public-use, or final style
acceptance. New render remains false for this checkpoint; the next render
trigger must be a later explicit milestone.

ED-10ah records `clip-ed10ah-production-limitation-lift-entry-001` as a tracked
gate-separation entry after the user confirmed the opened surface is acceptable
enough and forward progress should take priority over more display/layout
polish. It keeps `clip-ed10af-l2-render-path-selector-probe-001` as the active
diagnostic render-path proof and keeps
`clip-ed10ag-lineage-and-observation-surface-001` as lineage/observation
support, not production proof.

The ED-10ah entry separates seven gates: diagnostic render-path proof,
production subtitle design acceptance, production render acceptance, creative
acceptance, rights status, publishing acceptance, and public-use permission.
Diagnostic render-path proof is available. Production subtitle design,
production render, creative, rights, publishing, and public-use gates remain
false or pending. The next executable route is
`production-limitation-lift-stage-1` or `final-render-path-readiness`; neither
route is approval to publish or use the proof publicly.

## Current ED-10ai Final Render-Path Readiness Packet

ED-10ai records `clip-ed10ai-final-render-path-readiness-packet-001` as a
tracked readiness matrix at
`docs/style_intent/subtitle-final-render-path-readiness.json` and
`docs/style_intent/subtitle-final-render-path-readiness.md`. It consumes the
ED-10ah gate entry, preserves ED-10af as the active diagnostic proof source,
keeps ED-10ag as lineage/predecessor support, and links the selector/semantic
style contract plus ED-10ae render adapter input contract.

The ED-10ai packet says diagnostic proof, selector/semantic contract evidence,
render adapter input contract evidence, local ignored proof media paths, and
lineage/predecessor evidence are available. Production subtitle design,
production render, creative acceptance, rights, publishing, and public-use
decisions are still missing or pending. ED-10ai runs no render and does not
approve production/public use; it only prepares `final-render-path-stage-1` or
`production-limitation-lift-stage-1`.

## Current ED-10aj Final Render-Path Stage 1

ED-10aj records `clip-ed10aj-final-render-path-stage-1-001` as a tracked
stage-1 packet at `docs/style_intent/subtitle-final-render-path-stage-1.json`
and `docs/style_intent/subtitle-final-render-path-stage-1.md`. It consumes
ED-10ai as the readiness source and selects the FFmpeg/libass diagnostic
subtitle overlay path from ED-10af as the stage-1 final render-path candidate.

The ED-10aj checklist says ASS generation, semantic selector contract, stable
body text policy, badge/accent/backplate routing, line-break/safe-area
metadata, local ignored proof media, and no tracked binary media are ready for
stage-1 preparation. Production subtitle design, production render, creative
acceptance, rights, publishing, and public-use decisions remain missing or
pending. ED-10aj runs no render and does not approve production/public use; it
only prepares `final-render-path-stage-2` or
`production-limitation-lift-stage-1`.

## Current ED-10ak Final Render-Path Stage 2 Replayability

ED-10ak records `clip-ed10ak-final-render-path-stage-2-replayability-001` as a
tracked stage-2 operation packet at
`docs/style_intent/subtitle-final-render-path-stage-2.json` and
`docs/style_intent/subtitle-final-render-path-stage-2.md`. It consumes ED-10aj
as the selected-path source and records how a later route can inspect or replay
the same FFmpeg/libass diagnostic subtitle overlay path without assuming that a
new replay is required now.

The ED-10ak operation matrix records the selected render path, required tracked
inputs, same-machine local inputs, ignored output paths, expected ASS/MP4/local
manifest/contact-sheet outputs, command family, validation/readback commands,
fresh-clone absence behavior, diagnostic-only scope, and what is still missing
before production render approval. ED-10ak runs no render or replay and does not
approve production/public use; it only prepares `final-render-path-stage-3` or
`production-limitation-lift-stage-1`.

## Current ED-10al Final Render-Path Stage 3 Diagnostic Rehearsal

ED-10al records `clip-ed10al-final-render-path-stage-3-rehearsal-001` as a
tracked stage-3 diagnostic rehearsal at
`docs/style_intent/subtitle-final-render-path-stage-3.json` and
`docs/style_intent/subtitle-final-render-path-stage-3.md`. It consumes ED-10ak
as the replayability source, preserves ED-10af as the active diagnostic proof
source, and uses ED-10ag/ED-10ah/ED-10ai/ED-10aj as lineage, gate, readiness,
and selected-path support.

The ED-10al rehearsal first checked for reusable ignored outputs. The required
same-machine source video/audio were present and the ignored ASS/MP4/local
manifest outputs were absent, so this slice generated a bounded diagnostic
FFmpeg/libass rehearsal under ignored `episodes/` paths. The ASS, MP4, and local
manifest were generated; the contact sheet path remains recorded but was not
generated by this stage-3 rehearsal function. ED-10al preserves the stable body
text policy, badge/accent/backplate route, line-break/safe-area metadata, and
style-token survival readback. It is still diagnostic-only: production subtitle
design, production render, creative acceptance, rights, publishing, and
public-use decisions remain false or pending. The next executable route is
`production-limitation-lift-stage-1` or `final-render-path-stage-4`.

## Current ED-10am Production Limitation-Lift Stage 1

ED-10am records `clip-ed10am-production-limitation-lift-stage-1-001` as a
tracked production limitation-lift preparation packet at
`docs/style_intent/subtitle-production-limitation-lift-stage-1.json` and
`docs/style_intent/subtitle-production-limitation-lift-stage-1.md`. It consumes
ED-10al as the primary diagnostic rehearsal source and does not run a new render
or create tracked media.

The ED-10am gate matrix separates diagnostic rehearsal evidence, production
subtitle design acceptance, production render acceptance, creative acceptance,
rights status, publishing acceptance, public-use permission, tracked media
boundary, and same-machine ignored evidence boundary. Each gate records current
status, source evidence, missing evidence, next decision owner, whether the
agent can progress without user judgement, and unsafe-overclaiming examples.
ED-10am keeps production subtitle design, production render, creative, rights,
publishing, and public-use decisions false or pending. The next executable
route is `production-limitation-lift-stage-2-decision-packet`; use
`final-render-path-stage-4` only if additional diagnostic evidence is genuinely
needed.

## Current ED-10an Production Limitation-Lift Stage 2 Decision Packet

ED-10an records
`clip-ed10an-production-limitation-lift-stage-2-decision-packet-001` as a
tracked decision-preparation packet at
`docs/style_intent/subtitle-production-limitation-lift-stage-2-decision-packet.json`
and
`docs/style_intent/subtitle-production-limitation-lift-stage-2-decision-packet.md`.
It consumes ED-10am as the source gate matrix and does not run a new render or
create tracked media.

The ED-10an decision map keeps three top-level groups only: subtitle design /
visual acceptance, production render readiness, and rights / publishing /
public-use clearance. It preserves ED-10al diagnostic rehearsal metadata and
survival readback as source evidence, but explicitly keeps production subtitle
design, production render, creative acceptance, rights, publishing, and
public-use false or pending. The next executable route is
`production-limitation-lift-stage-3-owner-review-prep`; use
`final-render-path-stage-4` only if a concrete diagnostic gap is found.

## Current ED-10ao Production Limitation-Lift Stage 3 Owner-Review Prep

ED-10ao records
`clip-ed10ao-production-limitation-lift-stage-3-owner-review-prep-001` as a
tracked owner-review preparation packet at
`docs/style_intent/subtitle-production-limitation-lift-stage-3-owner-review-prep.json`
and
`docs/style_intent/subtitle-production-limitation-lift-stage-3-owner-review-prep.md`.
It consumes ED-10an as the source decision packet and does not run a new render
or create tracked media.

The ED-10ao owner-review entries preserve the same three groups: subtitle
design / visual acceptance, production render readiness, and rights /
publishing / public-use clearance. Each entry records available evidence,
missing evidence, safe next action, unsafe-overclaiming examples, owner
category, and the requirement to stop before approval. ED-10ao requests no
immediate user decision, emits no fixed form, keeps future input freeform, and
keeps production subtitle design, production render, creative, rights,
publishing, and public-use decisions false or pending. The next executable
route is `production-limitation-lift-stage-4-user-decision-card`; use
`final-render-path-stage-4` only if a concrete diagnostic gap is found.

## Current ED-10ap Production Limitation Lift Stage 4 User Decision Card

ED-10ap records
`clip-ed10ap-production-limitation-lift-stage-4-user-decision-card-001` as a tracked future
user decision card preparation packet at
`docs/style_intent/subtitle-production-limitation-lift-stage-4-user-decision-card.json`
and
`docs/style_intent/subtitle-production-limitation-lift-stage-4-user-decision-card.md`.
It consumes ED-10ao and keeps the same three topics: subtitle design / visual
acceptance, production render readiness, and rights / publishing / public-use
clearance.

ED-10ap records each topic's plain-language future question shape, available
and missing evidence, safe freeform answer hints, internal normalization hints,
stop boundary, and unsafe-overclaiming examples. It requests no immediate user
decision, emits no fixed user form or fixed-choice rows, requires no screenshot
path, exposes no hidden schema as user input, runs no render, and creates no
tracked media. It keeps future user input freeform and explicitly keeps
production subtitle design, production render, creative acceptance, rights,
publishing, and public-use false or pending. The next executable route is
`production-limitation-lift-stage-5-user-decision-ready`; use
`final-render-path-stage-4` only if a concrete diagnostic gap is found.

## Current OUT-05 Vertical Internal Candidate Route

OUT-05 applies the existing Keifont route and the ED-10w Candidate 2 body
treatment to the user-accepted OUT-04 sequence. Candidate 0 remains the fallback
reference. Because no verified speaker identity is available for these nine
cues, the vertical candidate uses `bottom_center_emphasis` and omits the speaker
badge/identity layer instead of rendering `SPK` or another placeholder.

The 1080x1920 route preserves stable white body text, heavy black outline,
font-bbox measured wrapping, explicit ASS line breaks, and FFmpeg/libass. An
OUT-05-specific balanced partition chooses only measured-width-valid candidates
and prevents a short verb/punctuation tail from becoming a fourth line. The
conservative internal envelope allows at most three lines below the full-fit
16:9 action band. This is internal vertical-candidate evidence only; it is not a
platform-production-safe-area claim or production subtitle-design acceptance.

## Current OUT-06 Complete Narrative Vertical Route

OUT-06 reuses the accepted OUT-05 Keifont/Candidate 2 body treatment, Candidate
0 reference, full-fit source-derived canvas, measured-width balancing, explicit
ASS line breaks, and three-line internal safe envelope. It extends the semantic
mapping from `sub_001..sub_009` to `sub_001..sub_029`; `sub_030` remains excluded.
The one authoritative overlap in the `cut_003` source cues is retained in source
provenance and resolved only in display timing by the existing replacement rule.

No speaker identity is verified for the added cues, so OUT-06 continues to omit
speaker badges, identity layers, diagnostic labels, and technical placeholders.
This is one complete internal review candidate, not a new typography comparison,
production-safe-area claim, production subtitle-design acceptance, or public-use
approval.

## Future Shared Line-Break Policy Note

The subtitle line-break and layout policy should remain structured enough that a
future slice can evaluate sharing it with NLMYTGen. ED-10v, ED-10w, ED-10y, and ED-10z
do not read, edit, or depend on NLMYTGen files, and they do not extract a shared
package. Any later reuse should happen through an explicit boundary, contract,
or subprocess/API route rather than by mixing repository internals.

The production/public boundary remains:

- `production_subtitle_design_acceptance=false`
- `production_render_acceptance=false`
- `creative_acceptance=false`
- `rights_status=pending`
- `production_candidate=false`
- `production_usage_allowed=false`
- `publishing_acceptance=false`
- `public_use_permission=false`

## Review And Non-Acceptance

Reports must use subtitle-bearing sample frames, including early, middle,
response/referral, and final active cues when those cues exist.

The report must keep these states false or pending until a separate acceptance
slice explicitly changes them:

- `production_subtitle_design_acceptance=false`
- `production_render_acceptance=false`
- `creative_acceptance=false`
- `production_candidate=false`
- `rights_status=pending`
- `production_usage_allowed=false`
- `publishing_acceptance=false`
- `public_use_permission=false`

## Limitation-Lift Conditions

Production subtitle design acceptance requires representative subtitle design
review across relevant cuts/scenes, including font, size, outline, color,
speaker identity, mode selection, and safe area.

Production render acceptance requires final render-path output review, not only
diagnostic proof.

Creative acceptance requires whole-video or representative-sequence editorial
review.

Rights approval requires explicit rights/material-use clearance.

Publishing/public-use permission requires both production acceptance and rights
approval.
