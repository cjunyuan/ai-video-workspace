from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
import yaml


def check_cmd(cmd: str) -> None:
    path = shutil.which(cmd)
    if path:
        print(f"[OK] {cmd}: {path}")
    else:
        print(f"[MISS] {cmd}: not found in PATH")


def main():
    check_cmd("ffmpeg")
    check_cmd("ffprobe")
    check_cmd("conda")

    cfg_path = Path("config.yaml")
    if not cfg_path.exists():
        print("[WARN] config.yaml 不存在，请先 cp config.example.yaml config.yaml")
        return

    data = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    for key in ["cosyvoice", "musetalk"]:
        repo = Path(data[key]["repo"])
        if not repo.is_absolute():
            repo = (cfg_path.parent / repo).resolve()
        print(f"[{'OK' if repo.exists() else 'MISS'}] {key}.repo: {repo}")

    prompt = Path(data["cosyvoice"]["prompt_audio"])
    if not prompt.is_absolute():
        prompt = (cfg_path.parent / prompt).resolve()
    print(f"[{'OK' if prompt.exists() else 'MISS'}] prompt_audio: {prompt}")


if __name__ == "__main__":
    main()
