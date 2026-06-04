from __future__ import annotations

import argparse
import sys
from pathlib import Path


COMMA_PUNCT = {"，", ","}
COLON_PUNCT = {"：", ":"}
SEMICOLON_PUNCT = {"；", ";"}
SENTENCE_PUNCT = {"。", ".", "！", "!", "？", "?"}
ELLIPSIS_PUNCT = {"…"}
ALL_PAUSE_PUNCT = COMMA_PUNCT | COLON_PUNCT | SEMICOLON_PUNCT | SENTENCE_PUNCT | ELLIPSIS_PUNCT
CLOSING_QUOTES = {"”", "’", "\"", "'", "」", "』", "》", "）", ")", "]", "】"}


def _pause_ms_for_char(ch: str, args: argparse.Namespace) -> int:
    if ch in COMMA_PUNCT:
        return args.pause_comma_ms
    if ch in COLON_PUNCT:
        return args.pause_colon_ms
    if ch in SEMICOLON_PUNCT:
        return args.pause_semicolon_ms
    if ch in SENTENCE_PUNCT:
        return args.pause_sentence_ms
    if ch in ELLIPSIS_PUNCT:
        return args.pause_ellipsis_ms
    return 0


def _effective_char_count(text: str) -> int:
    return sum(1 for ch in text if ch.isalnum())


def _merge_short_segments(segments: list[tuple[str, int]], min_chars: int) -> list[tuple[str, int]]:
    if min_chars <= 0 or len(segments) <= 1:
        return segments

    merged: list[tuple[str, int]] = []
    text_buf = ""
    pause_ms = 0

    for segment_text, segment_pause_ms in segments:
        text_buf += segment_text
        pause_ms = segment_pause_ms
        if _effective_char_count(text_buf) >= min_chars:
            merged.append((text_buf, pause_ms))
            text_buf = ""
            pause_ms = 0

    if text_buf:
        if merged and _effective_char_count(text_buf) < min_chars:
            prev_text, _prev_pause_ms = merged.pop()
            merged.append((prev_text + text_buf, pause_ms))
        else:
            merged.append((text_buf, pause_ms))

    return merged


def _split_text_for_pauses(text: str, args: argparse.Namespace) -> list[tuple[str, int]]:
    segments: list[tuple[str, int]] = []
    buf: list[str] = []
    i = 0

    def flush(pause_ms: int) -> None:
        segment = "".join(buf).strip()
        buf.clear()
        if segment:
            segments.append((segment, pause_ms))

    while i < len(text):
        ch = text[i]
        if ch in "\r\n":
            flush(args.pause_paragraph_ms)
            while i + 1 < len(text) and text[i + 1] in "\r\n":
                i += 1
            i += 1
            continue

        buf.append(ch)
        if ch in {",", "."}:
            prev_ch = text[i - 1] if i > 0 else ""
            next_ch = text[i + 1] if i + 1 < len(text) else ""
            if prev_ch.isdigit() and next_ch.isdigit():
                i += 1
                continue
        if ch in ALL_PAUSE_PUNCT:
            pause_ms = _pause_ms_for_char(ch, args)
            while i + 1 < len(text) and text[i + 1] in ALL_PAUSE_PUNCT:
                i += 1
                ch = text[i]
                buf.append(ch)
                pause_ms = max(pause_ms, _pause_ms_for_char(ch, args))
            while i + 1 < len(text) and text[i + 1] in CLOSING_QUOTES:
                i += 1
                buf.append(text[i])
            flush(pause_ms)
        i += 1

    flush(0)
    segments = _merge_short_segments(segments, args.pause_min_segment_chars)
    if segments:
        text_value, _pause_ms = segments[-1]
        segments[-1] = (text_value, 0)
    return segments or [(text.strip(), 0)]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", required=True, help="CosyVoice repo path")
    parser.add_argument("--model-dir", required=True, help="Model dir relative to repo or absolute")
    parser.add_argument("--mode", choices=["zero_shot", "cross_lingual"], default="zero_shot")
    parser.add_argument("--text", required=True)
    parser.add_argument("--prompt-text", required=True)
    parser.add_argument("--prompt-audio", required=True)
    parser.add_argument("--instruct-prefix", default="You are a helpful assistant.<|endofprompt|>")
    parser.add_argument("--speed", type=float, default=1.0)
    parser.add_argument("--pause-enabled", action="store_true")
    parser.add_argument("--pause-min-segment-chars", type=int, default=24)
    parser.add_argument("--pause-comma-ms", type=int, default=180)
    parser.add_argument("--pause-colon-ms", type=int, default=220)
    parser.add_argument("--pause-semicolon-ms", type=int, default=260)
    parser.add_argument("--pause-sentence-ms", type=int, default=420)
    parser.add_argument("--pause-ellipsis-ms", type=int, default=650)
    parser.add_argument("--pause-paragraph-ms", type=int, default=700)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    if args.speed <= 0:
        raise ValueError("--speed 必须大于 0")
    pause_values = [
        args.pause_comma_ms,
        args.pause_colon_ms,
        args.pause_semicolon_ms,
        args.pause_sentence_ms,
        args.pause_ellipsis_ms,
        args.pause_paragraph_ms,
    ]
    if any(value < 0 for value in pause_values):
        raise ValueError("停顿时长不能小于 0")
    if args.pause_min_segment_chars < 0:
        raise ValueError("--pause-min-segment-chars 不能小于 0")

    repo = Path(args.repo).expanduser().resolve()
    if not repo.exists():
        raise FileNotFoundError(f"CosyVoice repo 不存在：{repo}")

    sys.path.insert(0, str(repo))
    sys.path.insert(0, str(repo / "third_party" / "Matcha-TTS"))

    from cosyvoice.cli.cosyvoice import AutoModel
    import torch
    import torchaudio

    model_dir = Path(args.model_dir)
    if not model_dir.is_absolute():
        model_dir = repo / model_dir

    prompt_audio = Path(args.prompt_audio).expanduser().resolve()
    out = Path(args.out).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)

    cosyvoice = AutoModel(model_dir=str(model_dir))

    # CosyVoice3 zero-shot 示例会在 prompt text 前添加系统前缀。
    prompt_text = args.prompt_text
    if args.mode == "zero_shot" and args.instruct_prefix and not prompt_text.startswith(args.instruct_prefix):
        prompt_text = args.instruct_prefix + prompt_text

    segments = _split_text_for_pauses(args.text, args) if args.pause_enabled else [(args.text, 0)]
    pieces = []
    for index, (segment_text, pause_ms) in enumerate(segments, start=1):
        last = None
        if args.mode == "cross_lingual":
            tts_text = segment_text
            if args.instruct_prefix and not tts_text.startswith(args.instruct_prefix):
                tts_text = args.instruct_prefix + tts_text
            iterator = cosyvoice.inference_cross_lingual(
                tts_text,
                str(prompt_audio),
                stream=False,
                speed=args.speed,
            )
        else:
            iterator = cosyvoice.inference_zero_shot(
                segment_text,
                prompt_text,
                str(prompt_audio),
                stream=False,
                speed=args.speed,
            )

        for item in iterator:
            last = item

        if last is None:
            raise RuntimeError(f"CosyVoice 没有返回音频：segment {index}")

        speech = last["tts_speech"]
        if speech.dim() == 1:
            speech = speech.unsqueeze(0)
        pieces.append(speech)

        silence_samples = int(cosyvoice.sample_rate * pause_ms / 1000)
        if silence_samples > 0:
            pieces.append(
                torch.zeros(
                    (speech.shape[0], silence_samples),
                    dtype=speech.dtype,
                    device=speech.device,
                )
            )

    if not pieces:
        raise RuntimeError("CosyVoice 没有可保存的音频片段。")

    tts_speech = torch.cat(pieces, dim=1).cpu()
    torchaudio.save(str(out), tts_speech, cosyvoice.sample_rate)
    print(f"[OK] saved {out}")


if __name__ == "__main__":
    main()
