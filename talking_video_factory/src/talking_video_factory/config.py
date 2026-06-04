from __future__ import annotations

from pathlib import Path
import yaml
from pydantic import BaseModel, Field


class AutoSpeedConfig(BaseModel):
    enabled: bool = True
    min_speed: float = 0.85
    max_speed: float = 1.20
    min_change: float = 0.05
    fallback_chars_per_second: float = 4.2


class PauseConfig(BaseModel):
    enabled: bool = True
    min_segment_chars: int = 24
    comma_ms: int = 180
    colon_ms: int = 220
    semicolon_ms: int = 260
    sentence_ms: int = 420
    ellipsis_ms: int = 650
    paragraph_ms: int = 700


class CosyVoiceConfig(BaseModel):
    repo: str
    conda_env: str = "cosyvoice"
    python: str = ""
    mode: str = Field(default="zero_shot", pattern="^(zero_shot|cross_lingual)$")
    model_dir: str = "pretrained_models/Fun-CosyVoice3-0.5B"
    prompt_audio: str
    prompt_text: str
    instruct_prefix: str = "You are a helpful assistant.<|endofprompt|>"
    auto_speed: AutoSpeedConfig = Field(default_factory=AutoSpeedConfig)
    pause: PauseConfig = Field(default_factory=PauseConfig)


class MuseTalkConfig(BaseModel):
    repo: str
    conda_env: str = "musetalk"
    python: str = ""
    unet_model_path: str = "models/musetalkV15/unet.pth"
    unet_config: str = "models/musetalkV15/musetalk.json"
    version: str = "v15"
    ffmpeg_path: str = ""
    extra_margin: int = 10
    parsing_mode: str = "jaw"
    left_cheek_width: int = 90
    right_cheek_width: int = 90
    batch_size: int = 8
    use_float16: bool = False


class VideoConfig(BaseModel):
    fps: int = 25
    work_width: int = 720
    work_height: int = 1280
    output_width: int = 1080
    output_height: int = 1920
    output_scale_after_musetalk: bool = True
    mode: str = Field(default="cover", pattern="^(cover|contain)$")
    add_subtitle: bool = True
    overlong_policy: str = Field(default="reject", pattern="^(reject|loop)$")
    max_tts_avatar_ratio: float = Field(default=1.20, gt=0)


class SubtitleConfig(BaseModel):
    max_chars_per_line: int = 18
    seconds_per_line: float = 3.0
    font_name: str = "Arial"
    font_size: int = 56
    primary_color: str = "&H00FFFFFF"
    outline_color: str = "&H00000000"
    outline: int = 2
    margin_v: int = 80


class AppConfig(BaseModel):
    cosyvoice: CosyVoiceConfig
    musetalk: MuseTalkConfig
    video: VideoConfig = VideoConfig()
    subtitle: SubtitleConfig = SubtitleConfig()


def load_config(path: str | Path) -> AppConfig:
    path = Path(path).expanduser().resolve()
    with path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    cfg = AppConfig.model_validate(data)

    # 将相对路径按 config.yaml 所在目录解析，方便使用。
    root = path.parent

    def resolve_if_relative(value: str) -> str:
        p = Path(value).expanduser()
        if p.is_absolute():
            return str(p)
        return str((root / p).resolve())

    cfg.cosyvoice.repo = resolve_if_relative(cfg.cosyvoice.repo)
    cfg.musetalk.repo = resolve_if_relative(cfg.musetalk.repo)
    cfg.cosyvoice.prompt_audio = resolve_if_relative(cfg.cosyvoice.prompt_audio)
    return cfg


def resolve_repo_path(repo: str | Path, value: str | Path) -> Path:
    path = Path(value).expanduser()
    if path.is_absolute():
        return path
    return (Path(repo).expanduser().resolve() / path).resolve()


def subtitle_force_style(cfg: SubtitleConfig) -> str:
    parts = {
        "FontName": cfg.font_name,
        "FontSize": cfg.font_size,
        "PrimaryColour": cfg.primary_color,
        "OutlineColour": cfg.outline_color,
        "Outline": cfg.outline,
        "MarginV": cfg.margin_v,
    }
    return ",".join(f"{key}={value}" for key, value in parts.items())
