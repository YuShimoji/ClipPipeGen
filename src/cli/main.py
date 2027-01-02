"""ClipPipeGen CLI dispatcher.

Usage:
    python -m src.cli.main <subcommand> [args...]

Subcommands:
    init-episode             Create a new episode skeleton with rights_manifest.
    validate-rights          Validate a rights_manifest.json against schema v1.
    set-compliance           Update compliance_check.status readback.
    update-rights-manifest   CR-03: fill source_video / add talent, IP, disclosure.
    build-publish-draft      PB-01: YouTube metadata + media/thumbnail/rights hashes.
    validate-publish-draft   PB-01: validate publish_draft.json.
    youtube-auth             INT-01: desktop OAuth (loopback + PKCE) / token status.
    upload-youtube           PB-02..04: private/unlisted upload + thumbnail + receipt.
    register-material        Register a material into the episode ledger (sidecar required).
    audit-material-ledger    Integrity check for an episode material_ledger.json.
    audit-thumbnail          Audit YMM4 thumbnail template via NLMYTGen subprocess (read-only).
    patch-thumbnail          Apply thumbnail_patch_input end-to-end (rights readback + material + NLMYTGen patch).
    finalize-thumbnail       TH-02: validate/re-encode a YMM4-exported still to YouTube thumbnail requirements.
    status-episode           Summarize one episode's Slice 1 artifact status for the GUI MVP.
    record-decision          SH-11: bind one human verdict to exact subject SHA-256s in an immutable receipt.
    verify-decision          SH-11: re-hash a decision receipt's subjects (current / stale / invalid).
    build-episode-pack       SH-02: write episode_pack.json linking every episode artifact by SHA-256.
    validate-episode-pack    SH-02: re-hash an episode_pack's linked files (current / stale / invalid).
    adopt-episode-media      Adopt one source video + audio as the episode's current selection version.
    reselect-episode-version Branch a new current selection version from an earlier one.
    render-selected-output   Render from the current adoption and bind the output to the pinned input.
    selection-status         Readback of adopted media, current output, review target and history.
    propose-edit-plan        Rank subtitle exchanges and save one append-only plan.
    edit-episode-uses        Trim a use, cut or restore an interior gap (new selection version).
    use-timeline-status      Uses -> output timeline with subtitles mapped across cuts.
    replay-selected-output   Render a bound output again from its saved recipe and compare.
    request-review           Open a review request (askable only once its Drive copy is verified).
    attach-review-copy       Verify the Drive-synced copy of a request's subject.
    withdraw-review-request  Stop asking a review request (history kept).
    review-requests-status   Ask now / void / provisional / overturned review requests.
    push-episode             Copy an episode to the shared (Drive) folder for other machines.
    pull-episode             Restore an episode from the shared folder on this machine.
    episode-sync-status      in_sync / push_needed / pull_needed / both_changed.
    list-shared-episodes     Episodes on the shared folder and who pushed last.
    make-episode             Source URL or file -> fetch, transcribe, subtitles, full render, review request in one run.
    search-streams           Find archived streams by performer and JST dates or topic (metadata only).
    trace-clip-source        Clip URL -> original stream link and section (with --make: straight into make-episode).
    judge-output             Accept or reject an Episode render or an ED-14 multicam artifact by measured criteria.
    make-preview-entry       Title + real-frame thumbnail for the current output, with a viewing page.
    import-viewing-notes     Viewing-page notes -> findings mapped to use id and source time.
    export-preview-entry     Copy an episode entry or ED-14 multicam artifact preview to a shareable folder.
    measure-subtitle-width   ED-05: measure subtitle text in EAW units (optional wrap).
    init-edit-pack           Create an edit_pack skeleton for the Editing lane.
    validate-edit-pack       Validate edit_pack.json against schema v1.
    add-cut-candidate        Append one manual/imported cut candidate to edit_pack.
    apply-boundary-recommendation ED-10e: validate/apply one cut boundary recommendation with receipt.
    validate-transcript      Validate transcript.json against schema v1.
    review-transcript        ED-09: apply human review/correction patch to transcript.json.
    import-subtitle-track    ED-10: subtitle track -> transcript.json-compatible artifact.
    build-cut-review-packet  ED-10/R3: selected cuts -> review packet/report.
    build-chapter-revision-board R3: operator-editable chapter board + patch templates.
    build-cut-decision-packet R3: classify selected cuts for next acceptance slice.
    build-operator-proxy-decision-handoff R3: cut-scoped proxy decision handoff.
    build-subtitle-overlay-visual-proof R3: cut-scoped diagnostic subtitle-overlay proof.
    build-subtitle-typography-decoration-comparison ED-10g: review-only font/decor comparison.
    build-content-candidate-dashboard CPD-01: fixture -> content candidate/channel strategy dashboard.
    build-episode-seed-drafts CPD-02: content candidates -> non-fetching episode seed drafts.
    resolve-episode-seed-sources CPD-03: episode seed drafts -> source resolution/manual intake.
    build-episode-init-plan CPD-04: source resolution -> dry-run episode init plans.
    build-source-inspection-packet CPD-05: dry-run plans -> source inspection packets.
    build-operator-cockpit CPD-07: dark-mode vertical operator cockpit UX.
    build-episode-workspace-plan EWS-01: CPD current work item -> local workspace plan.
    init-episode-workspace EWS-01: materialize explicit-target local skeleton files.
    inspect-episode-workspace EWS-02: read explicit workspace skeleton status.
    prepare-source-identity-decision EWS-03: create pending local decision template.
    record-source-identity-decision EWS-03: validate/write local decision record.
    plan-source-fetch-prep EWS-04: decision-gated local source fetch-prep plan.
    run-source-fetch       EWS-06: run video/audio/subtitle fetch for a ready workspace.
    build-episode-review-bundle SH-08: existing artifacts -> single diagnostic review bundle.
    build-human-preview-session SH-08: alias for the single human preview session bundle.
    build-external-source-registry HUB-01: local RSS/manual fixtures -> source registry.
    build-evidence-linked-comparison S2: evidence-linked explainer comparison package.
    sync-multicam                    ED-14: offsets between participants' recordings of one event.
    build-multicam-director          ED-14: multi-camera edit rendered from an event-time plan.
    build-selected-cut-proof OUT-03: one real-local selected-cut playable review proof.
    build-editorial-sequence OUT-04: one real-local ordered multi-cut editorial sequence.
    build-vertical-short-candidate OUT-05: one accepted-timeline internal 1080x1920 candidate.
    build-complete-narrative-short OUT-06: one complete three-cut internal delivery candidate.
    build-real-unused-range-short-minibatch OUT-08: unused real ranges -> 1-2 vertical review candidates.
    build-second-source-short-repeatability OUT-09: declarative second-source vertical review candidate.
    repair-second-source-review-access OUT-09: access-only stable manual-safe review repair.
    build-third-source-short-portfolio OUT-10: third-source neutral-matte candidate + 3-source scorecard.
    build-endpoint-preflight Source-neutral mechanical endpoint candidates + Agent selection.
    build-endpoint-evidence-manifest Hash package-local endpoint evidence and self-integrity.
    bind-source-adaptive-candidate-plan Hash/hydrate/bind an OUT-11 candidate plan.
    build-source-adaptive-short-candidate Build one endpoint-bound real-source OUT-11 candidate.
    build-five-source-short-portfolio Build the OUT-11 combined review and 5-source scorecard.
    build-real-video          OUT-12: one real source -> long-form MP4 + validation/review.
    build-editorial-video-candidate OUT-13: explicit evidence plan -> editorial MP4/review.
    build-common-context-probe S1: two real sources -> evidence-bound argumentative probe.
    build-private-artifact-transfer SH-10: ignored episodes payload -> immutable ZIP + receipt.
    verify-private-artifact-transfer SH-10: verify and optionally restore without overwrite.
    record-evidence-linked-comparison-decision S2: bind exact human verdict.
    select-editorial-form    Select a family variant; normalize activity_chronology IR.
    build-persona-led-stream-digest S1: fixed Subaru stream pair -> concept-first digest.
    build-operator-delivery-pack OUT-07: accepted OUT-06 video + thumbnail/metadata operator pack.
    build-shorts-poster-frame-proof OUT-07: reference-derived 9:16 poster directions + end-cap proofs.
    reconstitute-out07-review OUT-07: current media revision -> baseline-first combined poster review.
    build-out07-direction-proxy OUT-07: Thank source -> one native-cover direction proxy.
    build-non-repo-handoff   SH: local binary artifact -> handoff manifest/report.
    transcribe-audio         ED-07: local audio -> transcript.json (fake, optional Vosk or whisper.cpp).
    fetch-source-audio       INT-02: create/register source_audio WAV material.
    fetch-source-video       INT-02f: create/register source_video material.
    fetch-source-subtitles   INT-02i: fetch one subtitle track (json3, manual or auto captions) as material.
    extract-source-frame     INT-03: capture one PNG frame from a ledger source_video as a derived material.
    receive-bg-removed-image INT-03: register a background-removed PNG derived from a ledger material.
    remove-background        INT-04: run rembg (isnet-anime) on a ledger image and register the transparent PNG.
    list-materials           MS-01b: list ledger materials (filter by kind / intended use; archived hidden).
    remove-material          MS-01b: archive a ledger entry (files kept); --restore clears it.
    export-transcript-review ED-09b: transcript.json -> review TSV (apply with review-transcript --tsv).
    render-tiny-proof        OUT-01: source video/audio + edit_pack -> diagnostic video.
    render-production        OUT-15: timeline + ED-21 subtitles -> YouTube-spec MP4 + receipt.
    render-story             ED-23: multi-stream story plan (JSON) -> captioned MP4 + receipt.
    verify-production-render OUT-16: video vs receipt + latest human production_render decision.
    generate-cuts            ED-02: transcript.json -> edit_pack.cut_candidates[].
    check-cut-context        ED-03: review cut boundaries against transcript context.
    build-cut-selection-packet ED-20: transcript -> pause-bounded block list for choosing cuts.
    generate-subtitles       ED-04: transcript.json -> edit_pack.subtitles[] drafts.
    export-nle               ED-06: edit_pack.json -> human-readable NLE CSV cut list.
    build-local-preview-pack SH-05: local media -> read-only artifact preview pack.
"""

from __future__ import annotations

import sys
from typing import Callable

from . import episode_pack, episode_selection, episode_sync, judge_output, make_episode, preview_entry, record_decision, review_requests, search_streams, trace_clip_source
from . import render_production
from . import render_story
from . import sync_multicam
from . import verify_production_render
from . import (
    add_cut_candidate,
    apply_boundary_recommendation,
    audit_material_ledger,
    audit_thumbnail,
    finalize_thumbnail,
    build_editorial_sequence,
    build_complete_narrative_short,
    build_real_unused_range_short_minibatch,
    build_second_source_short_repeatability,
    build_third_source_short_portfolio,
    build_endpoint_preflight,
    build_endpoint_evidence_manifest,
    bind_source_adaptive_candidate_plan,
    build_source_adaptive_short_candidate,
    build_five_source_short_portfolio,
    build_real_video,
    build_editorial_video_candidate,
    build_common_context_probe,
    build_evidence_linked_comparison,
    build_multicam_director,
    build_persona_led_stream_digest,
    build_vertical_short_candidate,
    build_chapter_revision_board,
    build_content_candidate_dashboard,
    build_cut_decision_packet,
    build_cut_review_packet,
    build_episode_review_bundle,
    build_episode_init_plan,
    build_external_source_registry,
    build_operator_delivery_pack,
    build_out07_direction_proxy,
    build_shorts_poster_frame_proof,
    reconstitute_out07_review,
    build_selected_cut_proof,
    build_episode_workspace_plan,
    build_operator_cockpit,
    build_source_inspection_packet,
    build_episode_seed_drafts,
    build_local_preview_pack,
    build_non_repo_handoff,
    build_private_artifact_transfer,
    build_operator_proxy_decision_handoff,
    build_subtitle_overlay_visual_proof,
    build_subtitle_typography_decoration_comparison,
    check_cut_context,
    build_cut_selection_packet,
    export_nle,
    export_transcript_review,
    extract_source_frame,
    fetch_source_audio,
    fetch_source_subtitles,
    fetch_source_video,
    generate_cuts,
    generate_subtitles,
    import_subtitle_track,
    init_edit_pack,
    init_episode,
    init_episode_workspace,
    inspect_episode_workspace,
    list_materials,
    measure_subtitle_width,
    patch_thumbnail,
    plan_source_fetch_prep,
    prepare_source_identity_decision,
    register_material,
    remove_background,
    remove_material,
    render_tiny_proof,
    record_evidence_linked_comparison_decision,
    receive_bg_removed_image,
    record_source_identity_decision,
    repair_second_source_review_access,
    resolve_episode_seed_sources,
    review_transcript,
    run_source_fetch,
    select_editorial_form,
    set_compliance,
    status_episode,
    transcribe_audio,
    validate_edit_pack,
    validate_rights,
    validate_transcript,
    verify_private_artifact_transfer,
    build_publish_draft,
    update_rights_manifest,
    upload_youtube,
    validate_publish_draft,
    youtube_auth,
)

SUBCOMMANDS: dict[str, Callable[[list[str]], int]] = {
    "init-episode": init_episode.run,
    "validate-rights": validate_rights.run,
    "set-compliance": set_compliance.run,
    "update-rights-manifest": update_rights_manifest.run,
    "build-publish-draft": build_publish_draft.run,
    "validate-publish-draft": validate_publish_draft.run,
    "youtube-auth": youtube_auth.run,
    "upload-youtube": upload_youtube.run,
    "register-material": register_material.run,
    "audit-material-ledger": audit_material_ledger.run,
    "audit-thumbnail": audit_thumbnail.run,
    "patch-thumbnail": patch_thumbnail.run,
    "finalize-thumbnail": finalize_thumbnail.run,
    "status-episode": status_episode.run,
    "measure-subtitle-width": measure_subtitle_width.run,
    "init-edit-pack": init_edit_pack.run,
    "validate-edit-pack": validate_edit_pack.run,
    "add-cut-candidate": add_cut_candidate.run,
    "apply-boundary-recommendation": apply_boundary_recommendation.run,
    "validate-transcript": validate_transcript.run,
    "review-transcript": review_transcript.run,
    "import-subtitle-track": import_subtitle_track.run,
    "build-cut-review-packet": build_cut_review_packet.run,
    "build-chapter-revision-board": build_chapter_revision_board.run,
    "build-cut-decision-packet": build_cut_decision_packet.run,
    "build-operator-proxy-decision-handoff": build_operator_proxy_decision_handoff.run,
    "build-subtitle-overlay-visual-proof": build_subtitle_overlay_visual_proof.run,
    "build-subtitle-typography-decoration-comparison": build_subtitle_typography_decoration_comparison.run,
    "build-content-candidate-dashboard": build_content_candidate_dashboard.run,
    "build-episode-seed-drafts": build_episode_seed_drafts.run,
    "resolve-episode-seed-sources": resolve_episode_seed_sources.run,
    "build-episode-init-plan": build_episode_init_plan.run,
    "build-source-inspection-packet": build_source_inspection_packet.run,
    "build-operator-cockpit": build_operator_cockpit.run,
    "build-episode-workspace-plan": build_episode_workspace_plan.run,
    "init-episode-workspace": init_episode_workspace.run,
    "inspect-episode-workspace": inspect_episode_workspace.run,
    "prepare-source-identity-decision": prepare_source_identity_decision.run,
    "record-source-identity-decision": record_source_identity_decision.run,
    "plan-source-fetch-prep": plan_source_fetch_prep.run,
    "run-source-fetch": run_source_fetch.run,
    "build-episode-review-bundle": build_episode_review_bundle.run,
    "build-human-preview-session": build_episode_review_bundle.run_human_preview_session,
    "build-external-source-registry": build_external_source_registry.run,
    "build-selected-cut-proof": build_selected_cut_proof.run,
    "build-editorial-sequence": build_editorial_sequence.run,
    "build-vertical-short-candidate": build_vertical_short_candidate.run,
    "build-complete-narrative-short": build_complete_narrative_short.run,
    "build-real-unused-range-short-minibatch": build_real_unused_range_short_minibatch.run,
    "build-second-source-short-repeatability": build_second_source_short_repeatability.run,
    "build-third-source-short-portfolio": build_third_source_short_portfolio.run,
    "build-endpoint-preflight": build_endpoint_preflight.run,
    "build-endpoint-evidence-manifest": build_endpoint_evidence_manifest.run,
    "bind-source-adaptive-candidate-plan": bind_source_adaptive_candidate_plan.run,
    "build-source-adaptive-short-candidate": build_source_adaptive_short_candidate.run,
    "build-five-source-short-portfolio": build_five_source_short_portfolio.run,
    "build-real-video": build_real_video.run,
    "build-editorial-video-candidate": build_editorial_video_candidate.run,
    "build-common-context-probe": build_common_context_probe.run,
    "build-evidence-linked-comparison": build_evidence_linked_comparison.run,
    "sync-multicam": sync_multicam.run,
    "build-multicam-director": build_multicam_director.run,
    "record-evidence-linked-comparison-decision": (
        record_evidence_linked_comparison_decision.run
    ),
    "select-editorial-form": select_editorial_form.run,
    "build-persona-led-stream-digest": build_persona_led_stream_digest.run,
    "repair-second-source-review-access": repair_second_source_review_access.run,
    "build-operator-delivery-pack": build_operator_delivery_pack.run,
    "build-shorts-poster-frame-proof": build_shorts_poster_frame_proof.run,
    "reconstitute-out07-review": reconstitute_out07_review.run,
    "build-out07-direction-proxy": build_out07_direction_proxy.run,
    "build-non-repo-handoff": build_non_repo_handoff.run,
    "build-private-artifact-transfer": build_private_artifact_transfer.run,
    "verify-private-artifact-transfer": verify_private_artifact_transfer.run,
    "transcribe-audio": transcribe_audio.run,
    "fetch-source-audio": fetch_source_audio.run,
    "fetch-source-video": fetch_source_video.run,
    "fetch-source-subtitles": fetch_source_subtitles.run,
    "extract-source-frame": extract_source_frame.run,
    "receive-bg-removed-image": receive_bg_removed_image.run,
    "remove-background": remove_background.run,
    "list-materials": list_materials.run,
    "remove-material": remove_material.run,
    "export-transcript-review": export_transcript_review.run,
    "render-tiny-proof": render_tiny_proof.run,
    "render-production": render_production.run,
    "render-story": render_story.run,
    "verify-production-render": verify_production_render.run,
    "generate-cuts": generate_cuts.run,
    "check-cut-context": check_cut_context.run,
    "build-cut-selection-packet": build_cut_selection_packet.run,
    "generate-subtitles": generate_subtitles.run,
    "export-nle": export_nle.run,
    "build-local-preview-pack": build_local_preview_pack.run,
    "record-decision": record_decision.run,
    "verify-decision": record_decision.run_verify,
    "build-episode-pack": episode_pack.run_build,
    "validate-episode-pack": episode_pack.run_validate,
    "adopt-episode-media": episode_selection.run_adopt,
    "reselect-episode-version": episode_selection.run_reselect,
    "render-selected-output": episode_selection.run_render,
    "selection-status": episode_selection.run_status,
    "propose-edit-plan": episode_selection.run_propose_plan,
    "edit-episode-uses": episode_selection.run_edit_uses,
    "use-timeline-status": episode_selection.run_timeline_status,
    "replay-selected-output": episode_selection.run_replay,
    "request-review": review_requests.run_request,
    "attach-review-copy": review_requests.run_attach,
    "withdraw-review-request": review_requests.run_withdraw,
    "review-requests-status": review_requests.run_status,
    "push-episode": episode_sync.run_push,
    "pull-episode": episode_sync.run_pull,
    "episode-sync-status": episode_sync.run_status,
    "list-shared-episodes": episode_sync.run_list,
    "make-episode": make_episode.run,
    "search-streams": search_streams.run,
    "trace-clip-source": trace_clip_source.run,
    "judge-output": judge_output.run,
    "make-preview-entry": preview_entry.run_make,
    "import-viewing-notes": preview_entry.run_import,
    "export-preview-entry": preview_entry.run_export,
}

def main(argv: list[str] | None = None) -> int:
    args = list(argv if argv is not None else sys.argv[1:])
    if not args or args[0] in ("-h", "--help"):
        _print_help()
        return 0 if args else 2

    sub = args[0]
    handler = SUBCOMMANDS.get(sub)
    if handler is None:
        print(f"unknown subcommand: {sub}", file=sys.stderr)
        _print_help()
        return 2

    return handler(args[1:])


def _print_help() -> None:
    print(__doc__ or "")


if __name__ == "__main__":
    raise SystemExit(main())
