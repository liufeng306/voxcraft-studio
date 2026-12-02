"""音频处理与声音改造引擎：基于 ffmpeg 的解码、降噪、变调、变速、声线风格预设、整轨拼接与 SRT 导出。"""
from __future__ import annotations

import math
import shutil
import subprocess
import wave
from pathlib import Path
from typing import Any

import numpy as np

SAMPLE_RATE = 24000

FX_PRESETS = [
    {"id": "none", "label": "原声直出", "desc": "不做额外滤镜处理"},
    {"id": "clean", "label": "洁净人声", "desc": "高通去底噪 + 频谱降噪 + 动态均衡"},
    {"id": "broadcast", "label": "专业播音磁性", "desc": "低频温暖增强 + 人声清晰 + 广播压缩"},
    {"id": "podcast", "label": "温暖播客/讲故事", "desc": "柔和中低频 + 贴耳舒适质感"},
    {"id": "radio", "label": "复古电台/对讲机", "desc": "经典窄带无线电通话质感"},
    {"id": "hall", "label": "剧场大厅混响", "desc": "自然空间回响，适合史诗/朗诵"},
    {"id": "bright_kid", "label": "清亮萌音", "desc": "音调上移 + 高频提亮，适合卡通/儿童"},
    {"id": "deep_boss", "label": "沉稳大叔", "desc": "音调下沉 + 低频浑厚，适合解说/角色"},
]


def _ffmpeg() -> str:
    return shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"


def _run_ffmpeg(args: list[str]) -> None:
    cmd = [_ffmpeg(), "-y", "-hide_banner", "-loglevel", "error", *args]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"ffmpeg 处理失败: {err[-260:]}")


def decode_to_wav(src_path: Path, dst_wav: Path, sample_rate: int = SAMPLE_RATE) -> float:
    tmp = dst_wav.with_suffix(".tmp.wav")
    _run_ffmpeg(["-i", str(src_path), "-ac", "1", "-ar", str(sample_rate), "-c:a", "pcm_s16le", str(tmp)])
    tmp.replace(dst_wav)
    return get_wav_duration(dst_wav)


def convert_to_mp3(src_wav: Path, dst_mp3: Path, bitrate: str = "192k") -> None:
    tmp = dst_mp3.with_suffix(".tmp.mp3")
    _run_ffmpeg(["-i", str(src_wav), "-c:a", "libmp3lame", "-b:a", bitrate, str(tmp)])
    tmp.replace(dst_mp3)


def get_wav_duration(wav_path: Path) -> float:
    if not wav_path.exists():
        return 0.0
    try:
        with wave.open(str(wav_path), "rb") as wf:
            frames = wf.getnframes()
            sr = wf.getframerate() or SAMPLE_RATE
            return round(frames / float(sr), 3)
    except Exception:
        return 0.0


def _atempo_chain(factor: float) -> list[str]:
    """将任意速度倍率拆分为合法的 ffmpeg atempo 滤镜链（每级 0.5 ~ 2.0）。"""
    factor = max(0.35, min(3.0, float(factor)))
    if abs(factor - 1.0) < 0.005:
        return []
    filters: list[str] = []
    cur = factor
    while cur > 2.0:
        filters.append("atempo=2.0")
        cur /= 2.0
    while cur < 0.5:
        filters.append("atempo=0.5")
        cur /= 0.5
    filters.append(f"atempo={cur:.4f}")
    return filters


def apply_fx(
    src_wav: Path,
    dst_wav: Path,
    preset: str = "clean",
    pitch_semitones: float = 0.0,
    speed: float = 1.0,
    denoise: bool = False,
    trim_silence: bool = False,
    normalize: bool = True,
    reverb: int = 0,
) -> float:
    """对音频进行声音改造并输出 24kHz 单声道 WAV。"""
    if not src_wav.exists():
        raise FileNotFoundError(f"输入音频不存在: {src_wav}")

    filters: list[str] = []

    # 预设映射为默认附加效果
    extra_pitch = 0.0
    if preset == "clean":
        denoise = True
    elif preset == "broadcast":
        denoise = True
        filters.extend([
            "equalizer=f=130:t=q:w=1.2:g=4.5",
            "equalizer=f=3200:t=q:w=1.4:g=3.0",
            "acompressor=threshold=-20dB:ratio=3.5:attack=15:release=120:makeup=2",
        ])
    elif preset == "podcast":
        denoise = True
        filters.extend([
            "equalizer=f=160:t=q:w=1.2:g=3.0",
            "equalizer=f=5500:t=q:w=1.5:g=1.8",
            "acompressor=threshold=-18dB:ratio=2.5:attack=20:release=150:makeup=1.5",
        ])
    elif preset == "radio":
        filters.extend([
            "highpass=f=320",
            "lowpass=f=3200",
            "acompressor=threshold=-22dB:ratio=5:attack=5:release=80:makeup=3",
        ])
    elif preset == "hall":
        reverb = max(reverb, 45)
    elif preset == "bright_kid":
        extra_pitch = 3.5
        filters.append("equalizer=f=4200:t=q:w=1.4:g=2.5")
    elif preset == "deep_boss":
        extra_pitch = -3.5
        filters.append("equalizer=f=110:t=q:w=1.1:g=4.0")

    pre_filters: list[str] = []
    if denoise:
        pre_filters.extend(["highpass=f=80", "afftdn=nf=-24"])
    if trim_silence:
        pre_filters.append(
            "silenceremove=start_periods=1:start_duration=0.05:start_threshold=-42dB:"
            "stop_periods=-1:stop_duration=0.25:stop_threshold=-42dB"
        )

    total_pitch = max(-8.0, min(8.0, float(pitch_semitones) + extra_pitch))
    pitch_filters: list[str] = []
    if abs(total_pitch) >= 0.1:
        ratio = math.pow(2.0, total_pitch / 12.0)
        new_rate = int(round(SAMPLE_RATE * ratio))
        pitch_filters.append(f"asetrate={new_rate}")
        pitch_filters.append(f"aresample={SAMPLE_RATE}")
        pitch_filters.extend(_atempo_chain(1.0 / ratio))

    speed_filters = _atempo_chain(float(speed))

    post_filters: list[str] = []
    reverb_val = max(0, min(100, int(reverb)))
    if reverb_val > 0:
        decay = round(0.15 + (reverb_val / 100.0) * 0.45, 2)
        post_filters.append(f"aecho=0.85:0.88:55|110:{decay}|{round(decay * 0.65, 2)}")

    if normalize and preset != "none":
        post_filters.append("dynaudnorm=f=150:g=15:p=0.92")

    chain = pre_filters + pitch_filters + speed_filters + filters + post_filters
    tmp = dst_wav.with_suffix(".fx.wav")
    if chain:
        _run_ffmpeg([
            "-i", str(src_wav),
            "-af", ",".join(chain),
            "-ac", "1", "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le",
            str(tmp),
        ])
    else:
        _run_ffmpeg([
            "-i", str(src_wav),
            "-ac", "1", "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le",
            str(tmp),
        ])
    tmp.replace(dst_wav)
    return get_wav_duration(dst_wav)


def _format_srt_time(seconds: float) -> str:
    ms = int(round(max(0.0, seconds) * 1000))
    hrs, rem = divmod(ms, 3_600_000)
    mins, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{ms:03d}"


def merge_segments_with_srt(
    segments: list[dict[str, Any]],
    out_wav: Path,
    out_srt: Path,
    export_mp3: bool = False,
) -> dict[str, Any]:
    """将多段已生成的台词音频按停顿无缝拼接，并同步导出 SRT 字幕。"""
    chunks: list[np.ndarray] = []
    srt_blocks: list[str] = []
    cursor = 0.0

    for idx, seg in enumerate(segments, start=1):
        wav_path = Path(seg["wav_path"])
        if not wav_path.exists():
            continue
        with wave.open(str(wav_path), "rb") as wf:
            sr = wf.getframerate()
            raw = wf.readframes(wf.getnframes())
        arr = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32767.0
        if sr != SAMPLE_RATE and len(arr) > 0:
            # 简单线性重采样兜底，正常情况下全为 24000Hz
            new_len = int(round(len(arr) * SAMPLE_RATE / float(sr)))
            arr = np.interp(np.linspace(0, len(arr) - 1, new_len), np.arange(len(arr)), arr).astype(np.float32)
        dur = len(arr) / float(SAMPLE_RATE)
        start_t = cursor
        end_t = cursor + dur
        chunks.append(arr)

        role = (seg.get("role") or "").strip()
        text = (seg.get("text") or "").strip()
        caption = f"{role}：{text}" if role and role != "旁白" else text
        srt_blocks.append(f"{idx}\n{_format_srt_time(start_t)} --> {_format_srt_time(end_t)}\n{caption}\n")

        pause_s = max(0.0, min(5.0, float(seg.get("pause", 0.35))))
        if pause_s > 0:
            chunks.append(np.zeros(int(round(pause_s * SAMPLE_RATE)), dtype=np.float32))
        cursor = end_t + pause_s

    if not chunks:
        raise RuntimeError("没有可合并的已配音台词，请先至少生成一句台词")

    full = np.concatenate(chunks)
    peak = float(np.max(np.abs(full))) if len(full) else 1.0
    if peak > 0.98:
        full = full * (0.98 / peak)
    pcm = (np.clip(full, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm)

    out_srt.write_text("\n".join(srt_blocks), encoding="utf-8")

    final_audio = out_wav
    if export_mp3:
        mp3_path = out_wav.with_suffix(".mp3")
        convert_to_mp3(out_wav, mp3_path)
        final_audio = mp3_path

    return {
        "audio_path": str(final_audio),
        "audio_name": final_audio.name,
        "srt_path": str(out_srt),
        "srt_name": out_srt.name,
        "duration": round(len(full) / float(SAMPLE_RATE), 2),
        "segment_count": len(srt_blocks),
    }
