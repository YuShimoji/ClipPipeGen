from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from src.integrations.render import render_core


def test_encode_command_orders_arguments_like_the_builders() -> None:
    settings = render_core.EncodeSettings(
        preset="slow",
        crf=18,
        leading=("-hide_banner", "-y"),
        pre_video=("-r", "30/1"),
        video_options=("-profile:v", "high"),
        post_pixel_format=("-color_trc", "bt709"),
        audio_options=("-profile:a", "aac_low"),
        audio_bitrate="384k",
        audio_sample_rate=48000,
        audio_channels=2,
        shortest=True,
    )
    command = render_core.encode_command(
        ffmpeg_path="ffmpeg",
        inputs=[Path("a.mp4"), "b.mp4"],
        filter_script=Path("f.txt"),
        output_path=Path("o.mp4"),
        settings=settings,
        video_codec="libopenh264",
    )
    assert command == [
        "ffmpeg", "-hide_banner", "-y", "-i", "a.mp4", "-i", "b.mp4",
        "-filter_complex_script", "f.txt", "-map", "[vout]", "-map", "[aout]",
        "-r", "30/1", "-c:v", "libopenh264", "-preset", "slow", "-crf", "18",
        "-profile:v", "high", "-pix_fmt", "yuv420p", "-color_trc", "bt709",
        "-c:a", "aac", "-profile:a", "aac_low", "-b:a", "384k", "-ar", "48000",
        "-ac", "2", "-shortest", "-movflags", "+faststart", "o.mp4",
    ]


def test_encode_with_fallback_cleans_partial_output(tmp_path: Path) -> None:
    video = tmp_path / "o.mp4"
    calls: list[str] = []

    def run(command):
        calls.append(command[0])
        video.write_bytes(b"partial")
        return SimpleNamespace(returncode=1 if command[0] == "libx264" else 0, stderr="x")

    codec, attempts = render_core.encode_with_fallback(
        build_command=lambda codec: [codec], video_path=video, run=run
    )
    assert codec == "libopenh264"
    assert [row["status"] for row in attempts] == ["failed", "passed"]
    assert calls == ["libx264", "libopenh264"]

    def always_fail(command):
        video.write_bytes(b"partial")
        return SimpleNamespace(returncode=1, stderr="")

    codec, attempts = render_core.encode_with_fallback(
        build_command=lambda codec: [codec], video_path=video, run=always_fail
    )
    assert codec is None and not video.exists() and len(attempts) == 2


def test_filter_helpers() -> None:
    assert render_core.format_seconds(10.0) == "10"
    assert render_core.format_seconds(1.25) == "1.25"
    filters = render_core.single_source_cut_filters(
        [{"source_in_seconds": 1.5, "source_out_seconds": 3.0}]
    )
    assert filters == [
        "[0:v:0]trim=start=1.5:end=3,setpts=PTS-STARTPTS[v0]",
        "[0:a:0]atrim=start=1.5:end=3,asetpts=PTS-STARTPTS[a0]",
        "[v0][a0]concat=n=1:v=1:a=1[vcat][acat]",
    ]
    chained = render_core.trim_segment_filters(
        input_index=1, start="0", end="2", label="x", video_chain="setsar=1", audio_chain="aresample=48000"
    )
    assert chained[0].endswith("setpts=PTS-STARTPTS,setsar=1[vx]")
    assert chained[1].startswith("[1:a:0]") and chained[1].endswith(",aresample=48000[ax]")
    assert render_core.join_filters(["a", "b"]) == "a;\nb\n"
    assert render_core.join_filters(["a"], trailing_newline=False) == "a"
