/* Plays the canonical project timeline without encoding a video. */
(() => {
  "use strict";
  const IDENTITY = { x: 0, y: 0, rotation: 0, scale: 1, scale_x: 1, scale_y: 1 };
  const fields = Object.keys(IDENTITY);

  async function within(promise, deadline) {
    let timer;
    try {
      return await Promise.race([promise, new Promise((_, reject) => {
        timer = setTimeout(() => reject(new Error("draft timeout")), Math.max(0, deadline - Date.now()));
      })]);
    } finally { clearTimeout(timer); }
  }

  function mix(a, b, fraction) {
    return Object.fromEntries(fields.map(key => {
      const first = a?.[key] ?? IDENTITY[key];
      const last = b?.[key] ?? IDENTITY[key];
      return [key, first + (last - first) * fraction];
    }));
  }

  function interpolate(frames, time) {
    if (time <= frames[0].time) return frames[0];
    if (time >= frames.at(-1).time) return frames.at(-1);
    let lo = 0, hi = frames.length - 1;
    while (hi - lo > 1) {
      const mid = (lo + hi) >> 1;
      if (frames[mid].time <= time) lo = mid;
      else hi = mid;
    }
    const a = frames[lo], b = frames[hi];
    const fraction = (time - a.time) / (b.time - a.time);
    const result = mix(a, b, fraction);
    if (a.layers || b.layers) {
      result.layers = {
        body: mix(a.layers?.body || a, b.layers?.body || b, fraction),
        head: mix(a.layers?.head, b.layers?.head, fraction),
      };
    }
    return result;
  }

  function dimensions(width, height, aspect) {
    const ratio = aspect === "square" ? 1 : aspect === "vertical" ? 9 / 16 : width / height;
    const w = Math.max(2, Math.round(480 * Math.min(1, ratio)));
    const h = Math.max(2, Math.round(480 * Math.min(1, 1 / ratio)));
    const factor = Math.min(w / width, h / height);
    const cw = width * factor, ch = height * factor;
    return { w, h, cw, ch, x: (w - cw) / 2, y: (h - ch) / 2 };
  }

  function transform(ctx, pose, pivot, w, h, legacy = false) {
    const p = { ...IDENTITY, ...pose };
    const x = pivot[0] * w, y = pivot[1] * h;
    ctx.translate(x + p.x * w, y + p.y * h);
    // OpenCV's positive angle rotates counterclockwise in image coordinates.
    ctx.rotate(-p.rotation * Math.PI / 180);
    ctx.scale(p.scale * (legacy ? 1 : p.scale_x), p.scale * (legacy ? 1 : p.scale_y));
    ctx.translate(-x, -y);
  }

  function drawFrame(ctx, scene, pose, watermark) {
    const { size, image, layers, rig, legacy } = scene;
    const { w, h, cw, ch, x, y } = size;
    ctx.fillStyle = "#12141b";
    ctx.fillRect(0, 0, w, h);
    ctx.save();
    ctx.translate(x, y);
    if (layers) ctx.drawImage(layers.background, 0, 0, cw, ch);
    const articulated = Boolean(layers?.head);
    transform(ctx, articulated ? pose.layers?.body || pose : pose,
      layers ? rig.pivots.body : [0.5, 0.5], cw, ch, legacy);
    ctx.drawImage(layers?.body || image, 0, 0, cw, ch);
    if (articulated) {
      transform(ctx, pose.layers?.head || IDENTITY, rig.pivots.head, cw, ch);
      ctx.drawImage(layers.head, 0, 0, cw, ch);
    }
    ctx.restore();
    ctx.fillStyle = "rgba(0,0,0,.75)";
    ctx.fillRect(0, Math.max(0, h - 23), w, 23);
    ctx.font = "bold 11px sans-serif";
    ctx.fillStyle = "#fff";
    ctx.textAlign = "center";
    ctx.fillText(watermark, w / 2, h - 7, Math.max(1, w - 4));
  }

  class EditorDraft {
    constructor(canvas, status, onChange) {
      this.canvas = canvas;
      this.status = status;
      this.onChange = onChange;
      this.version = 0;
      this.cache = null;
      this.running = false;
      document.addEventListener("visibilitychange", () => { if (document.hidden) this.stop(); });
      document.addEventListener("headbop:studio-hidden", () => this.reset());
      window.addEventListener("pagehide", () => this.reset());
    }

    message(key) {
      window.headbopI18n.bindText(this.status, key);
    }

    stop() {
      const wasRunning = this.running;
      this.version++;
      cancelAnimationFrame(this.frame);
      clearTimeout(this.timer);
      if (this.source) {
        this.source.onended = null;
        try { this.source.stop(); } catch (_) { /* Already ended. */ }
      }
      this.source = null;
      if (this.context) this.context.close().catch(() => {});
      this.context = null;
      this.running = false;
      this.canvas.hidden = true;
      if (wasRunning) this.message("editorDraft.done");
      this.onChange();
    }

    reset() {
      this.stop();
      this.cache = null;
    }

    async assetImage(url, request, deadline) {
      const blob = await request(url, { responseType: "blob", deadline });
      const objectURL = URL.createObjectURL(blob);
      try {
        const img = new Image();
        img.src = objectURL;
        await within(img.decode(), deadline);
        return img;
      } finally {
        URL.revokeObjectURL(objectURL);
      }
    }

    async play(prepare, request, image) {
      this.stop();
      const version = this.version;
      this.running = true;
      this.message("editorDraft.loading");
      this.onChange();
      const Audio = window.AudioContext || window.webkitAudioContext;
      try {
        if (!Audio) throw new Error("unsupported browser");
        const context = new Audio();
        this.context = context;
        const resumed = context.resume();
        resumed.catch(() => {});
        const deadline = Date.now() + 20000;
        const project = await within(prepare(deadline), deadline);
        if (version !== this.version) return;
        if (!project) { this.stop(); this.message("editorDraft.denied"); return; }
        const settings = project.settings;
        const subject = settings.mode === "subject";
        const rig = project.rig;
        if (subject && (settings.engine === "legacy" || !rig?.available)) {
          this.stop();
          this.message("editorDraft.unsupported");
          return;
        }
        const base = "/api/projects/" + encodeURIComponent(project.id);
        const cached = this.cache?.id === project.id ? this.cache : { id: project.id };
        const audio = cached.audio || await request(base + "/draft-audio", { responseType: "blob", deadline });
        if (version !== this.version) return;
        let layers = null;
        if (subject) {
          layers = cached.layers;
          if (!layers) {
            layers = {};
            for (const name of rig.kind === "head-body" ? ["background", "body", "head"] : ["background", "body"]) {
              layers[name] = await this.assetImage(base + "/draft-layer/" + name, request, deadline);
              if (version !== this.version) return;
            }
          }
        }
        const buffer = await within(context.decodeAudioData(await audio.arrayBuffer()), deadline);
        await within(resumed, deadline);
        if (version !== this.version) return;
        this.cache = { ...cached, audio, ...(layers ? { layers } : {}) };
        const size = dimensions(project.width, project.height, settings.aspect);
        this.canvas.width = size.w;
        this.canvas.height = size.h;
        const ctx = this.canvas.getContext("2d");
        const scene = { size, image, layers, rig, legacy: settings.engine === "legacy" };
        const source = context.createBufferSource();
        source.buffer = buffer;
        source.connect(context.destination);
        this.source = source;
        const duration = Math.min(6, project.duration, buffer.duration);
        const origin = context.currentTime;
        this.canvas.hidden = false;
        this.message("editorDraft.playing");
        this.onChange();
        source.onended = () => {
          if (version === this.version) { this.stop(); this.message("editorDraft.done"); }
        };
        this.timer = setTimeout(() => {
          if (version === this.version) { this.stop(); this.message("editorDraft.done"); }
        }, (duration + 1) * 1000);
        source.start(0, 0, duration);
        const draw = () => {
          if (version !== this.version) return;
          const elapsed = Math.min(duration, Math.max(0, context.currentTime - origin));
          drawFrame(ctx, scene, interpolate(project.keyframes, elapsed),
            "HEADBOP • " + window.headbopI18n.t("local.watermark"));
          this.frame = requestAnimationFrame(draw);
        };
        draw();
      } catch (error) {
        if (version === this.version) {
          this.stop();
          this.message("editorDraft.failed");
          throw error;
        }
      }
    }
  }

  if (typeof module !== "undefined" && module.exports) module.exports = { interpolate, dimensions, transform, drawFrame };
  else window.HeadbopEditorDraft = EditorDraft;
})();
