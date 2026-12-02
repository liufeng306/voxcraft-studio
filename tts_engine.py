"""Qwen3-TTS 本地 MLX 模型管理器：支持 CustomVoice / Base-8bit / Base-bf16 懒加载与内存释放。"""
from __future__ import annotations

import gc
import os
import threading
import wave
from pathlib import Path
from typing import Any

import numpy as np

os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
os.environ.setdefault("HF_HUB_OFFLINE", "1")

MODEL_REGISTRY = {
    "custom_voice": {
        "id": "mlx-community/Qwen3-TTS-12Hz-1.7B-CustomVoice-bf16",
        "label": "内置多角色 + 情绪控制 (CustomVoice bf16)",
        "mode": "builtin",
    },
    "clone_8bit": {
        "id": "mlx-community/Qwen3-TTS-12Hz-1.7B-Base-8bit",
        "label": "声音克隆 · 快速省内存 (Base 8-bit)",
        "mode": "clone",
    },
    "clone_bf16": {
        "id": "mlx-community/Qwen3-TTS-12Hz-1.7B-Base-bf16",
        "label": "声音克隆 · 最高音质 (Base bf16)",
        "mode": "clone",
    },
}


class TTSEngine:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._loaded_key: str | None = None
        self._model: Any = None
        self._loading_key: str | None = None
        self._last_error: str = ""

    def status(self) -> dict[str, Any]:
        return {
            "loaded_key": self._loaded_key,
            "loaded_label": MODEL_REGISTRY[self._loaded_key]["label"] if self._loaded_key else "",
            "loading_key": self._loading_key,
            "error": self._last_error,
            "models": MODEL_REGISTRY,
        }

    def unload(self) -> None:
        with self._lock:
            self._unload_locked()

    def _unload_locked(self) -> None:
        if self._model is not None:
            self._model = None
            self._loaded_key = None
            gc.collect()
            try:
                import mlx.core as mx
                mx.clear_cache()
            except Exception:
                pass

    @staticmethod
    def _resolve_model_path(model_id: str) -> str:
        """优先直接定位本地 HF 缓存快照路径，实现纯离线零网络加载。"""
        cache_dir = Path.home() / ".cache" / "huggingface" / "hub" / f"models--{model_id.replace('/', '--')}" / "snapshots"
        if cache_dir.exists():
            snaps = sorted(
                [p for p in cache_dir.iterdir() if p.is_dir() and (p / "config.json").exists()],
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            if snaps:
                return str(snaps[0])
        return model_id

    def _ensure_model_locked(self, model_key: str) -> Any:
        if model_key not in MODEL_REGISTRY:
            raise ValueError(f"未知模型键: {model_key}")
        if self._loaded_key == model_key and self._model is not None:
            return self._model

        # 一次只常驻一个 1.7B 模型，避免占用过多统一内存
        self._unload_locked()
        self._loading_key = model_key
        self._last_error = ""
        try:
            from mlx_audio.tts.utils import load_model
            model_id = MODEL_REGISTRY[model_key]["id"]
            model_path = self._resolve_model_path(model_id)
            self._model = load_model(model_path)
            self._loaded_key = model_key
            return self._model
        except Exception as exc:
            self._last_error = str(exc)
            raise
        finally:
            self._loading_key = None

    @staticmethod
    def _save_wav(audio: np.ndarray, sr: int, path: Path) -> float:
        arr = np.asarray(audio, dtype=np.float32)
        if arr.ndim > 1:
            arr = arr.reshape(-1)
        rms = float(np.sqrt(np.mean(arr ** 2))) if len(arr) else 0.0
        if rms < 0.002:
            raise RuntimeError("生成结果接近静音，请检查台词或参考音频")
        # 温和防削波
        peak = float(np.max(np.abs(arr))) if len(arr) else 1.0
        if peak > 0.98:
            arr = arr * (0.98 / peak)
        pcm = (np.clip(arr, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()
        with wave.open(str(path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(int(sr))
            wf.writeframes(pcm)
        return round(len(arr) / float(sr), 3)

    def synthesize_builtin(
        self,
        text: str,
        speaker: str,
        out_path: Path,
        language: str = "chinese",
        instruct: str = "",
        temperature: float = 0.7,
    ) -> dict[str, Any]:
        text = text.strip()
        if not text:
            raise ValueError("台词不能为空")
        with self._lock:
            model = self._ensure_model_locked("custom_voice")
            kwargs: dict[str, Any] = {
                "text": text,
                "speaker": speaker,
                "language": language or "auto",
                "temperature": float(temperature),
            }
            if instruct.strip():
                kwargs["instruct"] = instruct.strip()
            results = list(model.generate_custom_voice(**kwargs))
            audio, sr = self._concat_results(results)
            duration = self._save_wav(audio, sr, out_path)
            return {"path": str(out_path), "sample_rate": sr, "duration": duration}

    def synthesize_clone(
        self,
        text: str,
        ref_audio: Path,
        ref_text: str,
        out_path: Path,
        clone_model: str = "clone_8bit",
        language: str = "chinese",
        temperature: float = 0.7,
    ) -> dict[str, Any]:
        text = text.strip()
        if not text:
            raise ValueError("台词不能为空")
        if not ref_audio.exists():
            raise FileNotFoundError(f"参考音频不存在: {ref_audio}")
        model_key = clone_model if clone_model in ("clone_8bit", "clone_bf16") else "clone_8bit"
        lang_code = language if language not in ("beijing_dialect", "sichuan_dialect") else "chinese"
        with self._lock:
            model = self._ensure_model_locked(model_key)
            kwargs: dict[str, Any] = {
                "text": text,
                "ref_audio": str(ref_audio),
                "lang_code": lang_code or "auto",
                "temperature": float(temperature),
            }
            if ref_text.strip():
                kwargs["ref_text"] = ref_text.strip()
            results = list(model.generate(**kwargs))
            audio, sr = self._concat_results(results)
            duration = self._save_wav(audio, sr, out_path)
            return {"path": str(out_path), "sample_rate": sr, "duration": duration}

    @staticmethod
    def _concat_results(results: list[Any]) -> tuple[np.ndarray, int]:
        parts: list[np.ndarray] = []
        sr = 24000
        for r in results:
            a = np.asarray(r.audio, dtype=np.float32)
            if a.ndim > 1:
                a = a.reshape(-1)
            parts.append(a)
            sr = int(getattr(r, "sample_rate", None) or getattr(r, "sr", None) or sr)
        if not parts:
            raise RuntimeError("模型未返回有效音频片段")
        return np.concatenate(parts), sr


engine = TTSEngine()
