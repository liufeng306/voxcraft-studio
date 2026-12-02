"""持久化存储管理：音色库、台词项目、成品文件与配置。"""
from __future__ import annotations

import json
import os
import shutil
import time
import uuid
from pathlib import Path
from typing import Any

HOME = Path.home()
DATA_ROOT = HOME / "tts_samples" / "peiyin_studio"
VOICES_DIR = DATA_ROOT / "voices"
PROJECTS_DIR = DATA_ROOT / "projects"
OUTPUTS_DIR = DATA_ROOT / "outputs"
LAB_DIR = DATA_ROOT / "lab"
VOICES_META = DATA_ROOT / "voices.json"

LEGACY_VOICE_WAV = HOME / "tts_samples" / "我的声音.wav"
LEGACY_REF_TEXT = (
    "老五在这儿呢。今天上午去银行办了点事，回来的路上顺道走了两步，"
    "天气还挺好。这段录音，就是想让电脑学学我的嗓音。"
)

BUILTIN_SPEAKERS = [
    {"id": "serena", "name": "Serena · 温柔知性女声", "gender": "女", "desc": "自然温和，适合讲故事、情感旁白、科普"},
    {"id": "vivian", "name": "Vivian · 灵动明亮女声", "gender": "女", "desc": "清亮有活力，适合短视频口播、种草"},
    {"id": "uncle_fu", "name": "Uncle Fu · 沉稳醇厚大叔", "gender": "男", "desc": "磁性浑厚，适合纪录片、历史解说、广告"},
    {"id": "ryan", "name": "Ryan · 自然阳光男声", "gender": "男", "desc": "亲切自然，适合日常对话、教程讲解"},
    {"id": "aiden", "name": "Aiden · 磁性青年男声", "gender": "男", "desc": "干净有质感，适合有声书、科技解说"},
    {"id": "eric", "name": "Eric · 专业播音男声", "gender": "男", "desc": "吐字清晰稳重，适合新闻、商业宣传"},
    {"id": "dylan", "name": "Dylan · 清爽少年男声", "gender": "男", "desc": "轻快利落，适合年轻化内容、角色配音"},
    {"id": "ono_anna", "name": "Anna · 日系甜美女声", "gender": "女", "desc": "柔和甜美，适合动漫、轻松风格、日语"},
    {"id": "sohee", "name": "Sohee · 韩系温柔女声", "gender": "女", "desc": "细腻柔和，适合治愈系旁白、韩语"},
]

SUPPORTED_LANGUAGES = [
    {"id": "auto", "label": "自动识别"},
    {"id": "chinese", "label": "中文（普通话）"},
    {"id": "beijing_dialect", "label": "北京话（仅内置音色）"},
    {"id": "sichuan_dialect", "label": "四川话（仅内置音色）"},
    {"id": "english", "label": "English"},
    {"id": "japanese", "label": "日本語"},
    {"id": "korean", "label": "한국어"},
]

INSTRUCT_PRESETS = [
    {"label": "自然平和", "value": ""},
    {"label": "温柔讲故事", "value": "用温柔、缓慢、富有画面感的讲故事语气朗读"},
    {"label": "活力口播", "value": "用充满活力、热情明快的短视频口播语气朗读"},
    {"label": "专业播音", "value": "用字正腔圆、沉稳专业的广播播音腔朗读"},
    {"label": "低沉悬疑", "value": "用低沉、克制、带有悬疑和神秘感的语气朗读"},
    {"label": "开心带笑", "value": "用开心愉悦、嘴角带笑的轻松语气朗读"},
    {"label": "轻声耳语", "value": "用轻柔舒缓、贴近耳边的安抚语气朗读"},
    {"label": "严肃有力", "value": "用坚定有力、充满说服力的演讲语气朗读"},
]

DEFAULT_SCRIPT_LINES = [
    {
        "id": "line_1",
        "role": "旁白",
        "text": "欢迎来到桌面配音工作台。你可以先录制并改造自己的声音，也可以直接用内置高拟真音色批量配音。",
        "voice_type": "builtin",
        "voice_id": "serena",
        "language": "chinese",
        "instruct": "用温柔、清晰、富有亲和力的语气朗读",
        "speed": 1.0,
        "pause": 0.5,
        "fx_preset": "clean",
        "audio_file": "",
        "duration": 0.0,
    },
    {
        "id": "line_2",
        "role": "解说",
        "text": "每一句台词都可以单独试听、单独重配，最后一键拼接成完整音轨并导出字幕文件。",
        "voice_type": "builtin",
        "voice_id": "uncle_fu",
        "language": "chinese",
        "instruct": "用沉稳专业、富有磁性的解说语气朗读",
        "speed": 1.0,
        "pause": 0.4,
        "fx_preset": "broadcast",
        "audio_file": "",
        "duration": 0.0,
    },
]


def ensure_dirs() -> None:
    for d in (DATA_ROOT, VOICES_DIR, PROJECTS_DIR, OUTPUTS_DIR, LAB_DIR):
        d.mkdir(parents=True, exist_ok=True)
    if not VOICES_META.exists():
        initial: list[dict[str, Any]] = []
        if LEGACY_VOICE_WAV.exists():
            vid = "my_voice_legacy"
            dst = VOICES_DIR / f"{vid}.wav"
            shutil.copy2(LEGACY_VOICE_WAV, dst)
            initial.append({
                "id": vid,
                "name": "我的声音（已导入）",
                "ref_text": LEGACY_REF_TEXT,
                "audio_file": dst.name,
                "note": "从旧版配音自动导入",
                "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            })
        _write_json(VOICES_META, initial)
    # 若尚无任何台词项目，创建一个默认示例项目
    if not list(PROJECTS_DIR.glob("*.json")):
        create_project("示例台词项目", DEFAULT_SCRIPT_LINES, _ensure=False)


def _read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _write_json(path: Path, data: Any) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


# ---------- 自定义音色库 ----------

def list_custom_voices() -> list[dict[str, Any]]:
    ensure_dirs()
    voices = _read_json(VOICES_META, [])
    result = []
    for v in voices:
        p = VOICES_DIR / v.get("audio_file", "")
        if p.exists():
            item = dict(v)
            item["size_kb"] = round(p.stat().st_size / 1024, 1)
            result.append(item)
    return result


def get_custom_voice(voice_id: str) -> dict[str, Any] | None:
    for v in list_custom_voices():
        if v["id"] == voice_id:
            return v
    return None


def get_custom_voice_path(voice_id: str) -> Path | None:
    v = get_custom_voice(voice_id)
    if not v:
        return None
    p = VOICES_DIR / v["audio_file"]
    return p if p.exists() else None


def save_custom_voice(
    name: str,
    ref_text: str,
    wav_source_path: Path,
    note: str = "",
    voice_id: str | None = None,
) -> dict[str, Any]:
    ensure_dirs()
    voices = _read_json(VOICES_META, [])
    vid = voice_id or f"v_{uuid.uuid4().hex[:8]}"
    filename = f"{vid}.wav"
    dst = VOICES_DIR / filename
    if wav_source_path.resolve() != dst.resolve():
        shutil.copy2(wav_source_path, dst)

    record = {
        "id": vid,
        "name": name.strip() or "未命名音色",
        "ref_text": ref_text.strip(),
        "audio_file": filename,
        "note": note.strip(),
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    replaced = False
    for idx, v in enumerate(voices):
        if v.get("id") == vid:
            voices[idx] = record
            replaced = True
            break
    if not replaced:
        voices.insert(0, record)
    _write_json(VOICES_META, voices)
    return record


def update_custom_voice(voice_id: str, name: str | None = None, ref_text: str | None = None, note: str | None = None) -> dict[str, Any]:
    ensure_dirs()
    voices = _read_json(VOICES_META, [])
    for v in voices:
        if v.get("id") == voice_id:
            if name is not None:
                v["name"] = name.strip() or v["name"]
            if ref_text is not None:
                v["ref_text"] = ref_text.strip()
            if note is not None:
                v["note"] = note.strip()
            _write_json(VOICES_META, voices)
            return v
    raise KeyError(f"未找到音色: {voice_id}")


def delete_custom_voice(voice_id: str) -> None:
    ensure_dirs()
    voices = _read_json(VOICES_META, [])
    kept = []
    for v in voices:
        if v.get("id") == voice_id:
            p = VOICES_DIR / v.get("audio_file", "")
            if p.exists():
                p.unlink()
        else:
            kept.append(v)
    _write_json(VOICES_META, kept)


# ---------- 台词项目 ----------

def list_projects() -> list[dict[str, Any]]:
    ensure_dirs()
    items = []
    for p in sorted(PROJECTS_DIR.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True):
        data = _read_json(p, None)
        if not data:
            continue
        items.append({
            "id": data["id"],
            "name": data.get("name", "未命名项目"),
            "line_count": len(data.get("lines", [])),
            "updated_at": data.get("updated_at", ""),
        })
    return items


def get_project(project_id: str) -> dict[str, Any]:
    ensure_dirs()
    p = PROJECTS_DIR / f"{project_id}.json"
    if not p.exists():
        raise KeyError(f"未找到项目: {project_id}")
    return _read_json(p, {})


def create_project(name: str, lines: list[dict[str, Any]] | None = None, _ensure: bool = True) -> dict[str, Any]:
    if _ensure:
        ensure_dirs()
    pid = f"proj_{uuid.uuid4().hex[:8]}"
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    data = {
        "id": pid,
        "name": name.strip() or "新建台词项目",
        "created_at": now,
        "updated_at": now,
        "lines": lines if lines is not None else [],
    }
    _write_json(PROJECTS_DIR / f"{pid}.json", data)
    return data


def save_project(project_id: str, name: str | None = None, lines: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    data = get_project(project_id)
    if name is not None:
        data["name"] = name.strip() or data["name"]
    if lines is not None:
        data["lines"] = lines
    data["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    _write_json(PROJECTS_DIR / f"{project_id}.json", data)
    return data


def delete_project(project_id: str) -> None:
    p = PROJECTS_DIR / f"{project_id}.json"
    if p.exists():
        p.unlink()


# ---------- 成品文件库 ----------

def list_outputs() -> list[dict[str, Any]]:
    ensure_dirs()
    exts = {".wav", ".mp3", ".m4a", ".srt"}
    files = []
    for p in sorted(OUTPUTS_DIR.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
        if p.is_file() and p.suffix.lower() in exts:
            st = p.stat()
            files.append({
                "name": p.name,
                "path": str(p),
                "ext": p.suffix.lower().lstrip("."),
                "size_kb": round(st.st_size / 1024, 1),
                "mtime": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(st.st_mtime)),
            })
    return files


def list_legacy_samples() -> list[dict[str, Any]]:
    """列出 ~/tts_samples 根目录下的音频样本，便于导入改造或克隆。"""
    root = HOME / "tts_samples"
    if not root.exists():
        return []
    exts = {".wav", ".mp3", ".m4a", ".flac", ".ogg"}
    items = []
    for p in sorted(root.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
        if p.is_file() and p.suffix.lower() in exts:
            items.append({
                "name": p.name,
                "path": str(p),
                "size_kb": round(p.stat().st_size / 1024, 1),
            })
    return items
