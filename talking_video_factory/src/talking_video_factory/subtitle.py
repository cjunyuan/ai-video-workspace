from __future__ import annotations

from pathlib import Path
import re


def _format_ts(seconds: float) -> str:
    ms = int(round(seconds * 1000))
    h, rem = divmod(ms, 3600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def split_text(text: str, max_chars: int = 18) -> list[str]:
    text = re.sub(r"\s+", "", text.strip())
    if not text:
        return []

    # 先按强停顿切分，再在长句里按逗号等弱停顿回退，最后才按长度硬切。
    hard_chunks = _split_by_punctuation(text, "。！？!?；;")
    chunks: list[str] = []
    for chunk in hard_chunks:
        if len(chunk) <= max_chars:
            chunks.append(chunk)
            continue
        chunks.extend(_merge_to_limit(_split_by_punctuation(chunk, "，,、：:"), max_chars))

    out: list[str] = []
    for chunk in chunks:
        chunk = chunk.strip("，,、 ")
        while len(chunk) > max_chars:
            out.append(chunk[:max_chars])
            chunk = chunk[max_chars:]
        if chunk:
            out.append(chunk)
    return out


def _split_by_punctuation(text: str, punctuation: str) -> list[str]:
    chunks: list[str] = []
    buf = ""
    for ch in text:
        buf += ch
        if ch in punctuation:
            chunks.append(buf)
            buf = ""
    if buf:
        chunks.append(buf)
    return [c for c in chunks if c]


def _merge_to_limit(chunks: list[str], max_chars: int) -> list[str]:
    out: list[str] = []
    buf = ""
    for chunk in chunks:
        if not buf:
            buf = chunk
        elif len(buf) + len(chunk) <= max_chars:
            buf += chunk
        else:
            out.append(buf)
            buf = chunk
    if buf:
        out.append(buf)
    return out


def write_simple_srt(
    text: str,
    duration: float,
    out: str | Path,
    max_chars: int = 18,
    seconds_per_line: float = 3.0,
) -> Path:
    """没有逐字时间戳时，按文本长度和总时长生成近似字幕。"""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)

    chunks = split_text(text, max_chars=max_chars)
    if not chunks:
        out.write_text("", encoding="utf-8")
        return out

    avg = duration / len(chunks)
    if seconds_per_line > 0 and avg > seconds_per_line:
        avg = seconds_per_line
    lines = []
    t = 0.0
    for i, chunk in enumerate(chunks, start=1):
        start = t
        # 最后一条压到总时长
        end = duration if i == len(chunks) else min(duration, t + avg)
        lines.append(f"{i}\n{_format_ts(start)} --> {_format_ts(end)}\n{chunk}\n")
        t = end

    out.write_text("\n".join(lines), encoding="utf-8")
    return out
