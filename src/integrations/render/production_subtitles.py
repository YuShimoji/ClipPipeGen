"""ED-21 production subtitle style profile.

One tracked profile (``profiles/production_subtitle_v1.json``) defines the
burned-in subtitle look for the upload render: font family and the exact font
file hash, size/outline/shadow ratios, bottom-centre position, maximum line
count, and how caption text is normalised before it is drawn.

The module turns output-time caption cues into an ASS file plus a readback that
says, cue by cue, what text was drawn, how it was wrapped, and what was changed
or rejected. It never downloads or vendors fonts: the font must already be
installed (per user or system-wide) and must match the profile's sha256.

Acceptance of the look is a human decision recorded elsewhere (OUT-16); this
module only makes the look deterministic and checkable.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import unicodedata
from pathlib import Path
from typing import Any, Iterable, Mapping

from src.integrations.render import subtitle_style_spike

PROFILE_SCHEMA_VERSION = "clippipegen.production_subtitle_profile.v1"
READBACK_SCHEMA_VERSION = "clippipegen.production_subtitle_readback.v1"
DEFAULT_PROFILE_PATH = Path(__file__).with_name("profiles") / "production_subtitle_v1.json"
FONT_DIRS_ENV_VAR = "CLIPPIPE_SUBTITLE_FONT_DIRS"
EMOJI_POLICIES = ("keep_monochrome", "strip")
ASS_STYLE_NAME = "ClipPipeProduction"

# Characters treated as emoji for the emoji policy. Only characters the profile
# font cannot draw are ever affected, so symbols the font has (★ ♪ ❤ ☀ …) stay.
_EMOJI_RANGES = (
    (0x1F000, 0x1FAFF),
    (0x2600, 0x27BF),
    (0x2B00, 0x2BFF),
    (0x1F3FB, 0x1F3FF),
)
_EMOJI_JOINERS = {0xFE0E, 0xFE0F, 0x200D, 0x20E3}
_OPENING_PUNCTUATION = "「『（【〈《〔［｛"
_CLOSING_PUNCTUATION = "、。，．！？…」』）】〉》〕］｝ー～〜"
_SPACE_AFTER_PUNCT = re.compile(rf"(?<=[{re.escape(_CLOSING_PUNCTUATION + _OPENING_PUNCTUATION)}]) +")
_LINE_BREAK = re.compile(r"\r\n|\r|\n")
_SPACE_BEFORE_PUNCT = re.compile(rf" +(?=[{re.escape(_CLOSING_PUNCTUATION)}])")


class ProductionSubtitleError(Exception):
    """Raised when production subtitles cannot be prepared faithfully."""


# --------------------------------------------------------------------------- profile


def load_profile(path: str | Path | None = None) -> dict[str, Any]:
    profile_path = Path(path) if path is not None else DEFAULT_PROFILE_PATH
    try:
        profile = json.loads(profile_path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ProductionSubtitleError(f"subtitle profile unreadable: {profile_path}: {exc}") from exc
    validate_profile(profile)
    return profile


def validate_profile(profile: Mapping[str, Any]) -> None:
    if profile.get("schema_version") != PROFILE_SCHEMA_VERSION:
        raise ProductionSubtitleError(
            f"unsupported subtitle profile schema: {profile.get('schema_version')}"
        )
    font = profile.get("font") or {}
    for key in ("family", "file_name", "sha256"):
        if not font.get(key):
            raise ProductionSubtitleError(f"subtitle profile font.{key} is required")
    layout = profile.get("layout") or {}
    for key in (
        "font_size_to_frame_height",
        "outline_to_font_size",
        "shadow_to_font_size",
        "line_height_to_font_size",
        "horizontal_margin_to_frame_width",
        "bottom_margin_to_frame_height",
        "maximum_lines",
    ):
        if not isinstance(layout.get(key), (int, float)) or layout[key] < 0:
            raise ProductionSubtitleError(f"subtitle profile layout.{key} must be a number")
    if layout.get("presentation_mode") != "bottom_center":
        raise ProductionSubtitleError("subtitle profile v1 supports bottom_center only")
    policy = (profile.get("text") or {}).get("emoji_policy")
    if policy not in EMOJI_POLICIES:
        raise ProductionSubtitleError(f"unsupported emoji_policy: {policy}")


def profile_sha256(profile: Mapping[str, Any]) -> str:
    encoded = json.dumps(profile, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def with_emoji_policy(profile: Mapping[str, Any], emoji_policy: str | None) -> dict[str, Any]:
    """Return a copy of ``profile`` with an explicit emoji policy override."""

    copied = json.loads(json.dumps(profile))
    if emoji_policy is not None:
        if emoji_policy not in EMOJI_POLICIES:
            raise ProductionSubtitleError(f"unsupported emoji_policy: {emoji_policy}")
        copied["text"]["emoji_policy"] = emoji_policy
    return copied


# --------------------------------------------------------------------------- font


def font_search_dirs(env: Mapping[str, str] | None = None) -> list[Path]:
    environ = os.environ if env is None else env
    dirs: list[Path] = []
    explicit = environ.get(FONT_DIRS_ENV_VAR)
    if explicit:
        dirs.extend(Path(item) for item in explicit.split(os.pathsep) if item)
    local_app_data = environ.get("LOCALAPPDATA")
    if local_app_data:
        dirs.append(Path(local_app_data) / "Microsoft" / "Windows" / "Fonts")
    windir = environ.get("WINDIR") or environ.get("SystemRoot")
    if windir:
        dirs.append(Path(windir) / "Fonts")
    home = environ.get("HOME") or environ.get("USERPROFILE")
    if home:
        dirs.extend([Path(home) / ".local" / "share" / "fonts", Path(home) / ".fonts"])
    dirs.extend([Path("/usr/share/fonts"), Path("/usr/local/share/fonts")])
    return dirs


def resolve_font(
    profile: Mapping[str, Any], *, search_dirs: Iterable[Path] | None = None
) -> dict[str, Any]:
    """Find the profile font file and prove it is the exact profiled file."""

    font = profile["font"]
    file_name = str(font["file_name"])
    expected = str(font["sha256"]).lower()
    searched: list[str] = []
    mismatches: list[dict[str, str]] = []
    for directory in search_dirs if search_dirs is not None else font_search_dirs():
        searched.append(str(directory))
        candidate = Path(directory) / file_name
        if not candidate.is_file():
            continue
        digest = _sha256_file(candidate)
        if digest == expected:
            return {
                "status": "resolved",
                "family": font["family"],
                "path": str(candidate),
                "directory": str(candidate.parent),
                "sha256": digest,
                "license": font.get("license"),
                "source_url": font.get("source_url"),
                "searched_dirs": searched,
            }
        mismatches.append({"path": str(candidate), "sha256": digest})
    if mismatches:
        raise ProductionSubtitleError(
            f"subtitle font {file_name} found but sha256 differs from the profile "
            f"({expected}): {mismatches}"
        )
    raise ProductionSubtitleError(
        f"subtitle font {file_name} ({font['family']}) is not installed; searched: "
        f"{searched}. Install it from {font.get('source_url')} or set {FONT_DIRS_ENV_VAR}."
    )


def font_codepoints(font_path: str | Path) -> set[int]:
    try:
        from fontTools.ttLib import TTFont
    except ImportError as exc:  # pragma: no cover - environment dependent
        raise ProductionSubtitleError(
            "fontTools is required to check subtitle glyph coverage"
        ) from exc
    with TTFont(str(font_path), lazy=True) as font:
        cmap = font.getBestCmap() or {}
        return set(cmap)


# --------------------------------------------------------------------------- text


def is_emoji_codepoint(codepoint: int) -> bool:
    if codepoint in _EMOJI_JOINERS:
        return True
    return any(low <= codepoint <= high for low, high in _EMOJI_RANGES)


def normalize_whitespace(text: str) -> str:
    value = text.replace("　", " ")
    value = re.sub(r"\s+", " ", value)
    value = _SPACE_AFTER_PUNCT.sub("", value)
    value = _SPACE_BEFORE_PUNCT.sub("", value)
    return value.strip()


def join_authored_lines(lines: list[str]) -> str:
    """Join caption lines; Japanese line pieces join without a space."""

    joined = ""
    for line in lines:
        if not joined:
            joined = line
        elif ord(joined[-1]) < 0x2E80 or ord(line[0]) < 0x2E80:
            joined = f"{joined} {line}"
        else:
            joined = f"{joined}{line}"
    return normalize_whitespace(joined)


def normalize_cue_text(
    text: str, *, emoji_policy: str, supported_codepoints: set[int]
) -> dict[str, Any]:
    """Apply the profile text rules and classify characters the font lacks."""

    original = str(text)
    working = original
    removed: list[str] = []
    if emoji_policy == "strip":
        kept_chars = []
        for char in working:
            codepoint = ord(char)
            if (
                codepoint not in supported_codepoints
                and is_emoji_codepoint(codepoint)
            ):
                removed.append(f"U+{codepoint:04X}")
                continue
            kept_chars.append(char)
        working = "".join(kept_chars)
    authored_lines = [
        line
        for line in (
            normalize_whitespace(part) for part in _LINE_BREAK.split(working)
        )
        if line
    ]
    normalized = join_authored_lines(authored_lines)
    unsupported_emoji: list[str] = []
    unsupported_other: list[str] = []
    for char in normalized:
        codepoint = ord(char)
        if char == " " or codepoint in supported_codepoints:
            continue
        label = f"U+{codepoint:04X}"
        if is_emoji_codepoint(codepoint):
            if label not in unsupported_emoji:
                unsupported_emoji.append(label)
        elif unicodedata.category(char) not in {"Cf", "Mn"} and label not in unsupported_other:
            unsupported_other.append(label)
    return {
        "original_text": original,
        "text": normalized,
        "authored_lines": authored_lines,
        "changed": normalized != original,
        "whitespace_changed": join_authored_lines(
            [part for part in _LINE_BREAK.split(original) if part.strip()]
        )
        != original,
        "emoji_removed": removed,
        "unsupported_emoji_kept": unsupported_emoji,
        "unsupported_non_emoji": unsupported_other,
    }


# --------------------------------------------------------------------------- layout


def compute_layout(
    profile: Mapping[str, Any], *, frame_width: int, frame_height: int
) -> dict[str, Any]:
    layout = profile["layout"]
    width = int(frame_width)
    height = int(frame_height)
    if width <= 0 or height <= 0:
        raise ProductionSubtitleError("frame dimensions must be positive")
    font_size = max(
        int(layout.get("minimum_font_size_pixels") or 1),
        _round(height * float(layout["font_size_to_frame_height"])),
    )
    margin = _round(width * float(layout["horizontal_margin_to_frame_width"]))
    bottom_margin = _round(height * float(layout["bottom_margin_to_frame_height"]))
    return {
        "frame_width": width,
        "frame_height": height,
        "font_size": font_size,
        "outline": max(1, _round(font_size * float(layout["outline_to_font_size"]))),
        "shadow": max(0, _round(font_size * float(layout["shadow_to_font_size"]))),
        "line_height": _round(font_size * float(layout["line_height_to_font_size"])),
        "margin_left": margin,
        "margin_right": margin,
        "bottom_margin": bottom_margin,
        "safe_width": max(120, width - 2 * margin),
        "anchor_x": _round(width / 2),
        "anchor_y": height - bottom_margin,
        "maximum_lines": int(layout["maximum_lines"]),
    }


# --------------------------------------------------------------------------- cues


def build_presentation(
    cues: list[Mapping[str, Any]],
    *,
    profile: Mapping[str, Any],
    layout: Mapping[str, Any],
    font_path: str | Path,
    supported_codepoints: set[int],
) -> dict[str, Any]:
    """Normalise, time and wrap output-time cues for one frame size.

    ``cues`` rows need ``cue_id``, ``start_seconds``, ``end_seconds`` and
    ``text`` in output (rendered video) time.
    """

    if subtitle_style_spike.Image is None or subtitle_style_spike.ImageDraw is None:
        raise ProductionSubtitleError("Pillow is required to measure subtitle wrapping")
    timing = profile.get("timing") or {}
    minimum_visible = float(timing.get("minimum_visible_seconds") or 0.2)
    replace_at_next = bool(timing.get("replace_previous_cue_at_next_start", True))
    emoji_policy = str(profile["text"]["emoji_policy"])
    font = subtitle_style_spike._load_font(str(font_path), int(layout["font_size"]))
    canvas = subtitle_style_spike.Image.new(
        "RGB", (int(layout["frame_width"]), int(layout["frame_height"])), (0, 0, 0)
    )
    draw = subtitle_style_spike.ImageDraw.Draw(canvas)
    spacing = max(0, int(layout["line_height"]) - int(layout["font_size"]))
    ordered = sorted(
        cues,
        key=lambda row: (float(row["start_seconds"]), float(row["end_seconds"]), str(row["cue_id"])),
    )
    items: list[dict[str, Any]] = []
    dropped: list[dict[str, Any]] = []
    violations: list[dict[str, Any]] = []
    for index, cue in enumerate(ordered):
        start = float(cue["start_seconds"])
        end = float(cue["end_seconds"])
        next_start = float(ordered[index + 1]["start_seconds"]) if index + 1 < len(ordered) else None
        display_end = end
        if replace_at_next and next_start is not None and start < next_start < end:
            display_end = next_start
        if display_end - start < minimum_visible:
            display_end = start + minimum_visible
            if next_start is not None and replace_at_next:
                display_end = min(display_end, max(next_start, start + 0.01))
        if "cut_end_seconds" in cue:
            display_end = min(display_end, float(cue["cut_end_seconds"]))
        text_readback = normalize_cue_text(
            str(cue.get("text") or ""),
            emoji_policy=emoji_policy,
            supported_codepoints=supported_codepoints,
        )
        if not text_readback["text"]:
            dropped.append({"cue_id": cue["cue_id"], "reason": "empty_after_normalization", **text_readback})
            continue
        lines, widths, break_reason, suspicious_tail = _wrap_cue(
            text_readback,
            draw=draw,
            font=font,
            layout=layout,
            spacing=spacing,
        )
        item = {
            "cue_id": str(cue["cue_id"]),
            "start_seconds": round(start, 3),
            "end_seconds": round(display_end, 3),
            "source_end_seconds": round(end, 3),
            "replaced_by_next_cue": display_end < end,
            "text": text_readback["text"],
            "text_normalization": text_readback,
            "wrapped_lines": lines,
            "line_count": len(lines),
            "measured_width_by_line": widths,
            "selected_break_reason": break_reason,
            "suspicious_tail_line_present": suspicious_tail,
        }
        items.append(item)
        if len(lines) > int(layout["maximum_lines"]):
            violations.append(
                {"cue_id": item["cue_id"], "kind": "too_many_lines", "line_count": len(lines)}
            )
        if any(width > int(layout["safe_width"]) for width in widths):
            violations.append(
                {"cue_id": item["cue_id"], "kind": "line_wider_than_safe_area", "widths": widths}
            )
        if text_readback["unsupported_non_emoji"]:
            violations.append(
                {
                    "cue_id": item["cue_id"],
                    "kind": "glyph_missing_from_profile_font",
                    "codepoints": text_readback["unsupported_non_emoji"],
                }
            )
    return {"items": items, "dropped": dropped, "violations": violations}


def _wrap_cue(
    text_readback: Mapping[str, Any],
    *,
    draw: Any,
    font: Any,
    layout: Mapping[str, Any],
    spacing: int,
) -> tuple[list[str], list[int], str, bool]:
    """Prefer the caption author's own line breaks when they fit.

    Official captions often break at a phrase boundary; flattening them and
    re-wrapping by width can split a word (e.g. 久しぶ/りだ). Authored lines are
    kept when there are at most ``maximum_lines`` and each fits the safe width;
    otherwise the measured Japanese wrapper decides.
    """

    stroke = int(layout["outline"])
    safe_width = int(layout["safe_width"])
    authored = list(text_readback.get("authored_lines") or [])
    if 1 < len(authored) <= int(layout["maximum_lines"]):
        widths = [
            subtitle_style_spike._text_size(
                draw=draw, text=line, font=font, spacing=spacing, stroke_width=stroke
            )[0]
            for line in authored
        ]
        if all(width <= safe_width for width in widths):
            return authored, widths, "authored_line_breaks_fit_safe_width", False
    wrap = subtitle_style_spike._wrap_text_to_width(
        draw=draw,
        text=str(text_readback["text"]),
        font=font,
        max_width=safe_width,
        spacing=spacing,
        stroke_width=stroke,
    )
    lines = [line.strip() for line in (wrap.lines or [text_readback["text"]])]
    lines = [line for line in lines if line] or [str(text_readback["text"])]
    widths = [
        subtitle_style_spike._text_size(
            draw=draw, text=line, font=font, spacing=spacing, stroke_width=stroke
        )[0]
        for line in lines
    ]
    return lines, widths, wrap.selected_break_reason, wrap.suspicious_tail_line_present


def write_ass(
    path: str | Path,
    items: list[Mapping[str, Any]],
    *,
    profile: Mapping[str, Any],
    layout: Mapping[str, Any],
) -> None:
    colours = profile["colours"]
    style = (
        f"Style: {ASS_STYLE_NAME},{profile['font']['family']},{layout['font_size']},"
        f"{_ass_colour(colours['text'])},{_ass_colour(colours['text'])},"
        f"{_ass_colour(colours['outline'])},"
        f"{_ass_colour(colours['shadow'], alpha=int(colours.get('shadow_alpha') or 0))},"
        "0,0,0,0,100,100,0,0,1,"
        f"{layout['outline']},{layout['shadow']},2,"
        f"{layout['margin_left']},{layout['margin_right']},{layout['bottom_margin']},1"
    )
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {layout['frame_width']}",
        f"PlayResY: {layout['frame_height']}",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
        "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
        "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        style,
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    position = f"{{\\an2\\pos({layout['anchor_x']},{layout['anchor_y']})}}"
    for item in items:
        text = "\\N".join(_ass_text(line) for line in item["wrapped_lines"])
        lines.append(
            f"Dialogue: 0,{_ass_time(float(item['start_seconds']))},"
            f"{_ass_time(float(item['end_seconds']))},{ASS_STYLE_NAME},,0,0,0,,{position}{text}"
        )
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def build_production_subtitles(
    cues: list[Mapping[str, Any]],
    *,
    frame_width: int,
    frame_height: int,
    ass_path: str | Path,
    profile: Mapping[str, Any] | None = None,
    font_dirs: Iterable[Path] | None = None,
) -> dict[str, Any]:
    """Write the production ASS for ``cues`` and return its readback."""

    active = dict(profile) if profile is not None else load_profile()
    validate_profile(active)
    font = resolve_font(active, search_dirs=font_dirs)
    supported = font_codepoints(font["path"])
    layout = compute_layout(active, frame_width=frame_width, frame_height=frame_height)
    presentation = build_presentation(
        cues,
        profile=active,
        layout=layout,
        font_path=font["path"],
        supported_codepoints=supported,
    )
    write_ass(ass_path, presentation["items"], profile=active, layout=layout)
    items = presentation["items"]
    return {
        "schema_version": READBACK_SCHEMA_VERSION,
        "status": "passed" if not presentation["violations"] else "failed",
        "profile_id": active["profile_id"],
        "profile_sha256": profile_sha256(active),
        "emoji_policy": active["text"]["emoji_policy"],
        "emoji_policy_decision": active["text"].get("emoji_policy_decision"),
        "font": font,
        "layout": layout,
        "ass_path": str(ass_path),
        "ass_sha256": _sha256_file(Path(ass_path)),
        "cue_count": len(cues),
        "rendered_cue_count": len(items),
        "dropped": presentation["dropped"],
        "violations": presentation["violations"],
        "multi_line_cue_count": sum(1 for item in items if item["line_count"] > 1),
        "text_changed_cue_count": sum(1 for item in items if item["text_normalization"]["changed"]),
        "emoji_removed_cue_count": sum(
            1 for item in items if item["text_normalization"]["emoji_removed"]
        ),
        "emoji_kept_codepoints": sorted(
            {
                codepoint
                for item in items
                for codepoint in item["text_normalization"]["unsupported_emoji_kept"]
            }
        ),
        "items": items,
    }


def evaluate_font_readback(
    font_readback: Mapping[str, Any], *, subtitle_readback: Mapping[str, Any]
) -> dict[str, Any]:
    """Decide whether libass drew the subtitles with the profiled font.

    Glyph fallback is allowed only for emoji the profile deliberately keeps.
    """

    allowed = set(subtitle_readback.get("emoji_kept_codepoints") or [])
    substitutions = list(font_readback.get("substitutions") or [])
    unexpected = [
        row
        for row in font_readback.get("glyph_fallbacks") or []
        if row.get("codepoint") not in allowed
    ]
    observed = any(
        not row.get("via_glyph_fallback") for row in font_readback.get("selections") or []
    )
    status = (
        "passed"
        if observed and not substitutions and not unexpected
        else "failed"
    )
    return {
        "status": status,
        "font_selection_observed": observed,
        "substitutions": substitutions,
        "unexpected_glyph_fallbacks": unexpected,
        "allowed_emoji_fallback_codepoints": sorted(allowed),
    }


# --------------------------------------------------------------------------- helpers


def _round(value: float) -> int:
    return int(round(float(value)))


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _ass_colour(hex_rgb: str, *, alpha: int = 0) -> str:
    value = hex_rgb.lstrip("#")
    red, green, blue = value[0:2], value[2:4], value[4:6]
    return f"&H{alpha:02X}{blue}{green}{red}".upper()


def _ass_text(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace("{", "\\{")
        .replace("}", "\\}")
        .replace("\r", " ")
        .replace("\n", " ")
    )


def _ass_time(seconds: float) -> str:
    total_cs = max(0, int(round(seconds * 100)))
    hours, rest = divmod(total_cs, 360000)
    minutes, rest = divmod(rest, 6000)
    secs, centis = divmod(rest, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{centis:02d}"
