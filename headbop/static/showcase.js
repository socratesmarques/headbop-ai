/* Public examples are explicit-click, lazy media, never a render job. */
(() => {
  "use strict";
  const gallery = document.getElementById("showcase-gallery");
  const cards = [...gallery.querySelectorAll(".showcase-card")];
  const status = document.getElementById("showcase-status");
  const i18n = window.headbopI18n;
  let generation = 0;
  let loading = false;
  let loaded = false;

  function pauseAll(except = null) {
    for (const card of cards) {
      const video = card.querySelector("video");
      if (video !== except) video.pause();
    }
  }

  function stopAndReset(card) {
    const video = card.querySelector("video");
    video.pause();
    video.removeAttribute("src");
    video.removeAttribute("poster");
    video.load();
    video.hidden = true;
    card.querySelector(".showcase-play").hidden = true;
    card.querySelector(".showcase-play").disabled = true;
    const poster = card.querySelector("img");
    poster.hidden = true;
    poster.removeAttribute("src");
    card.querySelector(".showcase-empty").hidden = false;
    card.querySelector(".showcase-duration").hidden = true;
    i18n.bindText(card.querySelector(".showcase-title"), "showcase.empty");
    delete card.dataset.url;
  }

  function render(items) {
    for (const card of cards) {
      const item = items.find(value => value.slot === Number(card.dataset.slot));
      if (item && card.dataset.url === item.video_url) continue;
      stopAndReset(card);
      if (!item || !/^[a-f0-9]{32}$/.test(item.revision)) continue;
      const base = "/showcase/" + item.slot + "/" + item.revision;
      if (item.video_url !== base + "/video.mp4" || item.poster_url !== base + "/poster.jpg") continue;
      card.dataset.url = item.video_url;
      const title = card.querySelector(".showcase-title");
      i18n.unbind(title);
      title.textContent = item.title;
      const poster = card.querySelector("img");
      poster.src = item.poster_url;
      poster.hidden = false;
      card.querySelector(".showcase-empty").hidden = true;
      const duration = card.querySelector(".showcase-duration");
      duration.textContent = Math.ceil(item.duration) + " s";
      duration.hidden = false;
      const play = card.querySelector(".showcase-play");
      play.disabled = false;
      play.hidden = false;
    }
    status.hidden = true;
  }

  async function refresh() {
    if (loading || location.hash === "#studio") return;
    loading = true;
    const current = ++generation;
    try {
      const response = await fetch("/showcase", { signal: AbortSignal.timeout(10000), credentials: "omit" });
      if (!response.ok) throw new Error("showcase unavailable");
      const result = await response.json();
      if (!Array.isArray(result.videos)) throw new Error("invalid showcase");
      if (current === generation) { render(result.videos); loaded = true; }
    } catch (_) {
      if (current === generation && !loaded) {
        status.hidden = false;
        i18n.bindText(status, "showcase.unavailable");
      }
    } finally { loading = false; }
  }

  for (const card of cards) {
    const video = card.querySelector("video");
    const play = card.querySelector(".showcase-play");
    play.addEventListener("click", async () => {
      if (!card.dataset.url) return;
      pauseAll(video);
      video.poster = card.querySelector("img").src;
      video.src = card.dataset.url;
      video.hidden = false;
      play.hidden = true;
      card.querySelector("img").hidden = true;
      try { await video.play(); } catch (_) { /* Native controls remain usable. */ }
    });
    video.addEventListener("play", () => pauseAll(video));
    video.addEventListener("error", () => {
      if (!video.getAttribute("src")) return;
      video.removeAttribute("src");
      video.load();
      video.hidden = true;
      card.querySelector("img").hidden = false;
      play.hidden = false;
      status.hidden = false;
      i18n.bindText(status, "showcase.playError");
    });
  }
  window.addEventListener("hashchange", () => {
    if (location.hash === "#studio") pauseAll();
    else if (!loaded) refresh();
  });
  document.addEventListener("visibilitychange", () => { if (document.hidden) pauseAll(); });
  window.addEventListener("pagehide", () => pauseAll());
  refresh();
})();
