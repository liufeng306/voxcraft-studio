"""macOS 原生 Core Audio 录音引擎（支持热插拔刷新与 DJI Mic 2 / 2s 自动优先识别）。"""
from __future__ import annotations

import threading
import time
import wave
from pathlib import Path
from typing import Any

import numpy as np

TARGET_SR = 24000
DJI_KEYWORDS = ("dji", "mic 2", "mic2", "mic mini", "大疆")


def _is_dji_device(name: str) -> bool:
    low = (name or "").lower()
    return any(k in low for k in DJI_KEYWORDS)


class NativeRecorder:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stream: Any = None
        self._frames: list[np.ndarray] = []
        self._recording = False
        self._start_time = 0.0
        self._sample_rate = TARGET_SR
        self._latest_wave: list[float] = [0.0] * 64
        self._latest_level: float = 0.0
        self._error: str = ""

    def list_input_devices(self, refresh: bool = True) -> dict[str, Any]:
        import sounddevice as sd
        with self._lock:
            # 非录音状态下重建 PortAudio 会话，以支持 USB / 蓝牙麦克风热插拔即插即用
            if refresh and not self._recording:
                try:
                    sd._terminate()
                    sd._initialize()
                except Exception:
                    pass

        devices = sd.query_devices()
        try:
            default_in = int(sd.default.device[0])
        except Exception:
            default_in = None

        inputs: list[dict[str, Any]] = []
        dji_found = None
        for idx, d in enumerate(devices):
            if d.get("max_input_channels", 0) > 0:
                name = str(d["name"])
                is_dji = _is_dji_device(name)
                item = {
                    "id": idx,
                    "name": name,
                    "default": idx == default_in,
                    "is_dji": is_dji,
                    "channels": int(d.get("max_input_channels", 1)),
                    "sr": int(d.get("default_samplerate", 48000)),
                }
                if is_dji and dji_found is None:
                    dji_found = item
                inputs.append(item)

        # 若检测到 DJI Mic，置顶并自动推荐选中
        inputs.sort(key=lambda x: (not x["is_dji"], not x["default"], x["id"]))
        recommended_id = dji_found["id"] if dji_found else default_in
        return {
            "devices": inputs,
            "default_id": default_in,
            "recommended_id": recommended_id,
            "dji_connected": dji_found is not None,
            "dji_name": dji_found["name"] if dji_found else "",
        }

    def status(self) -> dict[str, Any]:
        with self._lock:
            elapsed = round(time.time() - self._start_time, 1) if self._recording else 0.0
            return {
                "recording": self._recording,
                "elapsed": elapsed,
                "level": round(self._latest_level, 4),
                "wave": list(self._latest_wave),
                "error": self._error,
            }

    def start(self, device_id: int | None = None) -> dict[str, Any]:
        import sounddevice as sd
        with self._lock:
            if self._recording:
                return self.status()
            self._frames = []
            self._error = ""
            self._latest_wave = [0.0] * 64
            self._latest_level = 0.0

            dev_info = sd.query_devices(device_id, "input")
            sr = int(dev_info.get("default_samplerate", 48000)) or 48000
            self._sample_rate = sr

            def _callback(indata: np.ndarray, frames: int, time_info: Any, status_flags: Any) -> None:
                chunk = indata[:, 0].copy() if indata.ndim > 1 else indata.copy()
                self._frames.append(chunk)
                if len(chunk) >= 64:
                    idxs = np.linspace(0, len(chunk) - 1, 64, dtype=int)
                    self._latest_wave = [round(float(x), 4) for x in chunk[idxs]]
                self._latest_level = float(np.sqrt(np.mean(chunk ** 2))) if len(chunk) else 0.0

            try:
                self._stream = sd.InputStream(
                    device=device_id,
                    samplerate=sr,
                    channels=1,
                    dtype="float32",
                    callback=_callback,
                    blocksize=1024,
                )
                self._stream.start()
                self._recording = True
                self._start_time = time.time()
            except Exception as exc:
                self._error = str(exc)
                self._recording = False
                self._stream = None
                raise RuntimeError(f"无法启动麦克风录音：{exc}") from exc

            return {
                "recording": True,
                "sample_rate": sr,
                "device_name": dev_info.get("name", "默认麦克风"),
            }

    def stop(self, out_wav: Path) -> dict[str, Any]:
        with self._lock:
            if not self._recording and self._stream is None:
                raise RuntimeError("当前未在录音")
            stream = self._stream
            self._stream = None
            self._recording = False
            frames = self._frames
            self._frames = []
            sr = self._sample_rate

        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass

        if not frames:
            raise RuntimeError("未采集到声音，请确认系统麦克风权限已开启")

        audio = np.concatenate(frames).astype(np.float32)
        rms = float(np.sqrt(np.mean(audio ** 2))) if len(audio) else 0.0
        if rms < 0.0005:
            raise RuntimeError("录到的音频完全无声，请在「系统设置 → 隐私与安全性 → 麦克风」中允许「声绘」或确认大疆 Mic 未静音")

        if sr != TARGET_SR and len(audio) > 1:
            new_len = int(round(len(audio) * TARGET_SR / float(sr)))
            audio = np.interp(
                np.linspace(0, len(audio) - 1, new_len),
                np.arange(len(audio)),
                audio,
            ).astype(np.float32)

        peak = float(np.max(np.abs(audio))) if len(audio) else 1.0
        if peak > 0.98:
            audio = audio * (0.98 / peak)

        pcm = (np.clip(audio, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()
        tmp = out_wav.with_suffix(".rec.wav")
        with wave.open(str(tmp), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(TARGET_SR)
            wf.writeframes(pcm)
        tmp.replace(out_wav)
        dur = round(len(audio) / float(TARGET_SR), 3)
        return {"duration": dur, "rms": round(rms, 4)}


recorder = NativeRecorder()
