from __future__ import annotations

import os
from pathlib import Path
import subprocess

from .commands import format_cmd, python_cmd
from .config import CosyVoiceConfig
from .ffmpeg_utils import CommandError


def _python_cmd(cfg: CosyVoiceConfig) -> list[str]:
    return python_cmd(cfg.python, cfg.conda_env)


def build_cosyvoice_command(
    cfg: CosyVoiceConfig,
    text: str,
    out_wav: str | Path,
    wrapper_script: str | Path,
    speed: float = 1.0,
) -> list[str]:
    cmd = [
        *_python_cmd(cfg),
        str(wrapper_script),
        "--repo", cfg.repo,
        "--model-dir", cfg.model_dir,
        "--mode", cfg.mode,
        "--text", text,
        "--prompt-text", cfg.prompt_text,
        "--prompt-audio", cfg.prompt_audio,
        "--instruct-prefix", cfg.instruct_prefix,
        "--speed", f"{speed:.4f}",
        "--out", str(out_wav),
    ]
    if cfg.pause.enabled:
        cmd.extend(
            [
                "--pause-enabled",
                "--pause-min-segment-chars", str(cfg.pause.min_segment_chars),
                "--pause-comma-ms", str(cfg.pause.comma_ms),
                "--pause-colon-ms", str(cfg.pause.colon_ms),
                "--pause-semicolon-ms", str(cfg.pause.semicolon_ms),
                "--pause-sentence-ms", str(cfg.pause.sentence_ms),
                "--pause-ellipsis-ms", str(cfg.pause.ellipsis_ms),
                "--pause-paragraph-ms", str(cfg.pause.paragraph_ms),
            ]
        )
    return cmd


def synthesize_with_cosyvoice(
    cfg: CosyVoiceConfig,
    text: str,
    out_wav: str | Path,
    wrapper_script: str | Path,
    speed: float = 1.0,
) -> Path:
    out_wav = Path(out_wav)
    out_wav.parent.mkdir(parents=True, exist_ok=True)

    cmd = build_cosyvoice_command(cfg, text, out_wav, wrapper_script, speed=speed)
    print("\n[CosyVoice]", format_cmd(cmd))
    repo = Path(cfg.repo).resolve()
    cache_dir = repo.parent / ".cache"
    env = os.environ.copy()
    env.setdefault("HF_HOME", str(cache_dir / "huggingface"))
    env.setdefault("MPLCONFIGDIR", str(cache_dir / "matplotlib"))
    env.setdefault("TORCH_HOME", str(cache_dir / "torch"))
    proc = subprocess.run(cmd, cwd=repo, text=True, env=env)
    if proc.returncode != 0:
        raise CommandError(f"CosyVoice 生成失败，返回码：{proc.returncode}")
    if not out_wav.exists():
        raise FileNotFoundError(f"CosyVoice 没有生成音频：{out_wav}")
    return out_wav
