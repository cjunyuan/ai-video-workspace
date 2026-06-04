from __future__ import annotations

import json
import random
import shutil
from pathlib import Path
from enum import Enum
import typer
from rich.console import Console
from rich import print
from rich.table import Table

from .assets import AssetPreparationError, prepare_test_assets
from .commands import format_cmd
from .config import load_config, resolve_repo_path, subtitle_force_style
from .ffmpeg_utils import (
    build_convert_audio_command,
    build_finalize_video_command,
    build_normalize_avatar_command,
    CommandError,
    probe_video_info,
)
from .musetalk import build_musetalk_command, write_musetalk_config
from .pipeline import build_one, calculate_text_length_speed, slugify, work_dir_for, write_metadata
from .tts_cosyvoice import build_cosyvoice_command

app = typer.Typer(help="Generate talking-head videos with CosyVoice + MuseTalk.")
console = Console()


class PrepareSource(str, Enum):
    auto = "auto"
    local = "local"
    web = "web"
    fallback = "fallback"


def _project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _read_text(text: str | None, text_file: Path | None) -> str:
    if text_file:
        return text_file.read_text(encoding="utf-8").strip()
    if text:
        return text.strip()
    raise typer.BadParameter("必须提供 --text 或 --text-file")


def _select_avatar(avatar: Path | None, avatar_dir: Path | None) -> Path:
    if avatar:
        selected = avatar.expanduser().resolve()
    elif avatar_dir:
        directory = avatar_dir.expanduser().resolve()
        files = sorted(p for p in directory.glob("*.mp4") if p.is_file())
        if not files:
            raise typer.BadParameter(f"avatar-dir 下没有 mp4 文件：{directory}")
        selected = random.choice(files)
    else:
        raise typer.BadParameter("必须提供 --avatar 或 --avatar-dir")

    if not selected.exists():
        raise typer.BadParameter(f"人物模板视频不存在：{selected}")
    return selected


def _filter_text_files(files: list[Path], start: str | None, limit: int | None) -> list[Path]:
    if start:
        files = [path for path in files if path.stem >= start]
    if limit is not None:
        files = files[:limit]
    return files


def _report_row(table: Table, status: str, item: str, value: str, detail: str = "") -> bool:
    colors = {"OK": "green", "MISS": "red", "SKIP": "yellow"}
    color = colors.get(status, "white")
    table.add_row(f"[{color}]{status}[/{color}]", item, value, detail)
    return status != "MISS"


def _print_path_check(label: str, path: Path, should_exist: bool = True) -> None:
    exists = path.exists()
    if should_exist:
        status = "[green]OK[/green]" if exists else "[red]MISS[/red]"
    else:
        status = "[green]OK[/green]"
    console.print(f"{status} {label}: {path}")


@app.command("prepare-assets")
def prepare_assets(
    config: Path = typer.Option(Path("config.yaml"), "--config", "-c", help="配置文件路径"),
    source: PrepareSource = typer.Option(
        PrepareSource.auto,
        "--source",
        help="素材来源：auto=local->web->fallback，local=只找本地，web=尝试公开素材 API，fallback=直接生成",
    ),
):
    """准备本地测试素材，并写入 assets/assets_report.json。"""
    try:
        report = prepare_test_assets(config, source.value)
    except AssetPreparationError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc

    table = Table(title="prepared test assets")
    table.add_column("Item", no_wrap=True)
    table.add_column("Source", no_wrap=True)
    table.add_column("File")
    table.add_row("avatar", report["avatar_source"], report["avatar_final_file"])
    table.add_row("prompt", report["prompt_source"], report["prompt_file"])
    table.add_row("prompt_text", "-", report["prompt_text"])
    table.add_row("report", "-", str(Path(config).expanduser().resolve().parent / "assets" / "assets_report.json"))
    console.print(table)

    for note in report.get("notes", []):
        console.print(f"[yellow]NOTE[/yellow] {note}")


@app.command()
def doctor(
    config: Path = typer.Option(Path("config.yaml"), "--config", "-c", help="配置文件路径"),
    avatar: Path | None = typer.Option(None, "--avatar", "-a", help="可选：检查人物模板视频信息"),
):
    """检查本机命令、外部仓库、模型和关键素材路径。"""
    cfg = load_config(config)
    project_root = _project_root()
    table = Table(title="talking-video-factory doctor")
    table.add_column("Status", no_wrap=True)
    table.add_column("Item", no_wrap=True)
    table.add_column("Path / Value")
    table.add_column("Detail")

    ok = True

    for tool in ["ffmpeg", "ffprobe"]:
        found = shutil.which(tool)
        ok = _report_row(table, "OK" if found else "MISS", tool, found or "not found in PATH") and ok

    conda = shutil.which("conda") or shutil.which("conda.bat")
    ok = _report_row(table, "OK" if conda else "MISS", "conda", conda or "not found in PATH") and ok

    wrapper = project_root / "scripts" / "cosyvoice_infer.py"
    ok = _report_row(table, "OK" if wrapper.exists() else "MISS", "cosyvoice wrapper", str(wrapper)) and ok

    cosy_repo = Path(cfg.cosyvoice.repo)
    muse_repo = Path(cfg.musetalk.repo)
    ok = _report_row(table, "OK" if cosy_repo.exists() else "MISS", "CosyVoice repo", str(cosy_repo)) and ok
    ok = _report_row(table, "OK" if muse_repo.exists() else "MISS", "MuseTalk repo", str(muse_repo)) and ok

    cosy_model = resolve_repo_path(cfg.cosyvoice.repo, cfg.cosyvoice.model_dir)
    muse_unet = resolve_repo_path(cfg.musetalk.repo, cfg.musetalk.unet_model_path)
    muse_json = resolve_repo_path(cfg.musetalk.repo, cfg.musetalk.unet_config)
    prompt_audio = Path(cfg.cosyvoice.prompt_audio)

    ok = _report_row(table, "OK" if cosy_model.exists() else "MISS", "CosyVoice model_dir", str(cosy_model)) and ok
    ok = _report_row(table, "OK" if muse_unet.exists() else "MISS", "MuseTalk unet.pth", str(muse_unet)) and ok
    ok = _report_row(table, "OK" if muse_json.exists() else "MISS", "MuseTalk musetalk.json", str(muse_json)) and ok
    ok = _report_row(table, "OK" if prompt_audio.exists() else "MISS", "prompt_audio", str(prompt_audio)) and ok

    if avatar:
        avatar_path = avatar.expanduser().resolve()
        if avatar_path.exists():
            detail = ""
            if shutil.which("ffprobe"):
                try:
                    info = probe_video_info(avatar_path)
                    size = f"{info.get('width', '?')}x{info.get('height', '?')}"
                    fps = info.get("r_frame_rate", "?")
                    duration = info.get("duration", "?")
                    detail = f"{size}, fps={fps}, duration={duration}"
                except Exception as exc:
                    detail = f"ffprobe 读取失败：{exc}"
            ok = _report_row(table, "OK", "avatar", str(avatar_path), detail) and ok
        else:
            ok = _report_row(table, "MISS", "avatar", str(avatar_path)) and ok
    else:
        _report_row(table, "SKIP", "avatar", "未提供 --avatar", "需要时可加 --avatar assets/avatar.mp4")

    console.print(table)
    if not ok:
        raise typer.Exit(1)


@app.command("dry-run")
def dry_run(
    config: Path = typer.Option(Path("config.yaml"), "--config", "-c", help="配置文件路径"),
    avatar: Path | None = typer.Option(None, "--avatar", "-a", help="人物模板视频"),
    avatar_dir: Path | None = typer.Option(None, "--avatar-dir", help="人物模板视频目录，随机选择 mp4"),
    text: str | None = typer.Option(None, "--text", "-t", help="输入文案"),
    text_file: Path | None = typer.Option(None, "--text-file", help="输入文案 txt"),
    out: Path | None = typer.Option(None, "--out", "-o", help="预览输出路径，默认 outputs/<task>.mp4"),
    task_name: str | None = typer.Option(None, "--task-name", help="work 子目录名，默认取 text-file 文件名"),
    bbox_shift: int | None = typer.Option(None, "--bbox-shift", help="MuseTalk 嘴部框调整，例如 -7"),
):
    """只检查路径和打印命令，不调用 CosyVoice / MuseTalk / ffmpeg 生成视频。"""
    cfg = load_config(config)
    final_text = _read_text(text, text_file)
    selected_avatar = _select_avatar(avatar, avatar_dir)
    project_root = _project_root()

    name = task_name or (text_file.stem if text_file else slugify(final_text[:30]))
    work = work_dir_for(project_root, name)
    work.mkdir(parents=True, exist_ok=True)

    raw_tts_wav = work / "tts_raw.wav"
    tts_wav = work / "tts_16k.wav"
    avatar_loop = work / "avatar_loop.mp4"
    musetalk_yaml = work / "musetalk.yaml"
    musetalk_result_dir = work / "musetalk_result"
    subtitle_srt = work / "subtitle.srt"
    final_out = (out or Path("outputs") / f"{name}.mp4").expanduser().resolve()
    final_out.parent.mkdir(parents=True, exist_ok=True)
    musetalk_result_dir.mkdir(parents=True, exist_ok=True)

    wrapper = project_root / "scripts" / "cosyvoice_infer.py"
    write_musetalk_config(avatar_loop, tts_wav, musetalk_yaml, bbox_shift=bbox_shift)

    console.print("\n[bold]Dry-run checks[/bold]")
    _print_path_check("CosyVoice repo", Path(cfg.cosyvoice.repo))
    _print_path_check("MuseTalk repo", Path(cfg.musetalk.repo))
    _print_path_check("CosyVoice wrapper", wrapper)
    _print_path_check("CosyVoice model_dir", resolve_repo_path(cfg.cosyvoice.repo, cfg.cosyvoice.model_dir))
    _print_path_check("MuseTalk unet.pth", resolve_repo_path(cfg.musetalk.repo, cfg.musetalk.unet_model_path))
    _print_path_check("MuseTalk musetalk.json", resolve_repo_path(cfg.musetalk.repo, cfg.musetalk.unet_config))
    _print_path_check("prompt_audio", Path(cfg.cosyvoice.prompt_audio))
    _print_path_check("avatar", selected_avatar)
    _print_path_check("work dir", work, should_exist=False)
    _print_path_check("output dir", final_out.parent, should_exist=False)

    preview_duration = 10.0
    result_video_placeholder = musetalk_result_dir / "latest_musetalk_output.mp4"
    preview_speed = 1.0
    speed_preview_info = None
    if cfg.cosyvoice.auto_speed.enabled:
        speed_preview_info = calculate_text_length_speed(cfg, final_text, selected_avatar)
        calculated_speed = float(speed_preview_info["calculated_speed"])
        if (
            speed_preview_info["text_units"] > 0
            and abs(calculated_speed - 1.0) >= cfg.cosyvoice.auto_speed.min_change
            and cfg.cosyvoice.auto_speed.min_speed <= calculated_speed <= cfg.cosyvoice.auto_speed.max_speed
        ):
            preview_speed = calculated_speed

    commands = [
        ("CosyVoice", build_cosyvoice_command(cfg.cosyvoice, final_text, raw_tts_wav, wrapper, speed=preview_speed)),
        ("ffmpeg audio 16k", build_convert_audio_command(raw_tts_wav, tts_wav)),
        (
            "ffmpeg avatar loop",
            build_normalize_avatar_command(
                selected_avatar,
                avatar_loop,
                duration=preview_duration,
                fps=cfg.video.fps,
                width=cfg.video.work_width,
                height=cfg.video.work_height,
                mode=cfg.video.mode,
            ),
        ),
        ("MuseTalk", build_musetalk_command(cfg.musetalk, musetalk_yaml, musetalk_result_dir)),
        (
            "ffmpeg finalize",
            build_finalize_video_command(
                result_video_placeholder,
                final_out,
                width=cfg.video.output_width,
                height=cfg.video.output_height,
                mode=cfg.video.mode,
                subtitle=subtitle_srt if cfg.video.add_subtitle else None,
                force_style=subtitle_force_style(cfg.subtitle),
            ),
        ),
    ]

    console.print("\n[bold]Command preview[/bold]")
    console.print(
        "[yellow]说明：avatar loop 命令中的 10.000 秒只是 dry-run 占位；"
        "真实运行会使用 max(TTS 音频时长, 模板视频时长)。"
        "如果 TTS 短于模板，会在音频末尾补静音，避免裁短模板动作。[/yellow]"
    )
    console.print(
        "[yellow]说明：MuseTalk 工作尺寸使用 "
        f"{cfg.video.work_width}x{cfg.video.work_height}；"
        f"最终输出尺寸使用 {cfg.video.output_width}x{cfg.video.output_height}，"
        "在 MuseTalk 后整体缩放。[/yellow]"
    )
    console.print(
        "[yellow]说明：真实运行会在 TTS 后检查时长；"
        f"overlong_policy={cfg.video.overlong_policy}，"
        f"max_tts_avatar_ratio={cfg.video.max_tts_avatar_ratio:.2f}。"
        "若 TTS 超过模板允许时长，会在 MuseTalk 前拒绝。[/yellow]"
    )
    if speed_preview_info:
        console.print(
            "[yellow]说明：真实运行会按 文本有效字数/模板视频时长 估算 CosyVoice speed，"
            f"在 {cfg.cosyvoice.auto_speed.min_speed:.2f}-{cfg.cosyvoice.auto_speed.max_speed:.2f} "
            "范围内自动应用。[/yellow]"
        )
        console.print(
            "[yellow]本次估算："
            f"字数={speed_preview_info['text_units']}，"
            f"模板={speed_preview_info['avatar_duration']:.3f}s，"
            f"标点停顿={speed_preview_info['estimated_pause_duration']:.3f}s，"
            f"参考语速={speed_preview_info['reference_chars_per_second']:.3f}字/秒，"
            f"计算speed={speed_preview_info['calculated_speed']:.3f}，"
            f"预览应用speed={preview_speed:.3f}。[/yellow]"
        )
    for label, cmd in commands:
        console.print(f"\n[cyan]{label}[/cyan]\n{format_cmd(cmd)}")
    console.print(f"\n[green]已生成 MuseTalk 配置预览：{musetalk_yaml}[/green]")


@app.command()
def single(
    config: Path = typer.Option(Path("config.yaml"), "--config", "-c", help="配置文件路径"),
    avatar: Path | None = typer.Option(None, "--avatar", "-a", help="人物模板视频"),
    avatar_dir: Path | None = typer.Option(None, "--avatar-dir", help="人物模板视频目录，随机选择 mp4"),
    text: str | None = typer.Option(None, "--text", "-t", help="输入文案"),
    text_file: Path | None = typer.Option(None, "--text-file", help="输入文案 txt"),
    out: Path = typer.Option(..., "--out", "-o", help="输出 mp4"),
    bbox_shift: int | None = typer.Option(None, "--bbox-shift", help="MuseTalk 嘴部框调整，例如 -7"),
):
    """生成单条口播视频。"""
    cfg = load_config(config)
    final_text = _read_text(text, text_file)
    selected_avatar = _select_avatar(avatar, avatar_dir)
    project_root = _project_root()
    try:
        result = build_one(
            cfg=cfg,
            avatar=selected_avatar,
            text=final_text,
            out=out,
            project_root=project_root,
            bbox_shift=bbox_shift,
            text_file=text_file,
        )
    except CommandError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc
    print(f"[green]生成完成：{result}[/green]")


@app.command()
def batch(
    config: Path = typer.Option(Path("config.yaml"), "--config", "-c", help="配置文件路径"),
    avatar: Path | None = typer.Option(None, "--avatar", "-a", help="人物模板视频"),
    avatar_dir: Path | None = typer.Option(None, "--avatar-dir", help="人物模板视频目录，随机选择 mp4"),
    text_dir: Path = typer.Option(..., "--text-dir", help="文案目录，读取 *.txt"),
    out_dir: Path = typer.Option(Path("outputs"), "--out-dir", "-o", help="输出目录"),
    start: str | None = typer.Option(None, "--start", help="从指定文件名 stem 开始，例如 001"),
    limit: int | None = typer.Option(None, "--limit", help="最多处理多少条"),
    skip_existing: bool = typer.Option(False, "--skip-existing", help="输出已存在时跳过"),
    bbox_shift: int | None = typer.Option(None, "--bbox-shift", help="MuseTalk 嘴部框调整，例如 -7"),
):
    """批量生成口播视频。"""
    cfg = load_config(config)
    project_root = _project_root()
    out_dir.mkdir(parents=True, exist_ok=True)

    files = _filter_text_files(sorted(text_dir.glob("*.txt")), start=start, limit=limit)
    if not files:
        raise typer.BadParameter(f"目录下没有 txt 文件：{text_dir}")

    success = 0
    failed = 0
    skipped = 0
    failed_tasks: list[dict] = []
    metadata_rows: list[dict] = []

    for f in files:
        task_name = f.stem
        out = out_dir / f"{f.stem}.mp4"
        work = work_dir_for(project_root, task_name)
        selected_avatar: Path | None = None

        if skip_existing and out.exists():
            skipped += 1
            row = {
                "text_file": str(f.expanduser().resolve()),
                "avatar_file": "",
                "output_file": str(out.expanduser().resolve()),
                "duration": None,
                "status": "skipped",
            }
            write_metadata(work, row)
            metadata_rows.append(row)
            print(f"\n[yellow]跳过已存在：{out}[/yellow]")
            continue

        try:
            selected_avatar = _select_avatar(avatar, avatar_dir)
            text = f.read_text(encoding="utf-8").strip()
            print(f"\n[cyan]开始生成：{f.name} -> {out}[/cyan]")
            print(f"[cyan]使用模板：{selected_avatar}[/cyan]")
            build_one(
                cfg=cfg,
                avatar=selected_avatar,
                text=text,
                out=out,
                project_root=project_root,
                task_name=task_name,
                bbox_shift=bbox_shift,
                text_file=f,
            )
            success += 1
            metadata_path = work / "metadata.json"
            if metadata_path.exists():
                metadata_rows.append(json.loads(metadata_path.read_text(encoding="utf-8")))
        except Exception as exc:
            failed += 1
            metadata_path = work / "metadata.json"
            row = None
            if metadata_path.exists():
                try:
                    row = json.loads(metadata_path.read_text(encoding="utf-8"))
                except Exception:
                    row = None
            if not row:
                row = {
                    "text_file": str(f.expanduser().resolve()),
                    "avatar_file": str(selected_avatar) if selected_avatar else "",
                    "output_file": str(out.expanduser().resolve()),
                    "duration": None,
                    "status": "failed",
                    "error": str(exc),
                }
                write_metadata(work, row)
            failed_tasks.append(row)
            metadata_rows.append(row)
            if row.get("status") == "rejected":
                print(f"[red]任务拒绝但会继续：{f.name}：{exc}[/red]")
            else:
                print(f"[red]任务失败但会继续：{f.name}：{exc}[/red]")

    (out_dir / "metadata.json").write_text(
        json.dumps(metadata_rows, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (out_dir / "failed_tasks.json").write_text(
        json.dumps(failed_tasks, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(
        f"[green]批量生成完成：成功 {success}，失败 {failed}，跳过 {skipped}。"
        f"输出目录：{out_dir}[/green]"
    )


if __name__ == "__main__":
    app()
