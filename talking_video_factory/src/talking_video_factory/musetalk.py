from __future__ import annotations

import os
from pathlib import Path
import subprocess
import time
import yaml

from .commands import format_cmd, python_cmd
from .config import MuseTalkConfig
from .ffmpeg_utils import CommandError


def _python_cmd(cfg: MuseTalkConfig) -> list[str]:
    return python_cmd(cfg.python, cfg.conda_env)


def write_musetalk_config(
    video_path: str | Path,
    audio_path: str | Path,
    out_yaml: str | Path,
    bbox_shift: int | None = None,
) -> Path:
    out_yaml = Path(out_yaml)
    out_yaml.parent.mkdir(parents=True, exist_ok=True)

    task = {
        "video_path": str(Path(video_path).resolve()),
        "audio_path": str(Path(audio_path).resolve()),
    }
    if bbox_shift is not None:
        task["bbox_shift"] = int(bbox_shift)

    data = {"task_0": task}
    with out_yaml.open("w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)
    return out_yaml


def find_newest_mp4(directory: str | Path, after_ts: float | None = None) -> Path:
    directory = Path(directory)
    files = [p for p in directory.rglob("*.mp4") if p.is_file() and p.stat().st_size > 0]
    if after_ts is not None:
        recent = [p for p in files if p.stat().st_mtime >= after_ts - 2]
        if recent:
            files = recent
    if not files:
        raise FileNotFoundError(f"没有在 MuseTalk 输出目录找到 mp4：{directory}")
    return max(files, key=lambda p: p.stat().st_mtime)


def build_musetalk_command(
    cfg: MuseTalkConfig,
    inference_yaml: str | Path,
    result_dir: str | Path,
) -> list[str]:
    cmd = [
        *_python_cmd(cfg),
        "-m", "scripts.inference",
        "--inference_config", str(Path(inference_yaml).resolve()),
        "--result_dir", str(Path(result_dir).resolve()),
        "--unet_model_path", cfg.unet_model_path,
        "--unet_config", cfg.unet_config,
        "--version", cfg.version,
        "--extra_margin", str(cfg.extra_margin),
        "--parsing_mode", cfg.parsing_mode,
        "--left_cheek_width", str(cfg.left_cheek_width),
        "--right_cheek_width", str(cfg.right_cheek_width),
        "--batch_size", str(cfg.batch_size),
    ]
    if cfg.use_float16:
        cmd.append("--use_float16")
    if cfg.ffmpeg_path:
        cmd += ["--ffmpeg_path", cfg.ffmpeg_path]
    return cmd


def run_musetalk(
    cfg: MuseTalkConfig,
    inference_yaml: str | Path,
    result_dir: str | Path,
) -> Path:
    result_dir = Path(result_dir)
    result_dir.mkdir(parents=True, exist_ok=True)
    start_ts = time.time()

    cmd = build_musetalk_command(cfg, inference_yaml, result_dir)
    print("\n[MuseTalk]", format_cmd(cmd))
    repo = Path(cfg.repo).resolve()
    cache_dir = repo.parent / ".cache"
    env = os.environ.copy()
    pythonpath_parts = [
        str(repo),
        str(repo / "musetalk" / "utils"),
    ]
    if env.get("PYTHONPATH"):
        pythonpath_parts.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(pythonpath_parts)
    env.setdefault("HF_HOME", str(cache_dir / "huggingface"))
    env.setdefault("MPLCONFIGDIR", str(cache_dir / "matplotlib"))
    env.setdefault("TORCH_HOME", str(cache_dir / "torch"))
    proc = subprocess.run(cmd, cwd=repo, text=True, env=env)
    if proc.returncode != 0:
        raise CommandError(f"MuseTalk 推理失败，返回码：{proc.returncode}")

    return find_newest_mp4(result_dir, after_ts=start_ts)
