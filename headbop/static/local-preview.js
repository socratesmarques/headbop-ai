/* A local editing draft, never an official render or an entitlement. */
(() => {
  "use strict";
  const RATE = 22050;
  const MAX_SECONDS = 120;
  const DRAFT_SECONDS = 6;
  const clamp = (value, min, max) => Math.max(min, Math.min(max, value));

  function encodeWav(samples) {
    const buffer = new ArrayBuffer(44 + samples.length * 2);
    const view = new DataView(buffer);
    const tag = (offset, value) => {
      for (let i = 0; i < value.length; i++) view.setUint8(offset + i, value.charCodeAt(i));
    };
    tag(0, "RIFF"); view.setUint32(4, buffer.byteLength - 8, true);
    tag(8, "WAVE"); tag(12, "fmt "); view.setUint32(16, 16, true);
    view.setUint16(20, 1, true); view.setUint16(22, 1, true);
    view.setUint32(24, RATE, true); view.setUint32(28, RATE * 2, true);
    view.setUint16(32, 2, true); view.setUint16(34, 16, true);
    tag(36, "data"); view.setUint32(40, samples.length * 2, true);
    for (let i = 0; i < samples.length; i++) {
      const sample = clamp(samples[i], -1, 1);
      view.setInt16(44 + i * 2, Math.round(sample * (sample < 0 ? 32768 : 32767)), true);
    }
    return buffer;
  }

  // Conservative onsets from energy flux. This is intentionally not the
  // canonical server beat tracker and must never be sent as trusted metadata.
  function rhythm(samples, rate = RATE) {
    const hop = Math.round(rate * 0.02);
    const energy = [];
    for (let i = 0; i < samples.length; i += hop) {
      let total = 0;
      const end = Math.min(samples.length, i + hop);
      for (let j = i; j < end; j++) total += samples[j] * samples[j];
      energy.push(Math.sqrt(total / (end - i)));
    }
    const peak = energy.reduce((max, value) => Math.max(max, value), 0);
    const flux = energy.map((value, i) => Math.max(0, value - (energy[i - 1] || 0)));
    const attacks = [];
    for (let i = 1; i < flux.length - 1; i++) {
      const recent = flux.slice(Math.max(0, i - 12), i);
      const baseline = recent.reduce((sum, value) => sum + value, 0) / recent.length;
      if (peak > 0.0001 && flux[i] > Math.max(peak * 0.08, baseline * 2.5)
          && flux[i] >= flux[i - 1] && flux[i] >= flux[i + 1]
          && (!attacks.length || i * hop / rate - attacks.at(-1) >= 0.23)) {
        attacks.push(i * hop / rate);
      }
    }
    const intervals = attacks.slice(1).map((time, i) => time - attacks[i])
      .filter(value => value >= 0.25 && value <= 1.5).sort((a, b) => a - b);
    const middle = intervals[Math.floor(intervals.length / 2)];
    return {
      step: hop / rate, energy: energy.map(value => peak ? value / peak : 0), attacks,
      bpm: intervals.length >= 3 ? Math.round(60 / middle) : null,
    };
  }

  class LocalPreview {
    constructor({ canvas, status, button, stopButton }) {
      Object.assign(this, { canvas, status, button, stopButton });
      this.version = 0;
      this.cache = null;
      this.running = false;
      this.i18n = window.headbopI18n;
      stopButton.addEventListener("click", () => this.stop());
      document.addEventListener("visibilitychange", () => { if (document.hidden) this.stop(); });
      window.addEventListener("pagehide", () => this.stop());
      document.addEventListener("headbop:studio-hidden", () => this.reset());
      window.addEventListener("hashchange", () => { if (location.hash !== "#studio") this.stop(); });
    }

    message(key, params = {}) {
      this.i18n.bindText(this.status, key, params);
    }

    stop(hide = false) {
      this.version++;
      cancelAnimationFrame(this.frame);
      clearTimeout(this.timer);
      if (this.source) { try { this.source.stop(); } catch (_) { /* Already ended. */ } }
      this.source = null;
      this.bitmap?.close();
      this.bitmap = null;
      if (this.context) this.context.close().catch(() => {});
      this.context = null;
      this.running = false;
      this.stopButton.hidden = true;
      if (hide) {
        this.canvas.hidden = true;
        this.message("local.hint");
      } else if (!this.canvas.hidden) this.message("local.stopped");
      this.button.dispatchEvent(new Event("headbop:local-change"));
    }

    reset() {
      this.stop(true);
      this.cache = null;
    }

    async decode(file, total, start, duration) {
      if (!Number.isFinite(total) || total < 0.5 || total > MAX_SECONDS
          || file.size > 20 * 1024 * 1024 || !Number.isFinite(start)
          || start < 0 || !Number.isFinite(duration) || duration < 0.5 || duration > 30.001) {
        throw new Error("unsupported local audio");
      }
      const cached = this.cache;
      if (cached && cached.file === file && cached.start === start && cached.duration === duration) {
        return cached.promise;
      }
      if (this.decoding) throw new Error("local decoder busy");
      const Offline = window.OfflineAudioContext || window.webkitOfflineAudioContext;
      if (!Offline) throw new Error("no offline audio");
      this.decoding = true;
      const promise = (async () => {
        const decoder = new Offline(1, 1, RATE);
        const decoded = await decoder.decodeAudioData(await file.arrayBuffer());
        if (decoded.duration > MAX_SECONDS + 0.1 || decoded.numberOfChannels > 8) {
          throw new Error("unsupported decoded audio");
        }
        const offset = Math.round(start * RATE);
        const count = Math.min(Math.floor(Math.min(duration, 30) * RATE), decoded.length - offset);
        if (count < RATE / 2 || Math.abs(count / RATE - Math.min(duration, 30)) > 0.1) {
          throw new Error("invalid clip");
        }
        const mono = new Float32Array(count);
        for (let channel = 0; channel < decoded.numberOfChannels; channel++) {
          const data = decoded.getChannelData(channel);
          for (let i = 0; i < count; i++) mono[i] += data[offset + i] / decoded.numberOfChannels;
        }
        return mono;
      })().finally(() => { this.decoding = false; });
      const entry = { file, start, duration, promise };
      this.cache = entry;
      promise.catch(() => { if (this.cache === entry) this.cache = null; });
      return promise;
    }

    async uploadClip(file, trim) {
      if (!trim.enabled || !Number.isFinite(trim.total) || trim.total > MAX_SECONDS
          || file.size <= 44 + Math.ceil(trim.length * RATE) * 2) return null;
      let timer;
      try {
        const samples = await Promise.race([
          this.decode(file, trim.total, trim.start, trim.length),
          new Promise((_, reject) => { timer = setTimeout(() => reject(new Error("decode timeout")), 5000); }),
        ]);
        const wav = encodeWav(samples);
        return new File([wav], "headbop-clip.wav", { type: "audio/wav" });
      } catch (_) {
        return null; // Original file + bounded server trim is always available.
      } finally { clearTimeout(timer); }
    }

    async play(imageFile, audioFile, trim) {
      this.stop(true);
      const version = this.version;
      this.running = true;
      this.stopButton.hidden = false;
      this.message("local.loading");
      this.button.dispatchEvent(new Event("headbop:local-change"));
      const Context = window.AudioContext || window.webkitAudioContext;
      let bitmap;
      let timeout;
      try {
        if (!Context || !window.createImageBitmap) throw new Error("unsupported browser");
        const context = new Context();
        this.context = context;
        // Resume from the user's click, before awaiting decoding (mobile autoplay).
        const resumed = context.resume();
        resumed.catch(() => {});
        const decoded = this.decode(audioFile, trim.total, trim.enabled ? trim.start : 0,
          Math.min(30, trim.length));
        const loadedImage = createImageBitmap(imageFile);
        loadedImage.then(value => {
          if (version !== this.version) value.close();
          else this.bitmap = value;
        }, () => {});
        const limit = new Promise((_, reject) => {
          timeout = setTimeout(() => reject(new Error("draft timeout")), 10000);
        });
        const result = await Promise.race([Promise.all([decoded, loadedImage, resumed]), limit]);
        bitmap = result[1];
        if (version !== this.version) { bitmap.close(); return; }
        const samples = result[0].subarray(0, RATE * DRAFT_SECONDS);
        const analysis = rhythm(samples);
        const buffer = context.createBuffer(1, samples.length, RATE);
        buffer.copyToChannel(samples, 0);
        const source = context.createBufferSource();
        source.buffer = buffer;
        source.connect(context.destination);
        this.source = source;
        this.canvas.hidden = false;
        const ctx = this.canvas.getContext("2d");
        const { width, height } = this.canvas;
        const fit = Math.min(width / bitmap.width, height / bitmap.height) * 0.88;
        const w = bitmap.width * fit, h = bitmap.height * fit;
        const origin = context.currentTime;
        const release = () => { bitmap?.close(); bitmap = null; };
        // A hard wall-clock timeout complements the audio-clock duration.
        this.timer = setTimeout(() => { release(); this.stop(); }, (samples.length / RATE + 1) * 1000);
        source.onended = () => {
          release();
          if (version === this.version) this.stop();
        };
        this.message(analysis.bpm ? "local.bpm" : "local.playing", { bpm: analysis.bpm });
        source.start();
        const draw = () => {
          if (version !== this.version || !bitmap) { release(); return; }
          const elapsed = context.currentTime - origin;
          const value = analysis.energy[Math.min(analysis.energy.length - 1,
            Math.floor(elapsed / analysis.step))] || 0;
          let attack;
          for (const time of analysis.attacks) {
            if (time > elapsed) break;
            attack = time;
          }
          const pulse = attack === undefined ? 0 : Math.exp(-(elapsed - attack) * 11);
          ctx.fillStyle = "#10110e"; ctx.fillRect(0, 0, width, height);
          ctx.save();
          ctx.translate(width / 2, height / 2 + pulse * 5);
          ctx.rotate(Math.sin(elapsed * 9) * pulse * 0.05);
          ctx.scale(1 + pulse * 0.08 + value * 0.035, 1 - pulse * 0.035);
          ctx.drawImage(bitmap, -w / 2, -h / 2, w, h);
          ctx.restore();
          ctx.fillStyle = "rgba(0,0,0,0.75)"; ctx.fillRect(0, height - 28, width, 28);
          ctx.fillStyle = "#fff"; ctx.font = "bold 13px sans-serif";
          ctx.textAlign = "center"; ctx.fillText("HEADBOP • " + this.i18n.t("local.watermark"), width / 2, height - 10);
          this.frame = requestAnimationFrame(draw);
        };
        draw();
      } catch (_) {
        if (bitmap) bitmap.close();
        if (version === this.version) {
          this.stop(true);
          this.message("local.fallback");
        }
      } finally { clearTimeout(timeout); }
    }
  }

  if (typeof module !== "undefined" && module.exports) module.exports = { encodeWav, rhythm };
  else window.HeadbopLocalPreview = LocalPreview;
})();
