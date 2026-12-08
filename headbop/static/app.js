/* Local preview playback; full commercial exports are authorized by the server. */
"use strict";

const $ = (id) => document.getElementById(id);
const defaults = { fps: 24, resolution: 640, aspect: "source", speed: 1, easing: "natural", squash: 0.25 };
const state = { project: null, busy: false, mode: "whole", motion: "auto", engine: "v2", selecting: false, selectionKind: "subject", rect: null, drag: null, image: null, mask: null, view: "source", videoURL: null, dirty: false, selectionRequired: false, files: { image: null, audio: null } };
const imageCanvas = $("image-canvas");
const imageContext = imageCanvas.getContext("2d");
let renderToken = 0;
let imageToken = 0;
let playbackFrame = 0;

const i18n = window.headbopI18n;
const text = (id, key, params = {}) => i18n.bindText($(id), key, params);
function messageError(key, params = {}) {
  const error = new Error(i18n.t(key, params));
  error.messageKey = key; error.messageParams = params;
  return error;
}
function notice(message, error = false) {
  const node = $("notice");
  if (!message) { $("queue-offer").hidden = true; i18n.unbind(node); node.textContent = ""; }
  else if (typeof message === "object") i18n.bindText(node, message.key, message.params);
  else text("notice", i18n.has(message) ? message : "error.unknown");
  node.classList.toggle("error", error);
  node.hidden = !message;
}

async function request(url, options = {}) {
  const { timeout = 30000, deadline = Infinity, responseType = "json", ...fetchOptions } = options;
  const remaining = Math.min(timeout, deadline - Date.now());
  if (remaining <= 0) throw messageError("error.request_timeout");
  const controller = new AbortController();
  const headers = new Headers(fetchOptions.headers);
  if (!["GET", "HEAD", "OPTIONS"].includes((fetchOptions.method || "GET").toUpperCase()) && window.headbopAuth?.csrf) {
    headers.set("X-CSRF-Token", window.headbopAuth.csrf);
  }
  let timer;
  const expired = new Promise((_, reject) => {
    timer = setTimeout(() => { controller.abort(); reject(messageError("error.request_timeout")); }, remaining);
  });
  try {
    // The same deadline covers headers AND consumption of a stalled response body.
    return await Promise.race([expired, (async () => {
      const response = await fetch(url, { ...fetchOptions, headers, signal: controller.signal });
      if (response.status === 401) window.headbopAuth?.expired();
      if (!response.ok) {
        if (response.status === 402) window.headbopCommerce?.open();
        let body = {};
        try { body = await response.json(); } catch (_) { /* A proxy may return HTML. */ }
        if (body.code === "queue_full") $("queue-offer").hidden = body.params?.premium !== false;
        const message = i18n.errorMessage(body);
        throw messageError(message.key, message.params);
      }
      if (response.status === 204) return null;
      return responseType === "blob" ? response.blob() : response.json();
    })()]);
  } finally { clearTimeout(timer); }
}

const audioTrim = new window.HeadbopAudioTrim(() => {
  localPreview?.stop(true);
  refreshControls();
});
const localPreview = new window.HeadbopLocalPreview({
  canvas: $("local-canvas"), status: $("local-status"), button: $("local-play"), stopButton: $("local-stop"),
});
const editorDraft = new window.HeadbopEditorDraft($("editor-draft-canvas"), $("editor-draft-status"), () => {
  $("editor-draft-stop").hidden = !editorDraft.running;
  imageCanvas.hidden = !state.project || state.view === "video" || !$("editor-draft-canvas").hidden;
  refreshControls();
});
$("editor-draft-play").addEventListener("click", async () => {
  if (state.busy || !state.project || !state.image || state.selecting || editorDraft.running) return;
  try { settings(); } catch (error) { handleError(error); return; }
  showView("source");
  setBusy(true, "editorDraft.loading");
  try {
    await editorDraft.play(async deadline => {
      const access = await window.headbopCommerce?.refresh();
      if (!access) throw messageError("error.network");
      if (!access.premium && !access.remaining) { window.headbopCommerce.open(); return null; }
      if (Date.now() >= deadline) throw messageError("error.request_timeout");
      if (state.dirty) await saveSettings(deadline);
      return state.project;
    }, request, state.image);
  } catch (error) { handleError(error); }
  finally { setBusy(false); }
});
$("editor-draft-stop").addEventListener("click", () => {
  editorDraft.stop();
  editorDraft.message("editorDraft.done");
});
$("local-play").addEventListener("headbop:local-change", refreshControls);
$("local-play").addEventListener("click", () => {
  if (state.busy || audioTrim.loading || !state.files.image || !state.files.audio || localPreview.running) return;
  const access = window.headbopCommerce?.access;
  if (access && !access.premium && access.remaining === 0) { window.headbopCommerce.open(); return; }
  if (editorDraft.running) editorDraft.stop();
  $("preview-video").pause();
  localPreview.play(state.files.image, state.files.audio, audioTrim);
});

function handleError(error) {
  const key = error.messageKey || (error instanceof TypeError ? "error.network" : (i18n.has(error.message) ? error.message : "error.unknown"));
  notice({ key, params: error.messageParams || {} }, true);
}

const brush = new window.HeadbopBrush({
  canvas: imageCanvas, redraw: drawImage, changed: refreshControls,
  limit: () => notice("brush.limit", true),
});

function renderButton(key, symbol) {
  const button = $("render-button");
  i18n.unbind(button);
  const icon = document.createElement("span"); icon.setAttribute("aria-hidden", "true"); icon.textContent = symbol;
  const label = document.createElement("span"); i18n.bindText(label, key);
  button.replaceChildren(icon, document.createTextNode(" "), label);
}

function setLinkEnabled(element, enabled) {
  element.classList.toggle("disabled", !enabled);
  element.setAttribute("aria-disabled", String(!enabled));
  element.tabIndex = enabled ? 0 : -1;
}

function refreshControls() {
  const hasProject = Boolean(state.project);
  const legacy = state.engine === "legacy";
  $("animation-controls").disabled = state.busy || !hasProject;
  $("v2-controls").disabled = legacy;
  $("analyze-button").disabled = state.busy || audioTrim.loading || !state.files.image || !state.files.audio;
  $("local-play").disabled = $("analyze-button").disabled || localPreview.running;
  $("editor-draft-tools").hidden = !hasProject;
  $("editor-draft-play").disabled = state.busy || !hasProject || !state.image || state.selecting
    || state.selectionRequired || editorDraft.running || (state.mode === "subject" && !state.project.segmentation.available);
  $("render-button").disabled = state.busy || !hasProject || state.selecting || state.selectionRequired || (state.mode === "subject" && !state.project.segmentation.available);
  $("clear-project").disabled = state.busy || !hasProject;
  $("import-button").disabled = state.busy;
  $("image-file").disabled = state.busy;
  $("audio-file").disabled = state.busy;
  audioTrim.setDisabled(state.busy);
  $("select-region").disabled = state.busy || !state.image;
  $("select-head").hidden = !hasProject || !state.project.segmentation.available || state.selectionRequired || state.mode !== "subject";
  $("select-head").disabled = state.busy || !state.image || legacy || brush.active;
  $("head-help").hidden = $("select-head").hidden || legacy;
  $("paint-region").disabled = state.busy || !state.image;
  brush.setDisabled(state.busy);
  for (const id of ["brush-add", "brush-erase", "brush-size", "brush-smart", "brush-cancel"]) $(id).disabled = state.busy;
  $("brush-undo").disabled = state.busy || !brush.strokes.length;
  $("brush-redo").disabled = state.busy || !brush.undone.length;
  $("brush-clear").disabled = state.busy || (!brush.canApply && brush.base === "empty");
  $("brush-apply").disabled = state.busy || !brush.canApply;
  $("brush-add").setAttribute("aria-pressed", String(brush.mode === "add"));
  $("brush-erase").setAttribute("aria-pressed", String(brush.mode === "erase"));
  text("brush-status", brush.canApply ? "brush.status" : "brush.empty", { count: brush.strokes.length + (brush.current ? 1 : 0) });
  $("cancel-selection").disabled = state.busy;
  $("apply-selection").disabled = state.busy || !state.rect || state.rect[2] < 0.02 || state.rect[3] < 0.02;
  $("preview-tools").hidden = !hasProject;
  $("timeline-seek").disabled = state.busy || !state.videoURL || state.selecting;
  text("engine-note", legacy ? "Motor original: mantém o movimento e a saída dos projetos antigos. Selecione Headbop 2.0 para usar os novos ajustes." : "O modo Auto acompanha a energia e os ataques da música.");
  $("output-label").textContent = `${$("fps").value} FPS`;
  setLinkEnabled($("download-project"), hasProject && !state.busy && !brush.active && !state.selectionRequired);
  setLinkEnabled($("download-video"), Boolean(state.videoURL) && !state.busy);
  document.body.classList.toggle("busy", state.busy);
  document.querySelectorAll("[data-mode]").forEach((button) => {
    const active = button.dataset.mode === state.mode;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", String(active));
  });
  document.querySelectorAll("[data-motion]").forEach((button) => {
    const active = button.dataset.motion === state.motion;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", String(active));
    button.disabled = legacy && button.dataset.motion === "auto";
  });
  document.querySelectorAll("[data-view]").forEach((button) => {
    const view = button.dataset.view;
    button.setAttribute("aria-pressed", String(view === state.view));
    button.disabled = state.busy || state.selecting || (view === "video" && !state.videoURL) || (view === "mask" && !state.mask);
  });
  $("segmentation-info").hidden = !hasProject || state.mode !== "subject";
  if (hasProject) {
    const segmentation = state.project.segmentation;
    text("segmentation-message", segmentation.warning || (segmentation.available ? "Recorte disponível. Você pode ajustar a seleção na imagem." : "Recorte indisponível. Selecione a região do personagem na imagem."));
  }
}

function updateProgress(percent = null) {
  const track = $("render-progress-track");
  const fill = $("render-progress-fill");
  const known = Number.isFinite(percent);
  track.classList.toggle("indeterminate", !known);
  if (known) {
    const value = Math.max(0, Math.min(100, Math.floor(percent)));
    track.setAttribute("aria-valuenow", String(value));
    fill.style.width = `${value}%`;
    i18n.bindAttribute(track, "aria-valuetext", "progress.percent", { percent: value });
    text("render-progress-detail", "progress.percent", { percent: value });
  } else {
    track.removeAttribute("aria-valuenow");
    fill.style.width = "";
    i18n.bindAttribute(track, "aria-valuetext", "Processando…");
    text("render-progress-detail", "Processando…");
  }
}

function setBusy(value, label = "Preparando seu movimento…") {
  state.busy = value;
  if (value) { localPreview.stop(true); if (editorDraft.running) editorDraft.stop(); }
  $("render-overlay").hidden = !value;
  text("render-label", label);
  if (value) {
    $("render-overlay").dataset.phase = "prepare";
    $("render-steps").hidden = true;
    text("render-operation", "render.operation");
    text("render-note", "render.keepOpen");
    updateProgress();
  }
  refreshControls();
}

function previewStatus(key, kind = "") {
  text("preview-state", key);
  $("preview-state").className = `preview-state ${kind}`;
}

function showView(view) {
  if (view === "video" && !state.videoURL) return;
  if (editorDraft.running) editorDraft.stop();
  state.view = view;
  const video = $("preview-video");
  if (view !== "video") video.pause();
  video.hidden = view !== "video";
  imageCanvas.hidden = !state.project || view === "video";
  const note = $("inspection-note");
  note.hidden = !["mask", "rig"].includes(view);
  if (view === "mask") i18n.bindText(note, "O quadriculado mostra as áreas transparentes do recorte. Ajuste a seleção se houver partes faltando.");
  if (view === "rig") {
    const rig = state.project.rig;
    i18n.bindText(note, rig?.warning || (rig?.kind === "head-body" ? "Pivôs de corpo e cabeça. Marque a cabeça para ajustar a divisão das camadas." : "Movimento em uma camada. Marque a cabeça para tentar separar cabeça e corpo."));
  }
  if (!state.selecting) text("preview-caption", view === "video" ? (state.previewOnly ? "commerce.previewCaption" : "Este é o mesmo MP4 que você vai baixar") : { source: "Imagem de origem", mask: "Máscara do personagem", rig: "Pivôs de rotação · corpo em verde, cabeça em âmbar" }[view]);
  drawImage();
  refreshControls();
}

function invalidatePreview() {
  const video = $("preview-video");
  video.pause();
  video.hidden = true;
  video.removeAttribute("src");
  video.load();
  state.videoURL = null;
  $("download-video").href = "#";
  $("timeline-seek").value = 0;
  showView("source");
  previewStatus("AJUSTES PENDENTES", "dirty");
  text("preview-caption", "Imagem de origem — gere o preview para ver o movimento");
  text("render-hint", "Gere o preview para aplicar os ajustes e ouvir a música.");
  renderButton("Gerar preview", "▶︎");
  updatePlayhead();
}

function dirty() {
  if (!state.project) return;
  state.dirty = true;
  invalidatePreview();
}

function settings() {
  const bpm = Number($("bpm").value);
  if (!Number.isFinite(bpm) || bpm < 40 || bpm > 240) throw new Error("Informe um BPM entre 40 e 240.");
  const output = state.engine === "legacy" ? defaults : { fps: Number($("fps").value), resolution: Number($("resolution").value), aspect: $("aspect").value, speed: Number($("speed").value), easing: $("easing").value, squash: Number($("squash").value) };
  return { mode: state.mode, motion: state.motion, engine: state.engine, bpm, intensity: Number($("intensity").value), ...output };
}

function durationText(seconds, precise = false) {
  const value = Math.max(0, Number.isFinite(seconds) ? seconds : 0);
  return `${String(Math.floor(value / 60)).padStart(2, "0")}:${String(Math.floor(value % 60)).padStart(2, "0")}${precise ? `.${Math.floor(value * 10) % 10}` : ""}`;
}

function drawBeats() {
  const canvas = $("beat-canvas");
  const width = Math.max(1, canvas.clientWidth);
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  canvas.width = width * dpr;
  canvas.height = 64 * dpr;
  const context = canvas.getContext("2d");
  context.scale(dpr, dpr);
  context.strokeStyle = "#35402a";
  context.beginPath(); context.moveTo(0, 58); context.lineTo(width, 58); context.stroke();
  if (!state.project) return;
  const { beats = [], intensity = [], energy = [], onsets = [], silences = [] } = state.project.analysis;
  const duration = state.project.duration;
  const position = (time) => Math.max(1, Math.min(width - 1, time / duration * width));
  silences.forEach(([start, end]) => { context.fillStyle = "#080b0666"; context.fillRect(position(start), 0, position(end) - position(start), 58); });
  if (energy.length) {
    context.beginPath(); context.moveTo(0, 58);
    energy.forEach((sample) => context.lineTo(position(sample.time), 56 - Math.max(0, Math.min(1, sample.value)) * 48));
    context.lineTo(width, 58); context.closePath(); context.fillStyle = "#748f424d"; context.fill();
    context.beginPath();
    energy.forEach((sample, index) => { const x = position(sample.time); const y = 56 - Math.max(0, Math.min(1, sample.value)) * 48; if (index) context.lineTo(x, y); else context.moveTo(x, y); });
    context.strokeStyle = "#748f42"; context.stroke();
  }
  beats.forEach((time, index) => {
    const height = 9 + Math.max(0, Math.min(1, intensity[index] || 0)) * 32;
    context.fillStyle = index % 4 === 0 ? "#d0f36a" : "#8da957";
    context.fillRect(position(time), 58 - height, 2, height);
  });
  onsets.forEach((time) => {
    const x = position(time); context.fillStyle = "#eabc69";
    context.beginPath(); context.moveTo(x, 2); context.lineTo(x - 3, 7); context.lineTo(x + 3, 7); context.closePath(); context.fill();
  });
  if (state.videoURL) {
    const x = position($("preview-video").currentTime || 0);
    context.strokeStyle = "#f2f4e9"; context.lineWidth = 1.5;
    context.beginPath(); context.moveTo(x, 0); context.lineTo(x, 62); context.stroke();
  }
}

function updatePlayhead() {
  const current = state.videoURL ? $("preview-video").currentTime || 0 : 0;
  $("timeline-seek").value = current;
  $("playhead-label").value = durationText(current, true);
  i18n.bindAttribute($("timeline-seek"), "aria-valuetext", "timeline.position", { current: durationText(current, true), duration: durationText(state.project?.duration || 0, true) });
  drawBeats();
}

function animatePlayhead() {
  updatePlayhead();
  if (!$("preview-video").paused) playbackFrame = requestAnimationFrame(animatePlayhead);
}

function drawImage() {
  if (!state.image) return;
  const width = imageCanvas.width;
  const height = imageCanvas.height;
  imageContext.clearRect(0, 0, width, height);
  if (state.view === "mask" && state.mask && !state.selecting) {
    const tile = Math.max(12, Math.round(width / 24));
    for (let y = 0; y < height; y += tile) for (let x = 0; x < width; x += tile) {
      imageContext.fillStyle = (Math.floor(x / tile) + Math.floor(y / tile)) % 2 ? "#30372b" : "#1f261a";
      imageContext.fillRect(x, y, tile, tile);
    }
    imageContext.drawImage(state.mask, 0, 0, width, height);
  } else imageContext.drawImage(state.image, 0, 0, width, height);
  if (state.view === "rig" && !state.selecting) {
    const rig = state.project.rig;
    if (rig?.head_rect) {
      const [x, y, w, h] = rig.head_rect;
      imageContext.strokeStyle = "#eabc69"; imageContext.lineWidth = Math.max(2, width / 300);
      imageContext.setLineDash([width / 50, width / 75]);
      imageContext.strokeRect(x * width, y * height, w * width, h * height); imageContext.setLineDash([]);
    }
    const pivots = rig?.pivots || {};
    if (pivots.body && pivots.head) {
      imageContext.strokeStyle = "#f2f4e999"; imageContext.lineWidth = Math.max(1, width / 400);
      imageContext.beginPath(); imageContext.moveTo(pivots.body[0] * width, pivots.body[1] * height); imageContext.lineTo(pivots.head[0] * width, pivots.head[1] * height); imageContext.stroke();
    }
    Object.entries(pivots).forEach(([name, point]) => {
      if (!Array.isArray(point)) return;
      const x = point[0] * width; const y = point[1] * height; const radius = Math.max(6, width / 65);
      imageContext.strokeStyle = "#10110e"; imageContext.lineWidth = Math.max(4, width / 130);
      imageContext.beginPath(); imageContext.arc(x, y, radius, 0, Math.PI * 2); imageContext.stroke();
      imageContext.strokeStyle = name === "head" ? "#eabc69" : "#d0f36a"; imageContext.lineWidth = Math.max(2, width / 260);
      imageContext.stroke(); imageContext.beginPath(); imageContext.moveTo(x - radius * 1.5, y); imageContext.lineTo(x + radius * 1.5, y); imageContext.moveTo(x, y - radius * 1.5); imageContext.lineTo(x, y + radius * 1.5); imageContext.stroke();
    });
  }
  if (state.selecting && !brush.active && state.rect) {
    const [x, y, w, h] = state.rect;
    imageContext.fillStyle = "rgba(10, 15, 5, .53)";
    imageContext.beginPath(); imageContext.rect(0, 0, width, height); imageContext.rect(x * width, y * height, w * width, h * height); imageContext.fill("evenodd");
    imageContext.strokeStyle = state.selectionKind === "head" ? "#eabc69" : "#d0f36a";
    imageContext.lineWidth = Math.max(2, width / 350);
    imageContext.strokeRect(x * width, y * height, w * width, h * height);
  }
  brush.draw(imageContext);
}

function loadImage(url) {
  return new Promise((resolve, reject) => {
    const image = new Image();
    const timer = setTimeout(() => { image.onload = image.onerror = null; image.src = ""; reject(messageError("error.request_timeout")); }, 30000);
    image.onload = () => { clearTimeout(timer); resolve(image); };
    image.onerror = () => { clearTimeout(timer); reject(messageError("Não foi possível carregar a imagem. Tente abrir o projeto novamente.")); };
    image.src = url;
  });
}

async function loadMask(project) {
  editorDraft.reset();
  editorDraft.message("editorDraft.hint");
  state.mask = null;
  const token = ++imageToken;
  const url = project.mask_url || project.foreground_url;
  if (url && project.segmentation.available) {
    try {
      const mask = await loadImage(`${url}${url.includes("?") ? "&" : "?"}v=${Date.now()}`);
      if (token === imageToken && state.project?.id === project.id) state.mask = mask;
    } catch (_) { /* Source and manual selection remain usable if the mask cannot load. */ }
  }
  if (token === imageToken) { drawImage(); refreshControls(); }
}

function updateSummary() {
  const project = state.project;
  text("beat-summary", "summary.beats", { duration: project.duration.toFixed(1), count: project.keyframes.length });
}

function rangeLabels() {
  $("intensity-value").value = `${Math.round(Number($("intensity").value) * 100)}%`;
  $("speed-value").value = `${Number($("speed").value)}×`;
  $("squash-value").value = `${Math.round(Number($("squash").value) * 100)}%`;
}

async function loadProject(project, reuseMedia = false) {
  const reuse = reuseMedia && state.project?.id === project.id && state.image
    && JSON.stringify(state.project.rig) === JSON.stringify(project.rig);
  state.project = project;
  state.mode = project.settings.mode;
  state.motion = project.settings.motion;
  state.engine = project.settings.engine || "legacy";
  if (!reuse) { state.image = null; state.mask = null; }
  state.dirty = false;
  state.selectionRequired = false;
  cancelSelection(); brush.reset();
  $("engine").value = state.engine;
  $("bpm").value = Number(project.settings.bpm).toFixed(1).replace(/\.0$/, "");
  $("intensity").value = project.settings.intensity;
  for (const [name, fallback] of Object.entries(defaults)) $(name).value = project.settings[name] ?? fallback;
  rangeLabels();
  $("detected-bpm").textContent = Math.round(project.analysis.bpm);
  $("beat-count").textContent = project.analysis.beats.length;
  $("duration-label").textContent = durationText(project.duration, true);
  $("timeline-seek").max = project.duration;
  updateSummary();
  $("stage-empty").hidden = true;
  $("download-project").href = `/api/projects/${encodeURIComponent(project.id)}/export`;
  invalidatePreview();
  if (reuse) { drawImage(); refreshControls(); return; }
  try {
    const image = await loadImage(project.image_url);
    if (state.project?.id !== project.id) return;
    state.image = image;
    const scale = Math.min(1, 1200 / Math.max(image.naturalWidth, image.naturalHeight));
    imageCanvas.width = Math.round(image.naturalWidth * scale);
    imageCanvas.height = Math.round(image.naturalHeight * scale);
    drawImage();
  } catch (_) { notice("Não foi possível carregar a imagem. Tente abrir o projeto novamente.", true); }
  await loadMask(project);
  refreshControls();
  window.headbopAuth?.refreshProjects();
}

function chooseFile(kind, file) {
  if (!file) return;
  if (file.size > 20 * 1024 * 1024) { notice("Cada arquivo pode ter até 20 MB. Escolha um arquivo menor.", true); return; }
  localPreview.reset();
  state.files[kind] = file;
  i18n.unbind($(`${kind}-name`));
  $(`${kind}-name`).textContent = file.name;
  $(`${kind}-drop`).classList.add("selected");
  if (kind === "audio") audioTrim.load(file);
  notice(""); refreshControls();
}

for (const kind of ["image", "audio"]) {
  $(`${kind}-file`).addEventListener("change", (event) => chooseFile(kind, event.target.files[0]));
  const drop = $(`${kind}-drop`);
  drop.addEventListener("dragover", (event) => { event.preventDefault(); if (!state.busy) drop.classList.add("dragging"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("dragging"));
  drop.addEventListener("drop", (event) => { event.preventDefault(); drop.classList.remove("dragging"); if (!state.busy) chooseFile(kind, event.dataTransfer.files[0]); });
}

$("upload-form").noValidate = true; // Dropped File objects are stored without mutating native file inputs.
$("upload-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (state.busy || audioTrim.loading || !state.files.image || !state.files.audio) return;
  notice(""); setBusy(true, "Encontrando o ritmo da sua música…");
  let created = false;
  try {
    const [clip] = await Promise.all([
      localPreview.uploadClip(state.files.audio, audioTrim),
      window.headbopAuth?.ensure?.(),
    ]);
    const body = new FormData();
    body.append("image", state.files.image);
    body.append("audio", clip || state.files.audio);
    if (!clip) audioTrim.append(body);
    await loadProject(await request("/api/projects", { method: "POST", body, timeout: 120000 })); created = true;
  }
  catch (error) { handleError(error); }
  finally { setBusy(false); }
  if (created) {
    state.selectionRequired = false;
    previewStatus("commerce.autoReady"); text("render-hint", "commerce.autoHint");
    refreshControls();
  }
});

document.querySelectorAll("[data-mode]").forEach((button) => button.addEventListener("click", () => {
  if (state.busy || !state.project) return;
  state.mode = button.dataset.mode;
  cancelSelection();
  if (state.mode === "whole") { state.selectionRequired = false; notice("brush.whole"); }
  else if (state.selectionRequired || !state.project.segmentation.available) startBrush(false);
  dirty();
}));
document.querySelectorAll("[data-motion]").forEach((button) => button.addEventListener("click", async () => {
  if (!state.project || state.busy) return;
  if (state.engine === "legacy") { state.motion = button.dataset.motion; dirty(); return; }
  setBusy(true);
  try {
    if (state.dirty) await saveSettings();
    await loadProject(await request(`/api/projects/${state.project.id}/preset?motion=${button.dataset.motion}`, { method: "POST" }), true);
  } catch (error) { handleError(error); }
  finally { setBusy(false); }
}));
document.querySelectorAll("[data-view]").forEach((button) => button.addEventListener("click", () => showView(button.dataset.view)));
$("engine").addEventListener("change", () => {
  state.engine = $("engine").value;
  if (state.engine === "legacy") {
    if (state.motion === "auto") state.motion = "smooth";
    for (const [name, value] of Object.entries(defaults)) $(name).value = value;
    rangeLabels();
  }
  cancelSelection(); dirty();
});
$("bpm").addEventListener("input", dirty);
$("bpm-down").addEventListener("click", () => { $("bpm").value = Math.max(40, Number($("bpm").value) - 1); dirty(); });
$("bpm-up").addEventListener("click", () => { $("bpm").value = Math.min(240, Number($("bpm").value) + 1); dirty(); });
for (const name of ["intensity", "speed", "squash"]) $(name).addEventListener("input", () => { rangeLabels(); dirty(); });
for (const name of ["fps", "resolution", "aspect", "easing"]) $(name).addEventListener("change", dirty);

async function saveSettings(deadline = Infinity) {
  const project = await request(`/api/projects/${state.project.id}/settings`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(settings()), deadline });
  state.project = project;
  state.dirty = false;
  updateSummary();
  return project;
}

function renderBudgetSeconds(result) {
  const value = result?.timeout_seconds;
  // The bounded priority queue includes an aging allowance. The server supplies that
  // finite budget once; status polling must never extend the overall deadline.
  return Number.isFinite(value) && value > 0 ? Math.min(value, 10830) : 1830;
}

async function renderProject(full = false) {
  if (!state.project || state.busy || state.selecting || state.selectionRequired) return;
  if (!full && !await window.headbopCommerce?.canRender()) return;
  try { settings(); } catch (error) { handleError(error); return; }
  const token = ++renderToken;
  let deadline = Date.now() + 30000;
  notice(""); setBusy(true, "Renderizando cada batida…"); previewStatus("RENDERIZANDO");
  $("render-steps").hidden = false;
  text("render-operation", full ? "render.full" : "render.preview");
  try {
    if (state.dirty) await saveSettings(deadline);
    const endpoint = `/api/projects/${state.project.id}/render`;
    const accepted = await request(endpoint + (full ? "?full=true" : ""), { method: "POST", deadline });
    $("cancel-render").hidden = false;
    deadline = Date.now() + renderBudgetSeconds(accepted) * 1000;
    while (token === renderToken) {
      const result = await request(endpoint, { deadline });
      if (result.status === "queued") {
        $("render-overlay").dataset.phase = "queue";
        text("render-label", "Na fila de renderização…");
        text("render-note", "render.queueNote");
      }
      if (result.status === "rendering") {
        $("render-overlay").dataset.phase = "encode";
        text("render-label", "Renderizando cada batida…");
        text("render-note", "render.encodeNote");
      }
      if (Number.isFinite(result.progress)) updateProgress(result.status === "ready" ? 100 : Math.min(99, result.progress));
      if (result.status === "error") { const message = i18n.errorMessage({ code: result.code || "render_failed", detail: result.error, params: result.params }); throw messageError(message.key, message.params); }
      if (result.status === "ready") {
        $("render-overlay").dataset.phase = "ready";
        updateProgress(100);
        state.previewOnly = Boolean(result.preview_only);
        state.videoURL = `${result.video_url || `/api/projects/${state.project.id}/video`}?v=${Date.now()}`;
        const video = $("preview-video"); video.src = state.videoURL; video.load();
        state.dirty = false; showView("video");
        previewStatus("PRONTO PARA DAR PLAY", "ready");
        text("render-hint", "Dê play no vídeo ou baixe sua criação.");
        renderButton("Gerar novamente", "↻");
        $("download-video").href = `/api/projects/${state.project.id}/video?download=true`;
        await window.headbopCommerce?.refresh();
        text("timeline-hint", "Arraste a linha do tempo ou toque no mapa para explorar o vídeo.");
        notice("Seu vídeo está pronto. Use o play da prévia para ouvir e assistir.");
        updatePlayhead(); break;
      }
      if (Date.now() >= deadline) throw new Error("A renderização está demorando mais que o esperado. Tente novamente para consultar ou gerar o vídeo.");
      await new Promise((resolve) => setTimeout(resolve, Math.min(1000, Math.max(0, deadline - Date.now()))));
    }
  } catch (error) { handleError(error); previewStatus("REVISE E TENTE NOVAMENTE", "dirty"); }
  finally {
    $("cancel-render").hidden = true; setBusy(false);
    const access = await window.headbopCommerce?.refresh();
    if (state.videoURL && access && !access.premium && access.remaining === 0) window.headbopCommerce.open();
  }
}
$("render-button").addEventListener("click", () => renderProject());
$("cancel-render").addEventListener("click", async () => {
  $("cancel-render").disabled = true;
  try { await request(`/api/projects/${state.project.id}/render/cancel`, { method: "POST" }); }
  catch (error) { handleError(error); }
  finally { $("cancel-render").disabled = false; }
});

function cancelSelection() {
  brush.close(); $("brush-panel").hidden = true;
  state.selecting = false; state.rect = null; state.drag = null;
  imageCanvas.classList.remove("selecting"); $("selection-toolbar").hidden = true;
  drawImage(); refreshControls();
}

function startSelection(kind) {
  if (!state.image || state.busy) return;
  cancelSelection();
  state.selectionKind = kind;
  showView("source"); state.selecting = true; state.rect = null;
  imageCanvas.classList.add("selecting"); $("selection-toolbar").hidden = false;
  text("selection-instruction", kind === "head" ? "Arraste um retângulo ao redor da cabeça. O pivô ficará na base, perto do pescoço." : "Arraste para envolver o personagem. Inclua uma pequena margem de fundo.");
  text("apply-selection", kind === "head" ? "Aplicar cabeça" : "Aplicar recorte");
  text("preview-caption", kind === "head" ? "Seleção manual da cabeça" : "Seleção manual do personagem");
  drawImage(); refreshControls();
  $("stage").scrollIntoView({ behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth", block: "center" });
}
$("select-region").addEventListener("click", () => startSelection("subject"));
$("select-head").addEventListener("click", () => startSelection("head"));
$("cancel-selection").addEventListener("click", () => { cancelSelection(); showView(state.videoURL ? "video" : "source"); });

function pointerPosition(event) {
  const bounds = imageCanvas.getBoundingClientRect();
  return [Math.max(0, Math.min(1, (event.clientX - bounds.left) / bounds.width)), Math.max(0, Math.min(1, (event.clientY - bounds.top) / bounds.height))];
}
imageCanvas.addEventListener("pointerdown", (event) => {
  if (!state.selecting || brush.active || state.busy) return;
  event.preventDefault(); state.drag = pointerPosition(event); state.rect = [state.drag[0], state.drag[1], 0, 0];
  imageCanvas.setPointerCapture(event.pointerId); drawImage();
});
imageCanvas.addEventListener("pointermove", (event) => {
  if (!state.drag || !state.selecting || brush.active || state.busy) return;
  event.preventDefault(); const point = pointerPosition(event);
  state.rect = [Math.min(state.drag[0], point[0]), Math.min(state.drag[1], point[1]), Math.abs(point[0] - state.drag[0]), Math.abs(point[1] - state.drag[1])];
  drawImage(); refreshControls();
});
function endPointer(event) {
  if (brush.active) return;
  if (imageCanvas.hasPointerCapture(event.pointerId)) imageCanvas.releasePointerCapture(event.pointerId);
  state.drag = null; refreshControls();
}
imageCanvas.addEventListener("pointerup", endPointer);
imageCanvas.addEventListener("pointercancel", endPointer);

$("apply-selection").addEventListener("click", async () => {
  if (!state.rect || !state.project || state.busy) return;
  const head = state.selectionKind === "head";
  const body = head ? { head_rect: state.rect.slice() } : { rect: state.rect.slice() };
  setBusy(true, head ? "Ajustando as camadas e os pivôs…" : "Separando o personagem do fundo…"); notice("");
  try {
    const project = await request(`/api/projects/${state.project.id}/${head ? "rig" : "segment"}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    state.project = project; state.selectionRequired = false;
    if (!head) state.mode = "subject";
    cancelSelection(); dirty(); updateSummary(); await loadMask(project);
    if (head) { showView("rig"); notice(project.rig?.warning || "Cabeça marcada. Gere o preview para conferir o movimento."); }
    else notice(project.segmentation.available ? "Recorte aplicado. Gere o preview para conferir o resultado." : (project.segmentation.warning || "Não foi possível recortar. Tente uma seleção com mais contraste."), !project.segmentation.available);
  } catch (error) { handleError(error); }
  finally { setBusy(false); }
});

function startBrush(useExisting = true) {
  if (!state.image || state.busy) return;
  cancelSelection(); showView("source");
  state.selecting = true; state.selectionKind = "paint"; state.rect = null;
  $("brush-panel").hidden = false;
  brush.smart = $("brush-smart").checked;
  brush.radius = Number($("brush-size").value) / 100;
  brush.open(useExisting && !state.selectionRequired ? state.mask : null);
  text("preview-caption", "brush.title");
  text("render-hint", "brush.startHint");
  refreshControls(); drawImage();
  $("stage").scrollIntoView({ behavior: "instant", block: "center" });
  imageCanvas.focus({ preventScroll: true });
}
$("paint-region").addEventListener("click", () => startBrush(true));
$("brush-add").addEventListener("click", () => brush.setMode("add"));
$("brush-erase").addEventListener("click", () => brush.setMode("erase"));
$("brush-undo").addEventListener("click", () => brush.undo());
$("brush-redo").addEventListener("click", () => brush.redo());
$("brush-clear").addEventListener("click", () => brush.clear());
$("brush-size").addEventListener("input", () => {
  brush.radius = Number($("brush-size").value) / 100;
  $("brush-size-value").value = `${$("brush-size").value}%`; brush.schedule();
});
$("brush-smart").addEventListener("change", () => { brush.smart = $("brush-smart").checked; });
$("brush-cancel").addEventListener("click", () => { cancelSelection(); showView(state.videoURL ? "video" : "source"); });
$("brush-apply").addEventListener("click", async () => {
  if (!state.project || state.busy || !brush.canApply) return;
  const payload = brush.payload();
  setBusy(true, "brush.applying"); notice("");
  try {
    const project = await request(`/api/projects/${state.project.id}/paint`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload), timeout: 60000,
    });
    state.project = project; state.mode = "subject"; state.selectionRequired = false;
    cancelSelection(); brush.reset(); dirty(); updateSummary(); await loadMask(project);
    showView("mask"); notice("brush.applied");
    window.headbopAuth?.refreshProjects();
  } catch (error) { handleError(error); }
  finally { setBusy(false); }
});
for (const node of document.querySelectorAll("#brush-panel [data-i18n], #paint-region[data-i18n]")) i18n.bindText(node, node.dataset.i18n);
for (const node of document.querySelectorAll("#brush-panel [data-i18n-aria]")) i18n.bindAttribute(node, "aria-label", node.dataset.i18nAria);
i18n.bindAttribute(imageCanvas, "aria-label", "brush.canvas");

function seekTo(time) {
  if (!state.videoURL || state.busy || state.selecting) return;
  const video = $("preview-video");
  if (video.readyState < 1) return;
  video.currentTime = Math.max(0, Math.min(state.project.duration, time));
  showView("video"); updatePlayhead();
}
$("timeline-seek").addEventListener("input", (event) => seekTo(Number(event.target.value)));
$("beat-canvas").addEventListener("click", (event) => {
  if (!state.project) return;
  const bounds = event.currentTarget.getBoundingClientRect(); seekTo((event.clientX - bounds.left) / bounds.width * state.project.duration);
});

$("import-button").addEventListener("click", () => $("import-file").click());
$("import-file").addEventListener("change", async (event) => {
  const file = event.target.files[0];
  if (!file || state.busy) return;
  event.target.value = "";
  if (file.size > 56 * 1024 * 1024) { notice("O projeto XML deve ter até 56 MiB.", true); return; }
  const body = new FormData(); body.append("file", file);
  setBusy(true, "Abrindo seu projeto…"); notice("");
  try { await window.headbopAuth?.ensure?.(); await loadProject(await request("/api/import", { method: "POST", body, timeout: 120000 })); notice("Projeto Headbop importado. Gere o preview com os ajustes salvos."); }
  catch (error) { handleError(error); }
  finally { setBusy(false); }
});

$("download-project").addEventListener("click", async (event) => {
  event.preventDefault();
  if (!state.project || state.busy) return;
  if (brush.active || state.selectionRequired) { notice("brush.pending", true); return; }
  if (!await window.headbopCommerce?.requirePremium()) return;
  try { settings(); } catch (error) { handleError(error); return; }
  setBusy(true, "Salvando imagem, áudio e movimento…"); notice("");
  try {
    if (state.dirty) await saveSettings();
    const blob = await request(`/api/projects/${state.project.id}/export`, { responseType: "blob", timeout: 120000 });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a"); anchor.href = url; anchor.download = "headbop-project.xml";
    document.body.appendChild(anchor); anchor.click(); anchor.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
    notice("Projeto exportado no formato Headbop XML. Use “Abrir projeto” para continuar depois.");
  } catch (error) { handleError(error); }
  finally { setBusy(false); }
});
$("download-video").addEventListener("click", async (event) => {
  event.preventDefault();
  if (!state.project || state.busy || !state.videoURL) return;
  if (!await window.headbopCommerce?.requirePremium()) return;
  if (state.previewOnly) await renderProject(true);
  if (state.previewOnly || !state.videoURL) return;
  try {
    const blob = await request(`/api/projects/${state.project.id}/video?download=true`, { responseType: "blob", timeout: 120000 });
    const url = URL.createObjectURL(blob), anchor = document.createElement("a");
    anchor.href = url; anchor.download = "headbop.mp4"; document.body.append(anchor); anchor.click(); anchor.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  } catch (error) { handleError(error); }
});

$("clear-project").addEventListener("click", async () => {
  if (!state.project || state.busy) return;
  setBusy(true, "Removendo arquivos desta sessão…"); notice("");
  try {
    await request(`/api/projects/${state.project.id}`, { method: "DELETE" });
    window.headbopAuth?.refreshProjects();
    renderToken += 1; imageToken += 1;
    localPreview.reset();
    editorDraft.reset();
    state.project = null; state.image = null; state.mask = null; state.files = { image: null, audio: null }; state.dirty = false; state.selectionRequired = false;
    brush.reset();
    state.mode = "whole"; state.motion = "auto"; state.engine = "v2";
    $("engine").value = "v2";
    for (const [name, value] of Object.entries(defaults)) $(name).value = value;
    $("bpm").value = 120; $("intensity").value = 1; rangeLabels();
    invalidatePreview(); cancelSelection(); $("upload-form").reset();
    text("image-name", "Escolha uma imagem"); text("audio-name", "Escolha sua música");
    $("image-drop").classList.remove("selected"); $("audio-drop").classList.remove("selected");
    $("stage-empty").hidden = false; $("detected-bpm").textContent = "—"; $("beat-count").textContent = "—"; $("duration-label").textContent = "—";
    text("beat-summary", "A sua música define o movimento."); text("render-hint", "Adicione seus arquivos para gerar a animação.");
    text("preview-caption", "Preview fiel ao MP4 exportado"); text("timeline-hint", "Depois do render, arraste a linha do tempo para explorar o vídeo.");
    previewStatus("AGUARDANDO ARQUIVOS"); drawBeats(); notice("Arquivos do projeto removidos deste servidor.");
  } catch (error) { handleError(error); }
  finally { setBusy(false); }
});

window.addEventListener("resize", drawBeats);
const previewVideo = $("preview-video");
for (const event of ["timeupdate", "seeked", "loadedmetadata", "pause", "ended"]) previewVideo.addEventListener(event, updatePlayhead);
previewVideo.addEventListener("play", () => { localPreview.stop(true); if (editorDraft.running) editorDraft.stop(); cancelAnimationFrame(playbackFrame); animatePlayhead(); });
previewVideo.addEventListener("error", () => {
  if (previewVideo.getAttribute("src")) notice("O navegador não conseguiu reproduzir o vídeo. Baixe o MP4 para abri-lo em um player compatível.", true);
});
refreshControls(); drawBeats();

/* Language persists between visits; change labels without resetting project state. */
const languagePicker = $("language-select");
if (window.headbopI18n && languagePicker) {
  languagePicker.value = window.headbopI18n.language;
  languagePicker.addEventListener("change", () => window.headbopI18n.setLanguage(languagePicker.value));
}

// Restore an owned project from the account history without creating duplicate work.
document.addEventListener("headbop:open-project", async (event) => {
  if (state.busy || !event.detail?.id) return;
  notice(""); setBusy(true, "Abrindo seu projeto…");
  try { await loadProject(await request(`/api/projects/${encodeURIComponent(event.detail.id)}`)); }
  catch (error) { handleError(error); }
  finally { setBusy(false); }
});
