/* No fingerprint, cookies, full URLs or user identifiers. No background timer. */
(() => {
  let last = 0;
  const optedOut = () => { try { return localStorage.getItem('headbop_metrics_off') === '1'; } catch (_) { return true; } };
  const choice = document.getElementById('analytics-optout');
  if (choice) {
    const update = () => { choice.textContent = optedOut() ? 'Ativar métricas de visitas neste navegador' : 'Desativar métricas de visitas neste navegador'; };
    update();
    choice.addEventListener('click', () => { try { localStorage.setItem('headbop_metrics_off', optedOut() ? '0' : '1'); update(); document.getElementById('analytics-choice').textContent = 'Preferência salva. DNT e GPC continuam sendo respeitados.'; } catch (_) {} });
  }
  function report(view = false) {
    if (optedOut() || navigator.doNotTrack === '1' || navigator.globalPrivacyControl || document.visibilityState !== 'visible') return;
    const path = location.pathname;
    const page = path === '/' ? (location.hash === '#studio' ? 'studio' : 'home') : path.slice(1);
    if (!['home', 'studio', 'terms', 'privacy', 'support'].includes(page)) return;
    if (!view && Date.now() - last < 60000) return;
    last = Date.now();
    try {
      const today = new Date().toISOString().slice(0,10);
      let entry = JSON.parse(sessionStorage.getItem('headbop_visit') || 'null');
      if (!entry || entry.day !== today) { entry = {day: today, id: crypto.randomUUID()}; sessionStorage.setItem('headbop_visit', JSON.stringify(entry)); }
      let source = 'direct';
      if (document.referrer) {
        const host = new URL(document.referrer).hostname;
        if (host !== location.hostname) {
          source = 'other';
          for (const [name, domains] of Object.entries({google:['google.com','google.com.br'],instagram:['instagram.com'],tiktok:['tiktok.com'],youtube:['youtube.com','youtu.be'],facebook:['facebook.com','fb.com']})) {
            if (domains.some(d => host === d || host.endsWith('.'+d))) source = name;
          }
        }
      }
      fetch('/api/analytics/event', {method:'POST', credentials:'omit', headers:{'Content-Type':'application/json'},
        body:JSON.stringify({visitor:entry.id,page,source,device:innerWidth < 640 ? 'mobile' : innerWidth < 1024 ? 'tablet' : 'desktop',view}), signal:AbortSignal.timeout(5000)}).catch(()=>{});
    } catch (_) { /* Storage or telemetry failures never interrupt the studio. */ }
  }
  report(true);
  addEventListener('hashchange', () => report(true));
  addEventListener('pointerdown', () => report(), {passive:true});
  addEventListener('keydown', () => report(), {passive:true});
})();
