"""配音工作台本地 HTTP API 服务。"""
from __future__ import annotations

import json
import mimetypes
import subprocess
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import audio_fx
import store
from recorder import recorder
from tts_engine import engine

WEB_DIR = Path(__file__).resolve().parent / "web"

# 批量台词配音任务状态
_batch_lock = threading.Lock()
_batch_state: dict[str, Any] = {
    "running": False,
    "cancel": False,
    "project_id": "",
    "total": 0,
    "done": 0,
    "current_line_id": "",
    "current_text": "",
    "error": "",
}


def _safe_filename(name: str) -> str:
    return Path(name).name


def _synthesize_line_core(line: dict[str, Any], clone_model: str = "clone_8bit") -> dict[str, Any]:
    """合成单句台词并应用语速与后期音效，返回生成结果。"""
    text = (line.get("text") or "").strip()
    if not text:
        raise ValueError("台词内容为空")

    voice_type = line.get("voice_type", "builtin")
    voice_id = line.get("voice_id", "serena")
    language = line.get("language", "chinese")
    instruct = line.get("instruct", "")
    speed = float(line.get("speed", 1.0) or 1.0)
    fx_preset = line.get("fx_preset", "none") or "none"
    temperature = float(line.get("temperature", 0.7) or 0.7)

    stamp = time.strftime("%m%d_%H%M%S")
    line_id = (line.get("id") or "line").replace("/", "_")
    raw_wav = store.LAB_DIR / f"raw_{line_id}_{stamp}.wav"
    out_name = f"台词_{line_id}_{stamp}.wav"
    out_wav = store.OUTPUTS_DIR / out_name

    if voice_type == "clone":
        voice = store.get_custom_voice(voice_id)
        if not voice:
            raise RuntimeError("所选克隆音色不存在，请先在音色库或录音室创建")
        ref_path = store.VOICES_DIR / voice["audio_file"]
        engine.synthesize_clone(
            text=text,
            ref_audio=ref_path,
            ref_text=voice.get("ref_text", ""),
            out_path=raw_wav,
            clone_model=clone_model,
            language=language,
            temperature=temperature,
        )
    else:
        engine.synthesize_builtin(
            text=text,
            speaker=voice_id,
            out_path=raw_wav,
            language=language,
            instruct=instruct,
            temperature=temperature,
        )

    need_fx = fx_preset != "none" or abs(speed - 1.0) >= 0.02
    if need_fx:
        dur = audio_fx.apply_fx(
            raw_wav,
            out_wav,
            preset=fx_preset,
            speed=speed,
            normalize=(fx_preset != "none"),
        )
    else:
        raw_wav.replace(out_wav)
        dur = audio_fx.get_wav_duration(out_wav)

    if raw_wav.exists():
        raw_wav.unlink(missing_ok=True)

    return {
        "audio_file": out_name,
        "url": f"/api/audio/outputs/{urllib.parse.quote(out_name)}",
        "duration": dur,
    }


def _run_batch_worker(project_id: str, clone_model: str, only_missing: bool) -> None:
    try:
        proj = store.get_project(project_id)
        lines = proj.get("lines", [])
        targets = [
            (i, ln) for i, ln in enumerate(lines)
            if (ln.get("text") or "").strip() and (not only_missing or not ln.get("audio_file"))
        ]
        with _batch_lock:
            _batch_state["total"] = len(targets)
            _batch_state["done"] = 0
            _batch_state["error"] = ""

        for idx, line in targets:
            with _batch_lock:
                if _batch_state["cancel"]:
                    break
                _batch_state["current_line_id"] = line.get("id", "")
                _batch_state["current_text"] = (line.get("text") or "")[:36]

            res = _synthesize_line_core(line, clone_model=clone_model)
            lines[idx]["audio_file"] = res["audio_file"]
            lines[idx]["duration"] = res["duration"]
            store.save_project(project_id, lines=lines)

            with _batch_lock:
                _batch_state["done"] += 1
    except Exception as exc:
        with _batch_lock:
            _batch_state["error"] = str(exc)
    finally:
        with _batch_lock:
            _batch_state["running"] = False
            _batch_state["current_line_id"] = ""
            _batch_state["current_text"] = ""


class StudioHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args: Any) -> None:
        pass

    def _send_bytes(self, code: int, ctype: str, body: bytes) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, code: int, data: Any) -> None:
        self._send_bytes(code, "application/json; charset=utf-8", json.dumps(data, ensure_ascii=False).encode("utf-8"))

    def _read_body(self) -> bytes:
        n = int(self.headers.get("Content-Length", 0) or 0)
        return self.rfile.read(n) if n > 0 else b""

    def _read_json(self) -> dict[str, Any]:
        raw = self._read_body()
        return json.loads(raw.decode("utf-8")) if raw else {}

    def _serve_file(self, path: Path) -> None:
        if not path.exists() or not path.is_file():
            self._send_bytes(404, "text/plain; charset=utf-8", b"Not Found")
            return
        ctype = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        self._send_bytes(200, ctype, path.read_bytes())

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        try:
            if path == "/" or path == "/index.html":
                self._serve_file(WEB_DIR / "index.html")
            elif path in ("/style.css", "/app.js"):
                self._serve_file(WEB_DIR / path.lstrip("/"))
            elif path == "/icon.png":
                self._serve_file(Path(__file__).resolve().parent / "icon_preview.png")
            elif path == "/api/bootstrap":
                store.ensure_dirs()
                lab_raw = store.LAB_DIR / "lab_raw.wav"
                lab_fx = store.LAB_DIR / "lab_fx.wav"
                self._send_json(200, {
                    "builtin_speakers": store.BUILTIN_SPEAKERS,
                    "languages": store.SUPPORTED_LANGUAGES,
                    "instruct_presets": store.INSTRUCT_PRESETS,
                    "fx_presets": audio_fx.FX_PRESETS,
                    "custom_voices": store.list_custom_voices(),
                    "projects": store.list_projects(),
                    "outputs": store.list_outputs(),
                    "legacy_samples": store.list_legacy_samples(),
                    "model_status": engine.status(),
                    "batch": dict(_batch_state),
                    "lab": {
                        "has_raw": lab_raw.exists(),
                        "raw_duration": audio_fx.get_wav_duration(lab_raw) if lab_raw.exists() else 0.0,
                        "has_fx": lab_fx.exists(),
                        "fx_duration": audio_fx.get_wav_duration(lab_fx) if lab_fx.exists() else 0.0,
                    },
                    "data_root": str(store.DATA_ROOT),
                })
            elif path == "/api/status":
                self._send_json(200, {
                    "model_status": engine.status(),
                    "batch": dict(_batch_state),
                })
            elif path == "/api/lab/rec/devices":
                self._send_json(200, recorder.list_input_devices())
            elif path == "/api/lab/rec/status":
                self._send_json(200, recorder.status())
            elif path.startswith("/api/projects/"):
                pid = urllib.parse.unquote(path.split("/api/projects/", 1)[1])
                self._send_json(200, store.get_project(pid))
            elif path == "/api/outputs":
                self._send_json(200, {"outputs": store.list_outputs()})
            elif path == "/api/voices":
                self._send_json(200, {"custom_voices": store.list_custom_voices()})
            elif path.startswith("/api/audio/"):
                parts = path.split("/api/audio/", 1)[1].split("/", 1)
                if len(parts) != 2:
                    self._send_bytes(404, "text/plain", b"bad audio path")
                    return
                scope, fname = parts[0], _safe_filename(urllib.parse.unquote(parts[1]))
                base_map = {
                    "lab": store.LAB_DIR,
                    "voices": store.VOICES_DIR,
                    "outputs": store.OUTPUTS_DIR,
                }
                base = base_map.get(scope)
                if not base:
                    self._send_bytes(404, "text/plain", b"unknown scope")
                    return
                self._serve_file(base / fname)
            elif path == "/favicon.ico":
                self._send_bytes(204, "text/plain", b"")
            else:
                self._send_bytes(404, "text/plain", b"Not Found")
        except Exception as exc:
            self._send_json(500, {"error": str(exc)})

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        try:
            if path == "/api/model/unload":
                engine.unload()
                self._send_json(200, {"ok": True, "model_status": engine.status()})

            # ---------- 录音与声音改造 ----------
            elif path == "/api/lab/rec/start":
                store.ensure_dirs()
                data = self._read_json()
                dev_id = data.get("device_id")
                res = recorder.start(int(dev_id) if dev_id is not None and dev_id != "" else None)
                self._send_json(200, {"ok": True, **res})

            elif path == "/api/lab/rec/stop":
                store.ensure_dirs()
                raw_wav = store.LAB_DIR / "lab_raw.wav"
                res = recorder.stop(raw_wav)
                self._send_json(200, {
                    "ok": True,
                    "duration": res["duration"],
                    "url": f"/api/audio/lab/lab_raw.wav?t={int(time.time() * 1000)}",
                })

            elif path == "/api/open_mic_settings":
                subprocess.Popen(["open", "x-apple.systempreferences:com.apple.preference.security?Privacy_Microphone"])
                self._send_json(200, {"ok": True})

            elif path == "/api/open_bt_settings":
                subprocess.Popen(["open", "x-apple.systempreferences:com.apple.BluetoothSettings"])
                self._send_json(200, {"ok": True})

            elif path == "/api/lab/upload":
                store.ensure_dirs()
                raw = self._read_body()
                if not raw:
                    raise ValueError("音频数据为空")
                tmp_in = store.LAB_DIR / "lab_upload.bin"
                tmp_in.write_bytes(raw)
                raw_wav = store.LAB_DIR / "lab_raw.wav"
                dur = audio_fx.decode_to_wav(tmp_in, raw_wav)
                self._send_json(200, {
                    "ok": True,
                    "duration": dur,
                    "url": f"/api/audio/lab/lab_raw.wav?t={int(time.time() * 1000)}",
                })

            elif path == "/api/lab/import_sample":
                data = self._read_json()
                sample_name = _safe_filename(data.get("name", ""))
                src = store.HOME / "tts_samples" / sample_name
                if not src.exists():
                    raise FileNotFoundError(f"未找到样本文件: {sample_name}")
                raw_wav = store.LAB_DIR / "lab_raw.wav"
                dur = audio_fx.decode_to_wav(src, raw_wav)
                self._send_json(200, {
                    "ok": True,
                    "duration": dur,
                    "url": f"/api/audio/lab/lab_raw.wav?t={int(time.time() * 1000)}",
                })

            elif path == "/api/lab/process":
                data = self._read_json()
                raw_wav = store.LAB_DIR / "lab_raw.wav"
                if not raw_wav.exists():
                    raise RuntimeError("请先录音或上传音频素材")
                fx_wav = store.LAB_DIR / "lab_fx.wav"
                dur = audio_fx.apply_fx(
                    raw_wav,
                    fx_wav,
                    preset=data.get("preset", "clean"),
                    pitch_semitones=float(data.get("pitch", 0.0) or 0.0),
                    speed=float(data.get("speed", 1.0) or 1.0),
                    denoise=bool(data.get("denoise", False)),
                    trim_silence=bool(data.get("trim_silence", False)),
                    normalize=bool(data.get("normalize", True)),
                    reverb=int(data.get("reverb", 0) or 0),
                )
                self._send_json(200, {
                    "ok": True,
                    "duration": dur,
                    "url": f"/api/audio/lab/lab_fx.wav?t={int(time.time() * 1000)}",
                })

            elif path == "/api/lab/save_output":
                data = self._read_json()
                use_fx = bool(data.get("use_fx", True))
                fmt = (data.get("format") or "wav").lower()
                src = store.LAB_DIR / ("lab_fx.wav" if use_fx else "lab_raw.wav")
                if not src.exists():
                    src = store.LAB_DIR / "lab_raw.wav"
                if not src.exists():
                    raise RuntimeError("没有可导出的音频")
                title = (data.get("title") or "声音改造").strip().replace("/", "_")
                stamp = time.strftime("%m%d_%H%M%S")
                if fmt == "mp3":
                    dst = store.OUTPUTS_DIR / f"{title}_{stamp}.mp3"
                    audio_fx.convert_to_mp3(src, dst)
                else:
                    dst = store.OUTPUTS_DIR / f"{title}_{stamp}.wav"
                    dst.write_bytes(src.read_bytes())
                self._send_json(200, {"ok": True, "path": str(dst), "name": dst.name, "outputs": store.list_outputs()})

            elif path == "/api/lab/save_voice":
                data = self._read_json()
                use_fx = bool(data.get("use_fx", True))
                src = store.LAB_DIR / ("lab_fx.wav" if use_fx and (store.LAB_DIR / "lab_fx.wav").exists() else "lab_raw.wav")
                if not src.exists():
                    raise RuntimeError("请先录音或上传音频，再保存为克隆音色")
                rec = store.save_custom_voice(
                    name=data.get("name", "我的克隆音色"),
                    ref_text=data.get("ref_text", ""),
                    wav_source_path=src,
                    note=data.get("note", "由声音改造实验室保存"),
                )
                self._send_json(200, {"ok": True, "voice": rec, "custom_voices": store.list_custom_voices()})

            # ---------- 音色试听 ----------
            elif path == "/api/voices/preview":
                data = self._read_json()
                text = (data.get("text") or "你好，这是本地高拟真配音工作台的音色试听效果。").strip()
                res = _synthesize_line_core(
                    {
                        "id": "preview",
                        "text": text,
                        "voice_type": data.get("voice_type", "builtin"),
                        "voice_id": data.get("voice_id", "serena"),
                        "language": data.get("language", "chinese"),
                        "instruct": data.get("instruct", ""),
                        "speed": float(data.get("speed", 1.0) or 1.0),
                        "fx_preset": data.get("fx_preset", "none"),
                    },
                    clone_model=data.get("clone_model", "clone_8bit"),
                )
                self._send_json(200, {"ok": True, **res, "model_status": engine.status()})

            # ---------- 台词项目与批量配音 ----------
            elif path == "/api/projects":
                data = self._read_json()
                proj = store.create_project(data.get("name", "新建台词项目"), data.get("lines", []))
                self._send_json(200, {"ok": True, "project": proj, "projects": store.list_projects()})

            elif path == "/api/script/synth_line":
                data = self._read_json()
                project_id = data.get("project_id", "")
                line = data.get("line") or {}
                clone_model = data.get("clone_model", "clone_8bit")
                res = _synthesize_line_core(line, clone_model=clone_model)

                # 同步写回项目
                if project_id:
                    proj = store.get_project(project_id)
                    for ln in proj.get("lines", []):
                        if ln.get("id") == line.get("id"):
                            ln.update(line)
                            ln["audio_file"] = res["audio_file"]
                            ln["duration"] = res["duration"]
                            break
                    store.save_project(project_id, lines=proj["lines"])

                self._send_json(200, {"ok": True, **res, "model_status": engine.status()})

            elif path == "/api/script/batch_start":
                data = self._read_json()
                project_id = data.get("project_id", "")
                clone_model = data.get("clone_model", "clone_8bit")
                only_missing = bool(data.get("only_missing", False))
                if data.get("lines") is not None:
                    store.save_project(project_id, name=data.get("name"), lines=data["lines"])
                with _batch_lock:
                    if _batch_state["running"]:
                        raise RuntimeError("已有批量配音任务正在运行")
                    _batch_state.update({
                        "running": True,
                        "cancel": False,
                        "project_id": project_id,
                        "total": 0,
                        "done": 0,
                        "current_line_id": "",
                        "current_text": "",
                        "error": "",
                    })
                t = threading.Thread(
                    target=_run_batch_worker,
                    args=(project_id, clone_model, only_missing),
                    daemon=True,
                )
                t.start()
                self._send_json(200, {"ok": True, "batch": dict(_batch_state)})

            elif path == "/api/script/batch_cancel":
                with _batch_lock:
                    _batch_state["cancel"] = True
                self._send_json(200, {"ok": True})

            elif path == "/api/script/export":
                data = self._read_json()
                project_id = data.get("project_id", "")
                fmt = (data.get("format") or "wav").lower()
                proj = store.get_project(project_id)
                segments = []
                for ln in proj.get("lines", []):
                    af = ln.get("audio_file")
                    if af:
                        p = store.OUTPUTS_DIR / _safe_filename(af)
                        if p.exists():
                            segments.append({
                                "wav_path": str(p),
                                "role": ln.get("role", ""),
                                "text": ln.get("text", ""),
                                "pause": ln.get("pause", 0.4),
                            })
                stamp = time.strftime("%m%d_%H%M%S")
                safe_title = (proj.get("name") or "配音成片").replace("/", "_")
                out_wav = store.OUTPUTS_DIR / f"{safe_title}_整轨_{stamp}.wav"
                out_srt = store.OUTPUTS_DIR / f"{safe_title}_整轨_{stamp}.srt"
                res = audio_fx.merge_segments_with_srt(segments, out_wav, out_srt, export_mp3=(fmt == "mp3"))
                self._send_json(200, {
                    "ok": True,
                    **res,
                    "audio_url": f"/api/audio/outputs/{urllib.parse.quote(res['audio_name'])}",
                    "outputs": store.list_outputs(),
                })

            # ---------- 访达定位 ----------
            elif path == "/api/outputs/reveal":
                data = self._read_json()
                fname = data.get("name", "")
                target = store.OUTPUTS_DIR / _safe_filename(fname) if fname else store.OUTPUTS_DIR
                if target.exists():
                    subprocess.Popen(["open", "-R", str(target)] if target.is_file() else ["open", str(target)])
                self._send_json(200, {"ok": True})

            else:
                self._send_json(404, {"error": f"未知接口: {path}"})
        except Exception as exc:
            self._send_json(500, {"error": str(exc)})

    def do_PUT(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        try:
            if path.startswith("/api/projects/"):
                pid = urllib.parse.unquote(path.split("/api/projects/", 1)[1])
                data = self._read_json()
                proj = store.save_project(pid, name=data.get("name"), lines=data.get("lines"))
                self._send_json(200, {"ok": True, "project": proj, "projects": store.list_projects()})
            elif path.startswith("/api/voices/"):
                vid = urllib.parse.unquote(path.split("/api/voices/", 1)[1])
                data = self._read_json()
                v = store.update_custom_voice(
                    vid,
                    name=data.get("name"),
                    ref_text=data.get("ref_text"),
                    note=data.get("note"),
                )
                self._send_json(200, {"ok": True, "voice": v, "custom_voices": store.list_custom_voices()})
            else:
                self._send_json(404, {"error": f"未知接口: {path}"})
        except Exception as exc:
            self._send_json(500, {"error": str(exc)})

    def do_DELETE(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        try:
            if path.startswith("/api/voices/"):
                vid = urllib.parse.unquote(path.split("/api/voices/", 1)[1])
                store.delete_custom_voice(vid)
                self._send_json(200, {"ok": True, "custom_voices": store.list_custom_voices()})
            elif path.startswith("/api/projects/"):
                pid = urllib.parse.unquote(path.split("/api/projects/", 1)[1])
                store.delete_project(pid)
                self._send_json(200, {"ok": True, "projects": store.list_projects()})
            elif path.startswith("/api/outputs/"):
                fname = _safe_filename(urllib.parse.unquote(path.split("/api/outputs/", 1)[1]))
                p = store.OUTPUTS_DIR / fname
                if p.exists():
                    p.unlink()
                self._send_json(200, {"ok": True, "outputs": store.list_outputs()})
            else:
                self._send_json(404, {"error": f"未知接口: {path}"})
        except Exception as exc:
            self._send_json(500, {"error": str(exc)})


def start_server(port: int = 43117) -> ThreadingHTTPServer:
    store.ensure_dirs()
    httpd = ThreadingHTTPServer(("127.0.0.1", port), StudioHandler)
    return httpd
