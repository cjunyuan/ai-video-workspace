from __future__ import annotations

from pathlib import Path
import json
import shutil
import subprocess
from typing import Sequence

from .commands import format_cmd


class CommandError(RuntimeError):
    pass


def run_cmd(cmd: Sequence[str], cwd: str | Path | None = None) -> None:
    print("\n[CMD]", format_cmd(cmd))
    proc = subprocess.run(
        list(map(str, cmd)),
        cwd=str(cwd) if cwd else None,
        text=True,
    )
    if proc.returncode != 0:
        raise CommandError(f"Command failed with code {proc.returncode}: {' '.join(map(str, cmd))}")


def ensure_tool(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise FileNotFoundError(f"找不到命令：{name}。请先安装并加入 PATH。")
    return path


def probe_duration_seconds(media: str | Path) -> float:
    ensure_tool("ffprobe")
    cmd = build_probe_duration_command(media)
    out = subprocess.check_output(cmd, text=True)
    data = json.loads(out)
    return float(data["format"]["duration"])


def build_probe_duration_command(media: str | Path) -> list[str]:
    return [
        "ffprobe",
        "-v", "error",
        "-show_entries", "format=duration",
        "-of", "json",
        str(media),
    ]


def probe_video_info(media: str | Path) -> dict:
    ensure_tool("ffprobe")
    cmd = [
        "ffprobe",
        "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "stream=width,height,r_frame_rate,duration,codec_name",
        "-of", "json",
        str(media),
    ]
    out = subprocess.check_output(cmd, text=True)
    data = json.loads(out)
    streams = data.get("streams") or []
    return streams[0] if streams else {}


def build_normalize_avatar_command(
    src: str | Path,
    dst: str | Path,
    duration: float,
    fps: int,
    width: int,
    height: int,
    mode: str = "cover",
) -> list[str]:
    if mode == "cover":
        vf = (
            f"fps={fps},"
            f"scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height}"
        )
    else:
        vf = (
            f"fps={fps},"
            f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2"
        )

    return [
        "ffmpeg", "-y",
        "-stream_loop", "-1",
        "-i", str(src),
        "-t", f"{duration:.3f}",
        "-vf", vf,
        "-an",
        "-pix_fmt", "yuv420p",
        str(dst),
    ]


def normalize_avatar_video(
    src: str | Path,
    dst: str | Path,
    duration: float,
    fps: int,
    width: int,
    height: int,
    mode: str = "cover",
) -> Path:
    """循环模板视频到指定时长，并转成固定尺寸/fps。"""
    ensure_tool("ffmpeg")
    src = Path(src)
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)

    cmd = build_normalize_avatar_command(src, dst, duration, fps, width, height, mode)
    run_cmd(cmd)
    return dst


def build_convert_audio_command(src: str | Path, dst: str | Path) -> list[str]:
    return [
        "ffmpeg", "-y",
        "-i", str(src),
        "-ar", "16000",
        "-ac", "1",
        str(dst),
    ]


def convert_audio_for_musetalk(src: str | Path, dst: str | Path) -> Path:
    """统一转 16k 单声道 wav，便于口型模型使用。"""
    ensure_tool("ffmpeg")
    src = Path(src)
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    cmd = build_convert_audio_command(src, dst)
    run_cmd(cmd)
    return dst


def build_pad_audio_command(src: str | Path, dst: str | Path, duration: float) -> list[str]:
    return [
        "ffmpeg", "-y",
        "-i", str(src),
        "-af", "apad",
        "-t", f"{duration:.3f}",
        "-ar", "16000",
        "-ac", "1",
        "-c:a", "pcm_s16le",
        str(dst),
    ]


def pad_audio_to_duration(src: str | Path, dst: str | Path, duration: float) -> Path:
    """用尾部静音把 16k mono wav 补到目标时长。"""
    ensure_tool("ffmpeg")
    src = Path(src)
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    cmd = build_pad_audio_command(src, dst, duration)
    run_cmd(cmd)
    return dst


def _escape_filter_path(path: str | Path) -> str:
    value = Path(path).resolve().as_posix()
    value = value.replace("\\", "\\\\")
    value = value.replace("'", r"\'")
    value = value.replace(":", r"\:")
    value = value.replace(",", r"\,")
    return value


def _escape_force_style(value: str) -> str:
    return value.replace("\\", "\\\\").replace("'", r"\'")


def build_subtitle_filter(subtitle: str | Path, force_style: str = "") -> str:
    sub_path = _escape_filter_path(subtitle)
    vf = f"subtitles=filename='{sub_path}'"
    if force_style:
        vf += f":force_style='{_escape_force_style(force_style)}'"
    return vf


def build_scale_filter(width: int, height: int, mode: str = "cover") -> str:
    if mode == "cover":
        return (
            f"scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height}"
        )
    return (
        f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2"
    )


def build_burn_subtitle_command(
    video: str | Path,
    subtitle: str | Path,
    out: str | Path,
    force_style: str = "",
) -> list[str]:
    return [
        "ffmpeg", "-y",
        "-i", str(video),
        "-vf", build_subtitle_filter(subtitle, force_style=force_style),
        "-c:a", "copy",
        str(out),
    ]


def burn_subtitle(
    video: str | Path,
    subtitle: str | Path,
    out: str | Path,
    force_style: str = "",
) -> Path:
    ensure_tool("ffmpeg")
    video = Path(video)
    subtitle = Path(subtitle)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)

    cmd = build_burn_subtitle_command(video, subtitle, out, force_style=force_style)
    run_cmd(cmd)
    return out


def build_finalize_video_command(
    video: str | Path,
    out: str | Path,
    width: int,
    height: int,
    mode: str = "cover",
    subtitle: str | Path | None = None,
    force_style: str = "",
) -> list[str]:
    filters = [build_scale_filter(width, height, mode=mode)]
    if subtitle:
        filters.append(build_subtitle_filter(subtitle, force_style=force_style))
    return [
        "ffmpeg", "-y",
        "-i", str(video),
        "-vf", ",".join(filters),
        "-c:a", "copy",
        str(out),
    ]


def finalize_video(
    video: str | Path,
    out: str | Path,
    width: int,
    height: int,
    mode: str = "cover",
    subtitle: str | Path | None = None,
    force_style: str = "",
) -> Path:
    ensure_tool("ffmpeg")
    video = Path(video)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = build_finalize_video_command(
        video,
        out,
        width=width,
        height=height,
        mode=mode,
        subtitle=subtitle,
        force_style=force_style,
    )
    run_cmd(cmd)
    return out


def build_remux_command(src: str | Path, out: str | Path) -> list[str]:
    return [
        "ffmpeg", "-y",
        "-i", str(src),
        "-c", "copy",
        str(out),
    ]


def copy_or_remux(src: str | Path, out: str | Path) -> Path:
    ensure_tool("ffmpeg")
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = build_remux_command(src, out)
    run_cmd(cmd)
    return out
