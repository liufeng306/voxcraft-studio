/* 声绘 · VoxCraft Studio（macOS 原生浅色版 + DJI Mic 2s 热插拔支持） */
const state = {
  builtinSpeakers: [],
  languages: [],
  instructPresets: [],
  fxPresets: [],
  customVoices: [],
  projects: [],
  currentProject: null,
  outputs: [],
  legacySamples: [],
  selectedFxPreset: "clean",
  batchPollTimer: null,
};

const FX_ICONS = {
  none: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="8"/><path d="M9 12h6"/></svg>`,
  clean: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 3l1.6 4.8L18.5 9l-4.9 1.6L12 15.5l-1.6-4.9L5.5 9l4.9-1.2L12 3Z"/></svg>`,
  broadcast: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="9" y="3" width="6" height="10" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/></svg>`,
  podcast: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M4 13a8 8 0 0 1 16 0"/><rect x="3" y="13" width="4" height="7" rx="2"/><rect x="17" y="13" width="4" height="7" rx="2"/></svg>`,
  radio: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="8" width="18" height="12" rx="2"/><path d="M7 8l9-5"/><circle cx="8" cy="14" r="2"/><path d="M14 12h4M14 16h4"/></svg>`,
  hall: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 10v4M7 7v10M11 4v16M15 7v10M19 10v4"/></svg>`,
  bright_kid: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="8"/><path d="M8.5 14s1.5 2 3.5 2 3.5-2 3.5-2M9.5 10h.01M14.5 10h.01"/></svg>`,
  deep_boss: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 3v18M7 8v8M17 6v12M3 11v2M21 10v4"/></svg>`,
};

const $ = (id) => document.getElementById(id);

function showToast(msg, ms = 3200) {
  const el = $("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(el._t);
  el._t = setTimeout(() => el.classList.add("hidden"), ms);
}

async function api(url, opts = {}) {
  const res = await fetch(url, opts);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `请求失败 (${res.status})`);
  return data;
}

function uid(prefix = "line") {
  return `${prefix}_${Math.random().toString(36).slice(2, 9)}`;
}

function escapeHtml(s) {
  return String(s || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

/* ==================== 初始化 ==================== */
async function bootstrap() {
  const data = await api("/api/bootstrap");
  state.builtinSpeakers = data.builtin_speakers || [];
  state.languages = data.languages || [];
  state.instructPresets = data.instruct_presets || [];
  state.fxPresets = data.fx_presets || [];
  state.customVoices = data.custom_voices || [];
  state.projects = data.projects || [];
  state.outputs = data.outputs || [];
  state.legacySamples = data.legacy_samples || [];

  $("outputsRootHint").textContent = `保存位置：${data.data_root}/outputs`;
  updateModelStatus(data.model_status);

  renderFxPresets();
  renderLegacySamples();
  await loadMicDevices(false);
  renderVoicesTab();
  renderOutputsTab();
  renderProjectSelect();

  if (data.lab?.has_raw) {
    $("labRawAudio").src = `/api/audio/lab/lab_raw.wav?t=${Date.now()}`;
    $("rawDuration").textContent = `${data.lab.raw_duration}s`;
  }
  if (data.lab?.has_fx) {
    $("labFxAudio").src = `/api/audio/lab/lab_fx.wav?t=${Date.now()}`;
    $("fxDuration").textContent = `(${data.lab.fx_duration}s)`;
  }

  if (state.projects.length > 0) {
    await loadProject(state.projects[0].id);
  }
  if (data.batch?.running) {
    startBatchPolling();
  }
}

function updateModelStatus(ms) {
  if (!ms) return;
  const el = $("modelStatusText");
  const dot = $("engineDot");
  dot.classList.remove("live", "busy");
  if (ms.loading_key) {
    dot.classList.add("busy");
    el.textContent = `正在加载模型：${ms.loading_key}…`;
  } else if (ms.loaded_key) {
    dot.classList.add("live");
    el.textContent = `运行中：${ms.loaded_label}`;
  } else {
    el.textContent = "待机（首次生成自动加载）";
  }
}

/* ==================== 标签页切换 ==================== */
document.querySelectorAll(".nav-item").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".nav-item").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    $(`tab-${btn.dataset.tab}`).classList.add("active");
    if (btn.dataset.tab === "outputs") refreshOutputs();
    if (btn.dataset.tab === "lab") loadMicDevices(false);
  });
});

$("btnUnloadModel").addEventListener("click", async () => {
  try {
    const r = await api("/api/model/unload", { method: "POST" });
    updateModelStatus(r.model_status);
    showToast("已释放本地模型内存");
  } catch (e) {
    showToast("释放失败：" + e.message);
  }
});

$("btnOpenBtSettings").addEventListener("click", async () => {
  await api("/api/open_bt_settings", { method: "POST" });
});

/* ==================== 1. 台词配音台 ==================== */
function renderProjectSelect() {
  const sel = $("projectSelect");
  const curId = state.currentProject?.id || "";
  sel.innerHTML = state.projects
    .map((p) => `<option value="${p.id}" ${p.id === curId ? "selected" : ""}>${escapeHtml(p.name)} (${p.line_count}句)</option>`)
    .join("");
}

async function loadProject(projectId) {
  const proj = await api(`/api/projects/${encodeURIComponent(projectId)}`);
  state.currentProject = proj;
  $("projectNameInput").value = proj.name || "";
  renderProjectSelect();
  renderScriptLines();
}

function buildVoiceOptions(selectedType, selectedId) {
  const customOpts = state.customVoices
    .map((v) => {
      const sel = selectedType === "clone" && selectedId === v.id ? "selected" : "";
      return `<option value="clone::${v.id}" ${sel}>[克隆] ${escapeHtml(v.name)}</option>`;
    })
    .join("");
  const builtinOpts = state.builtinSpeakers
    .map((s) => {
      const sel = selectedType === "builtin" && selectedId === s.id ? "selected" : "";
      return `<option value="builtin::${s.id}" ${sel}>${escapeHtml(s.name)}</option>`;
    })
    .join("");
  return (
    (customOpts ? `<optgroup label="我的克隆音色">${customOpts}</optgroup>` : "") +
    `<optgroup label="内置高拟真角色（支持情绪）">${builtinOpts}</optgroup>`
  );
}

function renderScriptLines() {
  const wrap = $("scriptLines");
  const lines = state.currentProject?.lines || [];
  const doneCount = lines.filter((l) => l.audio_file).length;
  $("scriptSummary").textContent = `共 ${lines.length} 句 · 已配 ${doneCount} 句`;

  if (!lines.length) {
    wrap.innerHTML = `<div class="card" style="text-align:center;color:var(--muted);padding:36px">
      当前项目还没有台词，点击下方「添加一句新台词」或右上角「批量导入」开始配音工作。
    </div>`;
    return;
  }

  wrap.innerHTML = lines
    .map((ln, idx) => {
      const voiceOpts = buildVoiceOptions(ln.voice_type || "builtin", ln.voice_id || "serena");
      const langOpts = state.languages
        .map((l) => `<option value="${l.id}" ${l.id === (ln.language || "chinese") ? "selected" : ""}>${l.label}</option>`)
        .join("");
      const fxOpts = state.fxPresets
        .map((f) => `<option value="${f.id}" ${f.id === (ln.fx_preset || "none") ? "selected" : ""}>音效 · ${f.label}</option>`)
        .join("");
      const instOpts =
        `<option value="">情绪模板…</option>` +
        state.instructPresets
          .map((p) => `<option value="${escapeHtml(p.value)}">${escapeHtml(p.label)}</option>`)
          .join("");
      const isClone = (ln.voice_type || "builtin") === "clone";
      const audioHtml = ln.audio_file
        ? `<div class="line-audio-row">
            <span class="badge">已生成 ${ln.duration ? ln.duration + "s" : ""}</span>
            <audio controls src="/api/audio/outputs/${encodeURIComponent(ln.audio_file)}"></audio>
           </div>`
        : "";

      return `
      <div class="line-card" data-index="${idx}" data-id="${ln.id}">
        <div class="line-top">
          <span class="line-index">${idx + 1}</span>
          <input class="line-role" value="${escapeHtml(ln.role || "旁白")}" placeholder="角色" data-field="role">
          <select class="line-voice" data-field="voice">${voiceOpts}</select>
          <select class="line-lang" data-field="language">${langOpts}</select>
          <select class="line-fx" data-field="fx_preset">${fxOpts}</select>
          <div class="line-actions">
            <button class="btn primary sm" data-action="synth">配音</button>
            <button class="btn icon-btn" data-action="up" title="上移">↑</button>
            <button class="btn icon-btn" data-action="down" title="下移">↓</button>
            <button class="btn icon-btn" data-action="dup" title="复制">复制</button>
            <button class="btn danger-ghost icon-btn" data-action="del" title="删除">删</button>
          </div>
        </div>
        <textarea class="line-text" rows="2" data-field="text" placeholder="输入这句台词…">${escapeHtml(ln.text || "")}</textarea>
        <div class="line-bottom">
          <select class="line-instruct-preset" data-field="instruct_preset" ${isClone ? "disabled" : ""}>${instOpts}</select>
          <input class="line-instruct" data-field="instruct" value="${escapeHtml(ln.instruct || "")}"
            placeholder="${isClone ? "克隆模式将还原参考音频的自然语气" : "情绪/语气指令（例如：温柔缓慢讲故事）"}" ${isClone ? "disabled" : ""}>
          <span class="mini-field">语速 <input type="number" step="0.05" min="0.6" max="1.5" value="${ln.speed ?? 1.0}" data-field="speed"></span>
          <span class="mini-field">停顿(秒) <input type="number" step="0.1" min="0" max="5" value="${ln.pause ?? 0.4}" data-field="pause"></span>
        </div>
        ${audioHtml}
      </div>`;
    })
    .join("");
}

function syncLineFromCard(card) {
  const idx = Number(card.dataset.index);
  const ln = state.currentProject.lines[idx];
  if (!ln) return null;
  ln.role = card.querySelector('[data-field="role"]').value;
  const vVal = card.querySelector('[data-field="voice"]').value;
  const [vt, vid] = vVal.split("::");
  ln.voice_type = vt;
  ln.voice_id = vid;
  ln.language = card.querySelector('[data-field="language"]').value;
  ln.fx_preset = card.querySelector('[data-field="fx_preset"]').value;
  ln.text = card.querySelector('[data-field="text"]').value;
  ln.instruct = card.querySelector('[data-field="instruct"]').value;
  ln.speed = parseFloat(card.querySelector('[data-field="speed"]').value) || 1.0;
  ln.pause = parseFloat(card.querySelector('[data-field="pause"]').value) || 0.0;
  return ln;
}

$("scriptLines").addEventListener("change", (e) => {
  const card = e.target.closest(".line-card");
  if (!card) return;
  if (e.target.dataset.field === "instruct_preset" && e.target.value !== undefined) {
    card.querySelector('[data-field="instruct"]').value = e.target.value;
  }
  syncLineFromCard(card);
  if (e.target.dataset.field === "voice") renderScriptLines();
});

$("scriptLines").addEventListener("input", (e) => {
  const card = e.target.closest(".line-card");
  if (card) syncLineFromCard(card);
});

$("scriptLines").addEventListener("click", async (e) => {
  const btn = e.target.closest("button[data-action]");
  if (!btn) return;
  const card = btn.closest(".line-card");
  const idx = Number(card.dataset.index);
  const lines = state.currentProject.lines;
  const act = btn.dataset.action;

  if (act === "up" && idx > 0) {
    [lines[idx - 1], lines[idx]] = [lines[idx], lines[idx - 1]];
    renderScriptLines();
  } else if (act === "down" && idx < lines.length - 1) {
    [lines[idx + 1], lines[idx]] = [lines[idx], lines[idx + 1]];
    renderScriptLines();
  } else if (act === "dup") {
    const copy = { ...lines[idx], id: uid("line"), audio_file: "", duration: 0 };
    lines.splice(idx + 1, 0, copy);
    renderScriptLines();
  } else if (act === "del") {
    lines.splice(idx, 1);
    renderScriptLines();
  } else if (act === "synth") {
    const ln = syncLineFromCard(card);
    if (!ln.text.trim()) {
      showToast("请先输入台词内容");
      return;
    }
    btn.disabled = true;
    btn.textContent = "配音中…";
    card.classList.add("working");
    try {
      await saveCurrentProjectSilent();
      const res = await api("/api/script/synth_line", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          project_id: state.currentProject.id,
          line: ln,
          clone_model: $("globalCloneModel").value,
        }),
      });
      ln.audio_file = res.audio_file;
      ln.duration = res.duration;
      updateModelStatus(res.model_status);
      renderScriptLines();
      showToast(`第 ${idx + 1} 句配音完成 (${res.duration}s)`);
    } catch (err) {
      showToast("配音失败：" + err.message, 4500);
      btn.disabled = false;
      btn.textContent = "配音";
      card.classList.remove("working");
    }
  }
});

async function saveCurrentProjectSilent() {
  if (!state.currentProject) return;
  const name = $("projectNameInput").value.trim() || state.currentProject.name;
  const r = await api(`/api/projects/${encodeURIComponent(state.currentProject.id)}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, lines: state.currentProject.lines }),
  });
  state.currentProject = r.project;
  state.projects = r.projects;
  renderProjectSelect();
}

$("projectSelect").addEventListener("change", (e) => loadProject(e.target.value));
$("btnSaveProject").addEventListener("click", async () => {
  await saveCurrentProjectSilent();
  showToast("台词项目已保存");
});

$("btnNewProject").addEventListener("click", async () => {
  const name = `新剧本_${new Date().toTimeString().slice(0, 5).replace(":", "")}`;
  const r = await api("/api/projects", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, lines: [] }),
  });
  state.projects = r.projects;
  await loadProject(r.project.id);
  showToast("已新建台词项目");
});

$("btnDeleteProject").addEventListener("click", async () => {
  if (!state.currentProject || state.projects.length <= 1) {
    showToast("至少保留一个项目");
    return;
  }
  const r = await api(`/api/projects/${encodeURIComponent(state.currentProject.id)}`, { method: "DELETE" });
  state.projects = r.projects;
  await loadProject(state.projects[0].id);
  showToast("已删除项目");
});

$("btnAddLine").addEventListener("click", () => {
  if (!state.currentProject) return;
  const last = state.currentProject.lines[state.currentProject.lines.length - 1];
  state.currentProject.lines.push({
    id: uid("line"),
    role: last?.role || "旁白",
    text: "",
    voice_type: last?.voice_type || "builtin",
    voice_id: last?.voice_id || "serena",
    language: last?.language || "chinese",
    instruct: last?.instruct || "",
    speed: last?.speed ?? 1.0,
    pause: last?.pause ?? 0.4,
    fx_preset: last?.fx_preset || "clean",
    audio_file: "",
    duration: 0,
  });
  renderScriptLines();
});

/* 批量导入台词 */
$("btnOpenImport").addEventListener("click", () => $("importModal").classList.remove("hidden"));
$("btnCloseImport").addEventListener("click", () => $("importModal").classList.add("hidden"));
$("btnCancelImport").addEventListener("click", () => $("importModal").classList.add("hidden"));

$("btnConfirmImport").addEventListener("click", async () => {
  const raw = $("importTextarea").value.trim();
  if (!raw) return;
  const rows = raw.split(/\n+/).map((s) => s.trim()).filter(Boolean);
  const roleVoiceMap = new Map();
  let speakerCursor = 0;

  const newLines = rows.map((row) => {
    let role = "旁白";
    let text = row;
    const m = row.match(/^([^：:]{1,12})[：:]\s*(.+)$/);
    if (m) {
      role = m[1].trim();
      text = m[2].trim();
    }
    if (!roleVoiceMap.has(role)) {
      const sp = state.builtinSpeakers[speakerCursor % state.builtinSpeakers.length];
      speakerCursor++;
      roleVoiceMap.set(role, { voice_type: "builtin", voice_id: sp ? sp.id : "serena" });
    }
    const v = roleVoiceMap.get(role);
    return {
      id: uid("line"),
      role,
      text,
      voice_type: v.voice_type,
      voice_id: v.voice_id,
      language: "chinese",
      instruct: "",
      speed: 1.0,
      pause: 0.4,
      fx_preset: "clean",
      audio_file: "",
      duration: 0,
    };
  });

  if ($("importReplace").checked) {
    state.currentProject.lines = newLines;
  } else {
    state.currentProject.lines.push(...newLines);
  }
  $("importModal").classList.add("hidden");
  $("importTextarea").value = "";
  renderScriptLines();
  await saveCurrentProjectSilent();
  showToast(`已导入 ${newLines.length} 句台词`);
});

/* 批量配音 */
async function startBatch(onlyMissing) {
  if (!state.currentProject) return;
  await saveCurrentProjectSilent();
  try {
    await api("/api/script/batch_start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        project_id: state.currentProject.id,
        name: $("projectNameInput").value.trim(),
        lines: state.currentProject.lines,
        clone_model: $("globalCloneModel").value,
        only_missing: onlyMissing,
      }),
    });
    startBatchPolling();
  } catch (e) {
    showToast("启动批量配音失败：" + e.message);
  }
}

function startBatchPolling() {
  $("batchBar").classList.remove("hidden");
  $("btnBatchCancel").classList.remove("hidden");
  $("btnBatchMissing").disabled = true;
  $("btnBatchAll").disabled = true;

  clearInterval(state.batchPollTimer);
  state.batchPollTimer = setInterval(async () => {
    try {
      const st = await api("/api/status");
      updateModelStatus(st.model_status);
      const b = st.batch;
      const pct = b.total > 0 ? Math.round((b.done / b.total) * 100) : 0;
      $("batchFill").style.width = `${pct}%`;
      $("batchCount").textContent = `${b.done} / ${b.total}`;
      $("batchText").textContent = b.current_text ? `正在配音：${b.current_text}` : "正在准备本地语音引擎…";

      if (!b.running) {
        clearInterval(state.batchPollTimer);
        $("btnBatchCancel").classList.add("hidden");
        $("btnBatchMissing").disabled = false;
        $("btnBatchAll").disabled = false;
        await loadProject(state.currentProject.id);
        if (b.error) {
          showToast("批量配音出错：" + b.error, 5000);
        } else {
          showToast(`批量配音完成（共 ${b.done} 句）`);
        }
        setTimeout(() => $("batchBar").classList.add("hidden"), 2500);
      }
    } catch (_) {}
  }, 900);
}

$("btnBatchMissing").addEventListener("click", () => startBatch(true));
$("btnBatchAll").addEventListener("click", () => startBatch(false));
$("btnBatchCancel").addEventListener("click", async () => {
  await api("/api/script/batch_cancel", { method: "POST" });
  showToast("已请求停止，当前句完成后停止");
});

/* 合并导出成片 */
let lastMergedFile = "";
$("btnExportMerged").addEventListener("click", async () => {
  if (!state.currentProject) return;
  await saveCurrentProjectSilent();
  try {
    const res = await api("/api/script/export", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        project_id: state.currentProject.id,
        format: $("exportFormat").value,
      }),
    });
    lastMergedFile = res.audio_name;
    $("mergedResultBar").classList.remove("hidden");
    $("mergedTitle").textContent = `成片已导出：${res.audio_name}`;
    $("mergedInfo").textContent = `${res.segment_count} 句 · 总长 ${res.duration}s · 已同步生成 ${res.srt_name}`;
    $("mergedAudio").src = `${res.audio_url}?t=${Date.now()}`;
    state.outputs = res.outputs || [];
    renderOutputsTab();
    showToast("整轨音频与 SRT 字幕导出成功");
  } catch (e) {
    showToast("导出失败：" + e.message, 4500);
  }
});
$("btnRevealMerged").addEventListener("click", () => revealOutput(lastMergedFile));

/* ==================== 2. 录音与声音改造（原生 Core Audio + DJI Mic 2s） ==================== */
let nativeRecording = false;
let recPollTimer = null;

async function loadMicDevices(notify = true) {
  try {
    const d = await api("/api/lab/rec/devices");
    const sel = $("micDeviceSelect");
    const list = d.devices || [];
    const djiDot = $("djiDot");
    const djiLabel = $("djiStatusLabel");
    const djiSub = $("djiSubText");

    if (d.dji_connected) {
      djiDot.classList.add("live");
      djiLabel.textContent = "大疆 Mic 已接入";
      djiSub.textContent = `已自动优先选中：${d.dji_name}`;
    } else {
      djiDot.classList.remove("live");
      djiLabel.textContent = "大疆 Mic 2s 待连接";
      djiSub.textContent = "插上 USB-C 接收器或连蓝牙后点刷新";
    }

    if (!list.length) {
      sel.innerHTML = `<option value="">未检测到麦克风</option>`;
      return;
    }
    const recId = d.recommended_id;
    sel.innerHTML = list
      .map((m) => {
        const tag = m.is_dji ? "[大疆] " : "";
        return `<option value="${m.id}" ${m.id === recId ? "selected" : ""}>${tag}${escapeHtml(m.name)}</option>`;
      })
      .join("");

    if (notify) {
      if (d.dji_connected) {
        showToast(`已检测到并自动切换至：${d.dji_name}`);
      } else {
        showToast(`已刷新麦克风列表（共 ${list.length} 个设备，暂未发现大疆 Mic）`);
      }
    }
  } catch (err) {
    if (notify) showToast("刷新设备失败：" + err.message);
  }
}

$("btnRefreshMic").addEventListener("click", () => loadMicDevices(true));
$("btnSidebarRefreshMic").addEventListener("click", () => loadMicDevices(true));

function drawIdleWave() {
  const c = $("recWave");
  const ctx = c.getContext("2d");
  ctx.clearRect(0, 0, c.width, c.height);
  ctx.strokeStyle = "#d1d7e2";
  ctx.lineWidth = 1.2;
  ctx.beginPath();
  ctx.moveTo(0, c.height / 2);
  ctx.lineTo(c.width, c.height / 2);
  ctx.stroke();
}
drawIdleWave();

function drawWaveSamples(samples) {
  const c = $("recWave");
  const ctx = c.getContext("2d");
  ctx.clearRect(0, 0, c.width, c.height);

  const grad = ctx.createLinearGradient(0, 0, c.width, 0);
  grad.addColorStop(0, "#007aff");
  grad.addColorStop(0.5, "#ff3b30");
  grad.addColorStop(1, "#ff9500");

  ctx.lineWidth = 2.4;
  ctx.strokeStyle = grad;
  ctx.beginPath();
  const mid = c.height / 2;
  const amp = mid * 2.2;
  const step = c.width / Math.max(1, samples.length - 1);
  for (let i = 0; i < samples.length; i++) {
    const y = Math.max(4, Math.min(c.height - 4, mid - samples[i] * amp));
    if (i === 0) ctx.moveTo(0, y);
    else ctx.lineTo(i * step, y);
  }
  ctx.stroke();
}

async function uploadLabBlob(blob) {
  $("recStatus").textContent = "正在解码音频…";
  const r = await api("/api/lab/upload", { method: "POST", body: blob });
  $("labRawAudio").src = r.url;
  $("rawDuration").textContent = `${r.duration}s`;
  $("recStatus").textContent = "音频已就绪，点击右侧「应用声音改造」试听效果";
  showToast(`音频加载成功 (${r.duration}s)`);
}

$("btnOpenMicSettings").addEventListener("click", async () => {
  await api("/api/open_mic_settings", { method: "POST" });
});

$("btnLabRec").addEventListener("click", async () => {
  const btn = $("btnLabRec");
  const labelSpan = btn.querySelector("span:last-child");

  if (nativeRecording) {
    clearInterval(recPollTimer);
    nativeRecording = false;
    btn.classList.remove("recording");
    labelSpan.textContent = "保存中…";
    btn.disabled = true;
    drawIdleWave();
    try {
      const r = await api("/api/lab/rec/stop", { method: "POST" });
      $("labRawAudio").src = r.url;
      $("rawDuration").textContent = `${r.duration}s`;
      $("recStatus").textContent = `录音完成 (${r.duration}s)，可试听或直接改造`;
      showToast(`录音完成 (${r.duration}s)`);
    } catch (err) {
      $("recStatus").textContent = err.message;
      showToast(err.message, 5500);
    }
    btn.disabled = false;
    labelSpan.textContent = "开始录音";
    return;
  }

  try {
    const devVal = $("micDeviceSelect").value;
    const r = await api("/api/lab/rec/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ device_id: devVal === "" ? null : Number(devVal) }),
    });
    nativeRecording = true;
    btn.classList.add("recording");
    labelSpan.textContent = "停止 (0.0s)";
    $("recStatus").textContent = `正在录音 (${r.device_name})…念完点停止`;
    clearInterval(recPollTimer);
    recPollTimer = setInterval(async () => {
      if (!nativeRecording) return;
      try {
        const st = await api("/api/lab/rec/status");
        if (!st.recording) {
          clearInterval(recPollTimer);
          return;
        }
        labelSpan.textContent = `停止 (${st.elapsed.toFixed(1)}s)`;
        if (st.wave && st.wave.length) drawWaveSamples(st.wave);
        if (st.elapsed >= 60) $("btnLabRec").click();
      } catch (_) {}
    }, 90);
  } catch (err) {
    showToast(err.message, 5500);
    $("recStatus").textContent = err.message;
  }
});

$("labFileInput").addEventListener("change", async (e) => {
  const file = e.target.files?.[0];
  if (!file) return;
  try { await uploadLabBlob(file); } catch (err) { showToast("上传失败：" + err.message); }
  e.target.value = "";
});

function renderLegacySamples() {
  const sel = $("legacySampleSelect");
  sel.innerHTML = `<option value="">从历史样本导入…</option>` +
    state.legacySamples.map((s) => `<option value="${escapeHtml(s.name)}">${escapeHtml(s.name)} (${s.size_kb}KB)</option>`).join("");
}

$("legacySampleSelect").addEventListener("change", async (e) => {
  const name = e.target.value;
  if (!name) return;
  try {
    const r = await api("/api/lab/import_sample", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name }),
    });
    $("labRawAudio").src = r.url;
    $("rawDuration").textContent = `${r.duration}s`;
    $("recStatus").textContent = `已导入样本：${name}`;
    showToast(`已导入 ${name}`);
  } catch (err) {
    showToast("导入失败：" + err.message);
  }
  e.target.value = "";
});

function renderFxPresets() {
  const grid = $("fxPresetGrid");
  grid.innerHTML = state.fxPresets
    .map((p) => `
      <button class="preset-item ${p.id === state.selectedFxPreset ? "active" : ""}" data-preset="${p.id}">
        <span class="preset-ico">${FX_ICONS[p.id] || FX_ICONS.clean}</span>
        <div>
          <div class="p-name">${escapeHtml(p.label)}</div>
          <div class="p-desc">${escapeHtml(p.desc)}</div>
        </div>
      </button>`)
    .join("");
}

$("fxPresetGrid").addEventListener("click", (e) => {
  const item = e.target.closest(".preset-item");
  if (!item) return;
  state.selectedFxPreset = item.dataset.preset;
  renderFxPresets();
});

$("fxPitch").addEventListener("input", (e) => ($("valPitch").textContent = `${Number(e.target.value).toFixed(1)} 半音`));
$("fxSpeed").addEventListener("input", (e) => ($("valSpeed").textContent = `${Number(e.target.value).toFixed(2)}x`));
$("fxReverb").addEventListener("input", (e) => ($("valReverb").textContent = `${e.target.value}%`));

$("btnResetFx").addEventListener("click", () => {
  state.selectedFxPreset = "clean";
  $("fxPitch").value = 0; $("valPitch").textContent = "0.0 半音";
  $("fxSpeed").value = 1; $("valSpeed").textContent = "1.00x";
  $("fxReverb").value = 0; $("valReverb").textContent = "0%";
  $("fxDenoise").checked = true;
  $("fxTrim").checked = true;
  $("fxNormalize").checked = true;
  renderFxPresets();
});

$("btnApplyFx").addEventListener("click", async () => {
  const btn = $("btnApplyFx");
  const oldHtml = btn.innerHTML;
  btn.disabled = true;
  btn.textContent = "改造处理中…";
  try {
    const r = await api("/api/lab/process", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        preset: state.selectedFxPreset,
        pitch: parseFloat($("fxPitch").value),
        speed: parseFloat($("fxSpeed").value),
        reverb: parseInt($("fxReverb").value, 10),
        denoise: $("fxDenoise").checked,
        trim_silence: $("fxTrim").checked,
        normalize: $("fxNormalize").checked,
      }),
    });
    $("labFxAudio").src = r.url;
    $("labFxAudio").play().catch(() => {});
    $("fxDuration").textContent = `(${r.duration}s)`;
    showToast("声音改造完成");
  } catch (err) {
    showToast("改造失败：" + err.message, 4500);
  }
  btn.disabled = false;
  btn.innerHTML = oldHtml;
});

async function exportLab(fmt) {
  try {
    const r = await api("/api/lab/save_output", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        use_fx: true,
        format: fmt,
        title: $("labExportTitle").value.trim() || "声绘改造",
      }),
    });
    state.outputs = r.outputs || [];
    renderOutputsTab();
    showToast(`已导出到成品库：${r.name}`);
  } catch (err) {
    showToast("导出失败：" + err.message);
  }
}
$("btnLabExportWav").addEventListener("click", () => exportLab("wav"));
$("btnLabExportMp3").addEventListener("click", () => exportLab("mp3"));

$("btnSaveAsVoice").addEventListener("click", async () => {
  const name = $("saveVoiceName").value.trim() || "我的克隆音色";
  const refText = $("saveVoiceRefText").value.trim();
  try {
    const r = await api("/api/lab/save_voice", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name,
        ref_text: refText,
        use_fx: $("saveVoiceUseFx").checked,
      }),
    });
    state.customVoices = r.custom_voices || [];
    renderVoicesTab();
    renderScriptLines();
    showToast(`音色「${r.voice.name}」已存入音色库`);
  } catch (err) {
    showToast("保存音色失败：" + err.message);
  }
});

/* ==================== 3. 音色库管理 ==================== */
function renderVoicesTab() {
  const cGrid = $("customVoicesGrid");
  if (!state.customVoices.length) {
    cGrid.innerHTML = `<div class="card" style="color:var(--muted)">暂无自定义克隆音色，请前往「录音与改造」录一段人声并保存。</div>`;
  } else {
    cGrid.innerHTML = state.customVoices
      .map((v) => `
      <div class="voice-card" data-vid="${v.id}">
        <div class="voice-head">
          <div class="voice-avatar clone">${escapeHtml((v.name || "声")[0])}</div>
          <div class="voice-name">${escapeHtml(v.name)}</div>
          <span class="voice-tag">克隆音色</span>
        </div>
        <div class="voice-desc">参考文案：${escapeHtml(v.ref_text || "（未填）")}</div>
        <audio controls src="/api/audio/voices/${encodeURIComponent(v.audio_file)}"></audio>
        <div class="btn-row">
          <button class="btn accent sm" data-vact="preview-clone">克隆试听</button>
          <button class="btn danger-ghost sm" data-vact="delete-clone">删除</button>
        </div>
      </div>`)
      .join("");
  }

  $("builtinVoicesGrid").innerHTML = state.builtinSpeakers
    .map((s) => {
      const avCls = s.gender === "女" ? "female" : "male";
      const ch = (s.name || "V")[0];
      return `
      <div class="voice-card" data-sid="${s.id}">
        <div class="voice-head">
          <div class="voice-avatar ${avCls}">${escapeHtml(ch)}</div>
          <div class="voice-name">${escapeHtml(s.name)}</div>
          <span class="voice-tag">${s.gender}</span>
        </div>
        <div class="voice-desc">${escapeHtml(s.desc)}</div>
        <div class="btn-row">
          <button class="btn primary sm" data-vact="preview-builtin">生成试听</button>
        </div>
      </div>`;
    })
    .join("");
}

async function previewVoice(voiceType, voiceId, label, btn) {
  const text = $("previewTextInput").value.trim() || "你好，欢迎使用声绘工作室。";
  const oldText = btn.textContent;
  btn.disabled = true;
  btn.textContent = "生成中…";
  try {
    const r = await api("/api/voices/preview", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        voice_type: voiceType,
        voice_id: voiceId,
        text,
        language: "chinese",
        clone_model: $("globalCloneModel").value,
      }),
    });
    updateModelStatus(r.model_status);
    $("voicePreviewBar").classList.remove("hidden");
    $("voicePreviewLabel").textContent = `试听：${label} (${r.duration}s)`;
    $("voicePreviewAudio").src = `${r.url}?t=${Date.now()}`;
    $("voicePreviewAudio").play().catch(() => {});
  } catch (err) {
    showToast("试听失败：" + err.message, 4500);
  }
  btn.disabled = false;
  btn.textContent = oldText;
}

$("customVoicesGrid").addEventListener("click", async (e) => {
  const btn = e.target.closest("button[data-vact]");
  if (!btn) return;
  const vid = btn.closest(".voice-card").dataset.vid;
  const v = state.customVoices.find((x) => x.id === vid);
  if (btn.dataset.vact === "preview-clone") {
    await previewVoice("clone", vid, v?.name || vid, btn);
  } else if (btn.dataset.vact === "delete-clone") {
    const r = await api(`/api/voices/${encodeURIComponent(vid)}`, { method: "DELETE" });
    state.customVoices = r.custom_voices || [];
    renderVoicesTab();
    renderScriptLines();
    showToast("已删除克隆音色");
  }
});

$("builtinVoicesGrid").addEventListener("click", async (e) => {
  const btn = e.target.closest("button[data-vact]");
  if (!btn) return;
  const sid = btn.closest(".voice-card").dataset.sid;
  const sp = state.builtinSpeakers.find((x) => x.id === sid);
  await previewVoice("builtin", sid, sp?.name || sid, btn);
});

/* ==================== 4. 成品与字幕库 ==================== */
async function refreshOutputs() {
  const r = await api("/api/outputs");
  state.outputs = r.outputs || [];
  renderOutputsTab();
}

function renderOutputsTab() {
  const wrap = $("outputsList");
  if (!state.outputs.length) {
    wrap.innerHTML = `<div class="card" style="color:var(--muted);text-align:center;padding:34px">暂无成品文件，去「台词配音台」或「录音与改造」生成你的第一个作品吧。</div>`;
    return;
  }
  wrap.innerHTML = state.outputs
    .map((f) => {
      const isAudio = ["wav", "mp3", "m4a"].includes(f.ext);
      const pillCls = ["wav", "mp3", "srt"].includes(f.ext) ? f.ext : "wav";
      return `
      <div class="output-row">
        <div class="ext-pill ${pillCls}">${f.ext.toUpperCase()}</div>
        <div class="output-info">
          <div class="output-name">${escapeHtml(f.name)}</div>
          <div class="output-meta">${f.size_kb} KB · ${f.mtime}</div>
        </div>
        ${isAudio ? `<audio controls src="/api/audio/outputs/${encodeURIComponent(f.name)}"></audio>` : `<span class="badge">时间轴字幕</span>`}
        <button class="btn sm" data-oact="reveal" data-name="${escapeHtml(f.name)}">访达显示</button>
        <button class="btn danger-ghost sm" data-oact="del" data-name="${escapeHtml(f.name)}">删除</button>
      </div>`;
    })
    .join("");
}

async function revealOutput(name = "") {
  await api("/api/outputs/reveal", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
}

$("outputsList").addEventListener("click", async (e) => {
  const btn = e.target.closest("button[data-oact]");
  if (!btn) return;
  const name = btn.dataset.name;
  if (btn.dataset.oact === "reveal") {
    await revealOutput(name);
  } else if (btn.dataset.oact === "del") {
    const r = await api(`/api/outputs/${encodeURIComponent(name)}`, { method: "DELETE" });
    state.outputs = r.outputs || [];
    renderOutputsTab();
    showToast("已删除文件");
  }
});

$("btnRefreshOutputs").addEventListener("click", refreshOutputs);
$("btnOpenOutputsFolder").addEventListener("click", () => revealOutput(""));

bootstrap().catch((e) => showToast("初始化失败：" + e.message, 6000));
