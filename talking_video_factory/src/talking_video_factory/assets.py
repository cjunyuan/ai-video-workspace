from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import json
import os
import subprocess
import urllib.parse
import urllib.request

import yaml

from .ffmpeg_utils import ensure_tool, run_cmd


DEFAULT_PROMPT_TEXT = "大家好，这是测试音频。"
DEFAULT_EXAMPLE_TEXT = "大家好，这是一个AI口播视频测试。"

SEARCH_KEYWORDS = [
    "talking head",
    "presenter speaking",
    "person talking to camera",
    "interview close up",
    "face speaking",
    "business presenter talking",
    "woman talking to camera",
    "man talking to camera",
]


class AssetPreparationError(RuntimeError):
    pass


@dataclass
class PreparedAsset:
    source: str
    original_file: str
    final_file: str
    original_url: str = ""
    license_note: str = ""


def prepare_test_assets(config_path: str | Path, source: str = "auto") -> dict:
    source = source.lower()
    if source not in {"auto", "local", "web", "fallback"}:
        raise AssetPreparationError(f"未知 source：{source}，可选 auto/local/web/fallback")

    ensure_tool("ffmpeg")
    ensure_tool("ffprobe")

    config_path = Path(config_path).expanduser().resolve()
    project_root = config_path.parent
    workspace_root = project_root.parent
    assets_dir = project_root / "assets"
    text_dir = project_root / "examples" / "texts"
    assets_dir.mkdir(parents=True, exist_ok=True)
    text_dir.mkdir(parents=True, exist_ok=True)

    avatar: PreparedAsset | None = None
    prompt: PreparedAsset | None = None
    notes: list[str] = []

    if source in {"auto", "local"}:
        avatar = _prepare_local_avatar(project_root, workspace_root, assets_dir, notes)
        prompt = _prepare_local_prompt(project_root, workspace_root, assets_dir, notes)
        if source == "local" and (avatar is None or prompt is None):
            _write_standard_texts(assets_dir, text_dir, DEFAULT_PROMPT_TEXT)
            _write_report(
                assets_dir,
                avatar=avatar,
                prompt=prompt,
                prompt_text=DEFAULT_PROMPT_TEXT,
                notes=notes + ["local source requested but required local media was not found"],
            )
            raise AssetPreparationError("本地未找到完整可用素材，且 --source local 不会生成 fallback。")

    if source in {"auto", "web"} and avatar is None:
        avatar = _prepare_web_avatar(assets_dir, notes)
        if source == "web" and avatar is None:
            notes.append("web source did not produce a usable avatar; fallback will be generated")

    if source == "fallback" or avatar is None:
        avatar = _generate_fallback_avatar(assets_dir)

    if source == "fallback" or prompt is None:
        prompt = _generate_fallback_prompt(assets_dir, DEFAULT_PROMPT_TEXT)

    _write_standard_texts(assets_dir, text_dir, DEFAULT_PROMPT_TEXT)
    _sync_config(config_path, DEFAULT_PROMPT_TEXT)
    return _write_report(
        assets_dir,
        avatar=avatar,
        prompt=prompt,
        prompt_text=DEFAULT_PROMPT_TEXT,
        notes=notes,
    )


def _local_search_dirs(project_root: Path, workspace_root: Path) -> list[Path]:
    return [
        project_root / "assets",
        workspace_root / "MuseTalk" / "assets",
        workspace_root / "MuseTalk" / "testdata",
        workspace_root / "CosyVoice" / "examples",
    ]


def _iter_media_files(dirs: list[Path], suffixes: set[str]) -> list[Path]:
    out: list[Path] = []
    seen: set[Path] = set()
    for directory in dirs:
        if not directory.exists():
            continue
        for path in sorted(directory.rglob("*")):
            resolved = path.resolve()
            if path.is_file() and path.suffix.lower() in suffixes and resolved not in seen:
                out.append(path)
                seen.add(resolved)
    return out


def _prepare_local_avatar(
    project_root: Path,
    workspace_root: Path,
    assets_dir: Path,
    notes: list[str],
) -> PreparedAsset | None:
    for candidate in _iter_media_files(_local_search_dirs(project_root, workspace_root), {".mp4", ".mov", ".mkv"}):
        if _probe_duration(candidate) is None:
            continue
        final = assets_dir / "avatar.mp4"
        _normalize_avatar(candidate, final)
        return PreparedAsset(
            source="local",
            original_file=str(candidate.resolve()),
            final_file=str(final.resolve()),
            license_note="Local project asset reused for technical testing only; verify rights before non-test use.",
        )
    notes.append("no usable local video found in assets, MuseTalk/assets, MuseTalk/testdata, or CosyVoice/examples")
    return None


def _prepare_local_prompt(
    project_root: Path,
    workspace_root: Path,
    assets_dir: Path,
    notes: list[str],
) -> PreparedAsset | None:
    for candidate in _iter_media_files(_local_search_dirs(project_root, workspace_root), {".wav", ".flac", ".mp3", ".m4a"}):
        if _probe_duration(candidate) is None:
            continue
        final = assets_dir / "prompt.wav"
        _normalize_prompt(candidate, final)
        return PreparedAsset(
            source="local",
            original_file=str(candidate.resolve()),
            final_file=str(final.resolve()),
            license_note="Local project audio reused for technical testing only; prompt_text must match the actual speech before real TTS use.",
        )
    notes.append("no usable local prompt audio found in assets, MuseTalk/assets, MuseTalk/testdata, or CosyVoice/examples")
    return None


def _prepare_web_avatar(assets_dir: Path, notes: list[str]) -> PreparedAsset | None:
    pexels_key = os.environ.get("PEXELS_API_KEY", "").strip()
    pixabay_key = os.environ.get("PIXABAY_API_KEY", "").strip()
    if not pexels_key and not pixabay_key:
        notes.append("PEXELS_API_KEY/PIXABAY_API_KEY not configured; web search skipped")
        return None

    originals = assets_dir / "originals"
    originals.mkdir(parents=True, exist_ok=True)
    final = assets_dir / "avatar.mp4"

    if pexels_key:
        asset = _download_from_pexels(pexels_key, originals, final, notes)
        if asset:
            return asset

    if pixabay_key:
        asset = _download_from_pixabay(pixabay_key, originals, final, notes)
        if asset:
            return asset

    return None


def _download_from_pexels(
    api_key: str,
    originals: Path,
    final: Path,
    notes: list[str],
) -> PreparedAsset | None:
    headers = {"Authorization": api_key, "User-Agent": "talking-video-factory/0.1"}
    for keyword in SEARCH_KEYWORDS:
        params = urllib.parse.urlencode({"query": keyword, "per_page": 10, "orientation": "portrait"})
        url = f"https://api.pexels.com/videos/search?{params}"
        try:
            data = _request_json(url, headers=headers)
        except Exception as exc:
            notes.append(f"Pexels request failed for {keyword}: {exc}")
            continue
        for video in data.get("videos", []):
            duration = float(video.get("duration") or 0)
            if duration and (duration < 4 or duration > 30):
                continue
            file_info = _select_video_file(video.get("video_files") or [])
            if not file_info:
                continue
            original = originals / f"pexels_{video.get('id', 'video')}.mp4"
            try:
                _download_file(file_info["link"], original)
                _normalize_avatar(original, final)
            except Exception as exc:
                notes.append(f"Pexels download/normalize failed for {video.get('url', '')}: {exc}")
                continue
            return PreparedAsset(
                source="web",
                original_file=str(original.resolve()),
                final_file=str(final.resolve()),
                original_url=str(video.get("url") or file_info["link"]),
                license_note="Pexels API stock video; local technical testing only. Verify current Pexels License before any reuse.",
            )
    return None


def _download_from_pixabay(
    api_key: str,
    originals: Path,
    final: Path,
    notes: list[str],
) -> PreparedAsset | None:
    for keyword in SEARCH_KEYWORDS:
        params = urllib.parse.urlencode(
            {
                "key": api_key,
                "q": keyword,
                "video_type": "film",
                "safesearch": "true",
                "per_page": 10,
            }
        )
        url = f"https://pixabay.com/api/videos/?{params}"
        try:
            data = _request_json(url)
        except Exception as exc:
            notes.append(f"Pixabay request failed for {keyword}: {exc}")
            continue
        for hit in data.get("hits", []):
            duration = float(hit.get("duration") or 0)
            if duration and (duration < 4 or duration > 30):
                continue
            link = _select_pixabay_video_url(hit.get("videos") or {})
            if not link:
                continue
            original = originals / f"pixabay_{hit.get('id', 'video')}.mp4"
            try:
                _download_file(link, original)
                _normalize_avatar(original, final)
            except Exception as exc:
                notes.append(f"Pixabay download/normalize failed for {hit.get('pageURL', '')}: {exc}")
                continue
            return PreparedAsset(
                source="web",
                original_file=str(original.resolve()),
                final_file=str(final.resolve()),
                original_url=str(hit.get("pageURL") or link),
                license_note="Pixabay API stock video; local technical testing only. Verify current Pixabay Content License before any reuse.",
            )
    return None


def _select_video_file(files: list[dict]) -> dict | None:
    mp4s = [
        item
        for item in files
        if str(item.get("file_type", "")).lower().startswith("video/mp4") and item.get("link")
    ]
    if not mp4s:
        return None
    portrait = [item for item in mp4s if int(item.get("height") or 0) >= int(item.get("width") or 0)]
    candidates = portrait or mp4s
    return sorted(candidates, key=lambda item: int(item.get("width") or 0) * int(item.get("height") or 0), reverse=True)[0]


def _select_pixabay_video_url(videos: dict) -> str:
    candidates = []
    for key in ("large", "medium", "small", "tiny"):
        item = videos.get(key) or {}
        url = item.get("url")
        if url:
            candidates.append((int(item.get("width") or 0) * int(item.get("height") or 0), url))
    if not candidates:
        return ""
    return sorted(candidates, reverse=True)[0][1]


def _request_json(url: str, headers: dict[str, str] | None = None) -> dict:
    request = urllib.request.Request(url, headers=headers or {"User-Agent": "talking-video-factory/0.1"})
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.loads(response.read().decode("utf-8"))


def _download_file(url: str, out: Path) -> Path:
    request = urllib.request.Request(url, headers={"User-Agent": "talking-video-factory/0.1"})
    with urllib.request.urlopen(request, timeout=60) as response:
        out.write_bytes(response.read())
    return out


def _generate_fallback_avatar(assets_dir: Path) -> PreparedAsset:
    final = assets_dir / "avatar.mp4"
    vf = ",".join(
        [
            "drawbox=x=0:y=0:w=720:h=1280:color=0x263647:t=fill",
            "drawbox=x=80:y=900:w=560:h=260:color=0x405268:t=fill",
            "drawbox=x=230:y=250:w=260:h=320:color=0xd8b08c:t=fill",
            "drawbox=x=285:y=360:w=45:h=22:color=0x111827:t=fill",
            "drawbox=x=390:y=360:w=45:h=22:color=0x111827:t=fill",
            "drawbox=x=315:y=485:w=90:h=18:color=0x7a2f2f:t=fill",
            "drawbox=x=260:y=650:w=200:h=250:color=0x172033:t=fill",
            "drawbox=x=120:y=40:w=480:h=6:color=0x7dd3fc:t=fill",
            "drawbox=x=120:y=1234:w=480:h=6:color=0x7dd3fc:t=fill",
            "format=yuv420p",
        ]
    )
    cmd = [
        "ffmpeg",
        "-y",
        "-f",
        "lavfi",
        "-i",
        "color=c=0x263647:s=720x1280:r=25:d=5",
        "-vf",
        vf,
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "23",
        "-movflags",
        "+faststart",
        str(final),
    ]
    run_cmd(cmd)
    return PreparedAsset(
        source="fallback",
        original_file="",
        final_file=str(final.resolve()),
        license_note="Locally generated synthetic test pattern. Not a real person; for ffmpeg/dry-run/smoke tests only.",
    )


def _generate_fallback_prompt(assets_dir: Path, prompt_text: str) -> PreparedAsset:
    final = assets_dir / "prompt.wav"
    cmd = [
        "ffmpeg",
        "-y",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:duration=3",
        "-ar",
        "16000",
        "-ac",
        "1",
        "-c:a",
        "pcm_s16le",
        str(final),
    ]
    run_cmd(cmd)
    (assets_dir / "prompt.txt").write_text(prompt_text + "\n", encoding="utf-8")
    return PreparedAsset(
        source="fallback",
        original_file="",
        final_file=str(final.resolve()),
        license_note="Locally generated sine-wave test audio; prompt_text is a placeholder for technical testing.",
    )


def _normalize_avatar(src: Path, dst: Path) -> Path:
    duration = _target_video_duration(src)
    temp = dst.with_name(dst.stem + ".tmp.mp4")
    cmd = [
        "ffmpeg",
        "-y",
        "-stream_loop",
        "-1",
        "-i",
        str(src),
        "-t",
        f"{duration:.3f}",
        "-vf",
        "fps=25,scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,format=yuv420p",
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "23",
        "-movflags",
        "+faststart",
        str(temp),
    ]
    run_cmd(cmd)
    temp.replace(dst)
    return dst


def _normalize_prompt(src: Path, dst: Path) -> Path:
    duration = _probe_duration(src) or 3.0
    target_duration = min(10.0, max(3.0, duration))
    temp = dst.with_name(dst.stem + ".tmp.wav")
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(src),
        "-t",
        f"{target_duration:.3f}",
        "-af",
        "apad",
        "-ar",
        "16000",
        "-ac",
        "1",
        "-c:a",
        "pcm_s16le",
        str(temp),
    ]
    run_cmd(cmd)
    temp.replace(dst)
    return dst


def _target_video_duration(src: Path) -> float:
    duration = _probe_duration(src) or 5.0
    return min(15.0, max(5.0, duration))


def _probe_duration(path: Path) -> float | None:
    try:
        out = subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "json",
                str(path),
            ],
            text=True,
        )
        value = json.loads(out).get("format", {}).get("duration")
        return float(value) if value is not None else None
    except (OSError, subprocess.CalledProcessError, ValueError, json.JSONDecodeError):
        return None


def _ffprobe_info(path: Path) -> dict:
    try:
        out = subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_format",
                "-show_streams",
                "-of",
                "json",
                str(path),
            ],
            text=True,
        )
        return json.loads(out)
    except (OSError, subprocess.CalledProcessError, json.JSONDecodeError) as exc:
        return {"error": str(exc)}


def _write_standard_texts(assets_dir: Path, text_dir: Path, prompt_text: str) -> None:
    (assets_dir / "prompt.txt").write_text(prompt_text + "\n", encoding="utf-8")
    (text_dir / "001.txt").write_text(DEFAULT_EXAMPLE_TEXT + "\n", encoding="utf-8")


def _sync_config(config_path: Path, prompt_text: str) -> None:
    data: dict
    if config_path.exists():
        data = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    else:
        example = config_path.parent / "config.example.yaml"
        if example.exists():
            data = yaml.safe_load(example.read_text(encoding="utf-8")) or {}
        else:
            data = {}

    cosyvoice = data.setdefault("cosyvoice", {})
    cosyvoice["prompt_audio"] = "assets/prompt.wav"
    cosyvoice["prompt_text"] = prompt_text

    config_path.write_text(
        yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )


def _write_report(
    assets_dir: Path,
    avatar: PreparedAsset | None,
    prompt: PreparedAsset | None,
    prompt_text: str,
    notes: list[str],
) -> dict:
    avatar_final = Path(avatar.final_file) if avatar else assets_dir / "avatar.mp4"
    prompt_final = Path(prompt.final_file) if prompt else assets_dir / "prompt.wav"
    license_notes = []
    if avatar and avatar.license_note:
        license_notes.append(f"avatar: {avatar.license_note}")
    if prompt and prompt.license_note:
        license_notes.append(f"prompt: {prompt.license_note}")

    report = {
        "avatar_source": avatar.source if avatar else "",
        "avatar_original_url": avatar.original_url if avatar else "",
        "avatar_original_file": avatar.original_file if avatar else "",
        "avatar_final_file": str(avatar_final.resolve()),
        "prompt_source": prompt.source if prompt else "",
        "prompt_file": str(prompt_final.resolve()),
        "prompt_text": prompt_text,
        "license_note": " ".join(license_notes),
        "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "ffprobe_info": {
            "avatar": _ffprobe_info(avatar_final) if avatar_final.exists() else {},
            "prompt": _ffprobe_info(prompt_final) if prompt_final.exists() else {},
        },
        "notes": notes,
    }
    report_path = assets_dir / "assets_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report
