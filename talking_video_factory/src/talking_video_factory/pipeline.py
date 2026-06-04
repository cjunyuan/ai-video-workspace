from __future__ import annotations

from pathlib import Path
import json
import re
import shutil
import time

from .config import AppConfig, subtitle_force_style
from .ffmpeg_utils import (
    CommandError,
    probe_duration_seconds,
    normalize_avatar_video,
    convert_audio_for_musetalk,
    pad_audio_to_duration,
    copy_or_remux,
    finalize_video,
)
from .musetalk import write_musetalk_config, run_musetalk
from .subtitle import write_simple_srt
from .tts_cosyvoice import synthesize_with_cosyvoice


COMMA_PUNCT = {"，", ","}
COLON_PUNCT = {"：", ":"}
SEMICOLON_PUNCT = {"；", ";"}
SENTENCE_PUNCT = {"。", ".", "！", "!", "？", "?"}
ELLIPSIS_PUNCT = {"…"}
ALL_PAUSE_PUNCT = COMMA_PUNCT | COLON_PUNCT | SEMICOLON_PUNCT | SENTENCE_PUNCT | ELLIPSIS_PUNCT
CLOSING_QUOTES = {"”", "’", "\"", "'", "」", "』", "》", "）", ")", "]", "】"}


def slugify(name: str) -> str:
    s = re.sub(r"[^\w\-]+", "_", name.strip(), flags=re.UNICODE)
    return s[:80] or f"task_{int(time.time())}"


def work_dir_for(project_root: str | Path, task_name: str) -> Path:
    return Path(project_root).resolve() / "work" / task_name


def write_metadata(work: str | Path, metadata: dict) -> Path:
    path = Path(work) / "metadata.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return path


def effective_char_count(text: str) -> int:
    """按口播语速估算用的有效字数：去掉标点和空白，保留中文、英文、数字。"""
    return sum(1 for ch in text if ch.isalnum())


def _pause_ms_for_char(ch: str, pause_cfg) -> int:
    if ch in COMMA_PUNCT:
        return pause_cfg.comma_ms
    if ch in COLON_PUNCT:
        return pause_cfg.colon_ms
    if ch in SEMICOLON_PUNCT:
        return pause_cfg.semicolon_ms
    if ch in SENTENCE_PUNCT:
        return pause_cfg.sentence_ms
    if ch in ELLIPSIS_PUNCT:
        return pause_cfg.ellipsis_ms
    return 0


def estimate_pause_seconds(text: str, pause_cfg) -> float:
    if not pause_cfg.enabled:
        return 0.0

    segments: list[tuple[int, int]] = []
    text_units = 0
    buf_has_text = False
    i = 0

    def flush(pause_ms: int) -> None:
        nonlocal buf_has_text, text_units
        if buf_has_text:
            segments.append((text_units, pause_ms))
        buf_has_text = False
        text_units = 0

    while i < len(text):
        ch = text[i]
        if ch in "\r\n":
            flush(pause_cfg.paragraph_ms)
            while i + 1 < len(text) and text[i + 1] in "\r\n":
                i += 1
            i += 1
            continue

        if not ch.isspace():
            buf_has_text = True
        if ch.isalnum():
            text_units += 1
        if ch in {",", "."}:
            prev_ch = text[i - 1] if i > 0 else ""
            next_ch = text[i + 1] if i + 1 < len(text) else ""
            if prev_ch.isdigit() and next_ch.isdigit():
                i += 1
                continue
        if ch in ALL_PAUSE_PUNCT:
            pause_ms = _pause_ms_for_char(ch, pause_cfg)
            while i + 1 < len(text) and text[i + 1] in ALL_PAUSE_PUNCT:
                i += 1
                ch = text[i]
                pause_ms = max(pause_ms, _pause_ms_for_char(ch, pause_cfg))
            while i + 1 < len(text) and text[i + 1] in CLOSING_QUOTES:
                i += 1
            flush(pause_ms)
        i += 1

    flush(0)

    if pause_cfg.min_segment_chars > 0 and len(segments) > 1:
        merged: list[tuple[int, int]] = []
        units_buf = 0
        pause_ms = 0
        for segment_units, segment_pause_ms in segments:
            units_buf += segment_units
            pause_ms = segment_pause_ms
            if units_buf >= pause_cfg.min_segment_chars:
                merged.append((units_buf, pause_ms))
                units_buf = 0
                pause_ms = 0
        if units_buf:
            if merged and units_buf < pause_cfg.min_segment_chars:
                prev_units, _prev_pause_ms = merged.pop()
                merged.append((prev_units + units_buf, pause_ms))
            else:
                merged.append((units_buf, pause_ms))
        segments = merged

    if segments:
        units, _pause_ms = segments[-1]
        segments[-1] = (units, 0)
    return sum(pause_ms for _units, pause_ms in segments) / 1000.0


def calculate_text_length_speed(cfg: AppConfig, text: str, avatar: str | Path) -> dict:
    speed_cfg = cfg.cosyvoice.auto_speed
    avatar_duration = probe_duration_seconds(avatar)
    text_units = effective_char_count(text)
    prompt_units = effective_char_count(cfg.cosyvoice.prompt_text)
    prompt_duration = None
    try:
        prompt_duration = probe_duration_seconds(cfg.cosyvoice.prompt_audio)
    except Exception:
        prompt_duration = None

    if prompt_units > 0 and prompt_duration and prompt_duration > 0:
        reference_chars_per_second = prompt_units / prompt_duration
        reference_source = "prompt_audio"
    else:
        reference_chars_per_second = speed_cfg.fallback_chars_per_second
        reference_source = "fallback"

    pause_seconds = estimate_pause_seconds(text, cfg.cosyvoice.pause)
    target_speech_duration = max(0.5, avatar_duration - pause_seconds)
    estimated_natural_duration = text_units / reference_chars_per_second if reference_chars_per_second > 0 else 0
    calculated_speed = estimated_natural_duration / target_speech_duration if target_speech_duration > 0 else 1.0

    return {
        "enabled": speed_cfg.enabled,
        "method": "text_length",
        "text_units": text_units,
        "avatar_duration": avatar_duration,
        "prompt_units": prompt_units,
        "prompt_audio_duration": prompt_duration,
        "reference_chars_per_second": reference_chars_per_second,
        "reference_source": reference_source,
        "fallback_chars_per_second": speed_cfg.fallback_chars_per_second,
        "estimated_pause_duration": pause_seconds,
        "target_speech_duration": target_speech_duration,
        "estimated_natural_duration": estimated_natural_duration,
        "calculated_speed": calculated_speed,
        "applied_speed": 1.0,
        "min_speed": speed_cfg.min_speed,
        "max_speed": speed_cfg.max_speed,
        "min_change": speed_cfg.min_change,
        "reason": "calculated",
    }


def build_duration_policy_info(cfg: AppConfig, avatar: str | Path, tts_duration: float) -> dict:
    avatar_duration = probe_duration_seconds(avatar)
    max_ratio = cfg.video.max_tts_avatar_ratio
    max_allowed_duration = avatar_duration * max_ratio
    rejected = (
        cfg.video.overlong_policy == "reject"
        and max_ratio > 0
        and tts_duration > max_allowed_duration
    )
    return {
        "policy": cfg.video.overlong_policy,
        "tts_duration": tts_duration,
        "avatar_duration": avatar_duration,
        "max_tts_avatar_ratio": max_ratio,
        "max_allowed_duration": max_allowed_duration,
        "rejected": rejected,
    }


def overlong_reject_message(policy_info: dict) -> str:
    return (
        "方案太长："
        f"TTS 音频 {policy_info['tts_duration']:.2f}s，"
        f"模板视频 {policy_info['avatar_duration']:.2f}s，"
        f"超过允许上限 {policy_info['max_allowed_duration']:.2f}s "
        f"(max_tts_avatar_ratio={policy_info['max_tts_avatar_ratio']:.2f})。"
        "请缩短文案、换更长模板，或在配置中将 video.overlong_policy 改为 loop。"
    )


def build_one(
    cfg: AppConfig,
    avatar: str | Path,
    text: str,
    out: str | Path,
    project_root: str | Path,
    task_name: str | None = None,
    bbox_shift: int | None = None,
    text_file: str | Path | None = None,
) -> Path:
    project_root = Path(project_root).resolve()
    out = Path(out).resolve()
    avatar = Path(avatar).resolve()
    if not avatar.exists():
        raise FileNotFoundError(f"找不到人物模板视频：{avatar}")

    name = task_name or slugify(out.stem)
    work = work_dir_for(project_root, name)
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True, exist_ok=True)

    wrapper = project_root / "scripts" / "cosyvoice_infer.py"

    raw_tts_wav = work / "tts_raw.wav"
    tts_wav = work / "tts_16k.wav"
    musetalk_audio = work / "tts_for_musetalk.wav"
    avatar_loop = work / "avatar_loop.mp4"
    musetalk_yaml = work / "musetalk.yaml"
    musetalk_result_dir = work / "musetalk_result"
    subtitle_srt = work / "subtitle.srt"

    speed_cfg = cfg.cosyvoice.auto_speed
    speed_info = {
        "enabled": speed_cfg.enabled,
        "method": "text_length",
        "applied_speed": 1.0,
        "min_speed": speed_cfg.min_speed,
        "max_speed": speed_cfg.max_speed,
        "min_change": speed_cfg.min_change,
        "reason": "disabled",
    }

    # 1. TTS。默认按文本有效字数、模板时长和参考音频语速计算 CosyVoice speed。
    tts_speed = 1.0
    if speed_cfg.enabled:
        speed_info = calculate_text_length_speed(cfg, text, avatar)
        calculated_speed = float(speed_info["calculated_speed"])

        if speed_info["text_units"] <= 0:
            speed_info["reason"] = "empty_text"
        elif abs(calculated_speed - 1.0) < speed_cfg.min_change:
            speed_info["reason"] = "change_too_small"
        elif speed_cfg.min_speed <= calculated_speed <= speed_cfg.max_speed:
            speed_info["reason"] = "applied"
            speed_info["applied_speed"] = calculated_speed
            tts_speed = calculated_speed
            print(
                "[TTS] 自动语速匹配："
                f"字数 {speed_info['text_units']} / 模板 {speed_info['avatar_duration']:.3f}s，"
                f"参考语速 {speed_info['reference_chars_per_second']:.3f} 字/秒 "
                f"-> speed={calculated_speed:.3f}"
            )
        else:
            speed_info["reason"] = "outside_safe_range"
            print(
                "[TTS] 自动语速跳过："
                f"计算 speed={calculated_speed:.3f}，超出安全范围 "
                f"{speed_cfg.min_speed:.2f}-{speed_cfg.max_speed:.2f}，保持自然语速。"
            )

    synthesize_with_cosyvoice(cfg.cosyvoice, text, raw_tts_wav, wrapper, speed=tts_speed)
    convert_audio_for_musetalk(raw_tts_wav, tts_wav)

    # 2. 读取 MuseTalk 音频时长
    duration = probe_duration_seconds(tts_wav)
    speed_info["final_duration"] = duration
    duration_policy = build_duration_policy_info(cfg, avatar, duration)
    if duration_policy["rejected"]:
        message = overlong_reject_message(duration_policy)
        write_metadata(
            work,
            {
                "text_file": str(Path(text_file).resolve()) if text_file else "",
                "avatar_file": str(avatar),
                "output_file": "",
                "duration": duration,
                "tts_speed": speed_info,
                "tts_pause": cfg.cosyvoice.pause.model_dump(),
                "duration_policy": duration_policy,
                "status": "rejected",
                "error": message,
            },
        )
        raise CommandError(message)

    target_duration = max(duration, duration_policy["avatar_duration"])
    audio_padding = {
        "enabled": False,
        "pad_seconds": 0.0,
        "speech_duration": duration,
        "target_duration": target_duration,
        "audio_file": str(tts_wav),
    }
    if target_duration > duration + 0.05:
        pad_audio_to_duration(tts_wav, musetalk_audio, target_duration)
        audio_padding.update(
            {
                "enabled": True,
                "pad_seconds": target_duration - duration,
                "audio_file": str(musetalk_audio),
            }
        )
    else:
        musetalk_audio = tts_wav

    # 3. 循环并标准化模板视频
    normalize_avatar_video(
        avatar,
        avatar_loop,
        duration=target_duration,
        fps=cfg.video.fps,
        width=cfg.video.work_width,
        height=cfg.video.work_height,
        mode=cfg.video.mode,
    )

    # 4. MuseTalk 口型同步
    write_musetalk_config(avatar_loop, musetalk_audio, musetalk_yaml, bbox_shift=bbox_shift)
    result_video = run_musetalk(cfg.musetalk, musetalk_yaml, musetalk_result_dir)

    # 5. 字幕
    metadata = {
        "text_file": str(Path(text_file).resolve()) if text_file else "",
        "avatar_file": str(avatar),
        "output_file": "",
        "duration": target_duration,
        "speech_duration": duration,
        "tts_speed": speed_info,
        "tts_pause": cfg.cosyvoice.pause.model_dump(),
        "duration_policy": duration_policy,
        "audio_padding": audio_padding,
        "video_sizing": {
            "work_width": cfg.video.work_width,
            "work_height": cfg.video.work_height,
            "output_width": cfg.video.output_width,
            "output_height": cfg.video.output_height,
            "output_scale_after_musetalk": cfg.video.output_scale_after_musetalk,
        },
        "status": "success",
    }

    should_finalize = cfg.video.output_scale_after_musetalk or cfg.video.add_subtitle
    if cfg.video.add_subtitle:
        write_simple_srt(
            text,
            duration,
            subtitle_srt,
            max_chars=cfg.subtitle.max_chars_per_line,
            seconds_per_line=cfg.subtitle.seconds_per_line,
        )

    if should_finalize:
        try:
            result = finalize_video(
                result_video,
                out,
                width=cfg.video.output_width,
                height=cfg.video.output_height,
                mode=cfg.video.mode,
                subtitle=subtitle_srt if cfg.video.add_subtitle else None,
                force_style=subtitle_force_style(cfg.subtitle),
            )
        except CommandError as exc:
            print(f"[WARN] 最终缩放/字幕处理失败，将输出 MuseTalk 原始尺寸版本：{exc}")
            result = copy_or_remux(result_video, out)
        metadata["output_file"] = str(result)
        write_metadata(work, metadata)
        return result

    result = copy_or_remux(result_video, out)
    metadata["output_file"] = str(result)
    write_metadata(work, metadata)
    return result
