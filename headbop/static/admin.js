(() => {
  const $ = id => document.getElementById(id);
  let csrf = '', challenge = '', cooldownTimer;
  function cooldown(seconds) {
    clearTimeout(cooldownTimer);
    const until = Date.now() + Math.min(3600, Math.max(1, seconds)) * 1000;
    const tick = () => {
      const left = Math.max(0, Math.ceil((until - Date.now()) / 1000));
      $('send').disabled = left > 0;
      $('send').textContent = left ? `Reenviar em ${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}` : 'Enviar código por e-mail →';
      if (left) cooldownTimer = setTimeout(tick, 1000);
    };
    tick();
  }
  const labels = {direct:'Direto / origem indisponível',google:'Google',instagram:'Instagram',tiktok:'TikTok',youtube:'YouTube',facebook:'Facebook',other:'Outros sites',mobile:'Celular',tablet:'Tablet',desktop:'Computador',reserved:'Aguardando / processando',succeeded:'Concluídos',failed:'Falhas / cancelamentos',paid:'Pagos',refunded:'Reembolsados',chargeback:'Chargebacks',pending:'Pendentes',refused:'Recusados'};
  async function api(path, body) {
    const response = await fetch(path,{method:body === undefined ? 'GET':'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},body:body === undefined ? undefined:JSON.stringify(body),signal:AbortSignal.timeout(25000)});
    const data = response.status === 204 ? {} : await response.json();
    if (!response.ok) { const error = new Error(response.status === 429 ? 'Limite de tentativas. Aguarde antes de tentar novamente.' : data.code === 'invalid_recovery_code' ? 'Código inválido, expirado ou já utilizado.' : 'Não foi possível concluir. Tente novamente.'); error.status=response.status; error.retryAfter=Number(response.headers.get('Retry-After') || data.params?.seconds || 60); throw error; }
    return data;
  }
  function row(parent, label, value) { const r=document.createElement('div');r.className='row';const name=document.createElement('span'), n=document.createElement('strong');name.textContent=label;n.textContent=value;r.append(name,n);parent.append(r); }
  function render(data) {
    $('cards').replaceChildren();
    for (const [label,value] of [['Visitas (aba/dia)',data.visits],['Páginas vistas',data.views],['Atividade nos últimos 5 min',data.active],['Aberturas do checkout',data.checkout]]) { const c=document.createElement('article');c.className='card';const l=document.createElement('span'),v=document.createElement('strong');l.textContent=label;v.textContent=Number(value).toLocaleString('pt-BR');c.append(l,v);$('cards').append(c); }
    for (const id of ['daily','sources','devices','usage','operations','payments']) $(id).replaceChildren();
    if (!data.daily.length) $('daily').textContent='Ainda não há visitas registradas neste período.';
    const max=Math.max(1,...data.daily.map(d=>d.visits));
    for(const day of data.daily){ const r=document.createElement('div');r.className='row';const l=document.createElement('span'),bar=document.createElement('meter'),n=document.createElement('strong');l.textContent=day.day.slice(5).split('-').reverse().join('/');bar.max=max;bar.value=day.visits;bar.setAttribute('aria-label',day.day+': '+day.visits+' visitas');n.textContent=day.visits;r.append(l,bar,n);$('daily').append(r); }
    for (const [id,key] of [['sources','source'],['devices','device']]) {for(const item of data[id]) row($(id),labels[item[key]] || item[key],item.visits);if(!data[id].length) $(id).textContent='Sem dados no período.';}
    row($('usage'),'Abas/dia que abriram o estúdio',data.studio);
    for(const item of data.renders || []) row($('usage'),(item.free ? 'Preview gratuito · ':'Premium · ')+(labels[item.state] || item.state),item.count);
    row($('operations'),'Renderizações ativas',data.queue.running+' / 1');row($('operations'),'Aguardando na fila',data.queue.waiting+' / 3');row($('operations'),'Webhooks pendentes',data.webhooks_pending ?? '—');row($('operations'),'Webhooks em nova tentativa',data.webhooks_retrying ?? '—');
    row($('payments'),'Licenças ativas',data.paid ?? 0);row($('payments'),'Valor bruto das licenças ativas',((data.gross_cents || 0)/100).toLocaleString('pt-BR',{style:'currency',currency:'BRL'}));
    for(const order of data.orders || []) row($('payments'),labels[order.status] || order.status,order.count);
    $('updated').textContent='Atualizado em '+new Date().toLocaleString('pt-BR',{timeZone:'America/Sao_Paulo'});
  }
  const slots = [...document.querySelectorAll(".showcase-admin-card")];
  let galleryBusy = false;
  let galleryLoaded = false;
  let galleryGeneration = 0;
  function galleryMessage(message, error = false) {
    $("showcase-admin-status").textContent = message;
    $("showcase-admin-status").classList.toggle("error", error);
  }
  function galleryControls() {
    for (const card of slots) {
      for (const node of card.querySelectorAll("input,button")) {
        node.disabled = galleryBusy || !galleryLoaded || (node.classList.contains("slot-delete") && !card.dataset.published);
      }
    }
  }
  function galleryRender(data) {
    for (const card of slots) {
      const item = data.videos.find(video => video.slot === Number(card.dataset.slot));
      const poster = card.querySelector(".slot-poster");
      const link = card.querySelector(".slot-link");
      const title = card.querySelector(".slot-title");
      const published = Boolean(item);
      if (published) card.dataset.published = "1";
      else delete card.dataset.published;
      card.querySelector(".slot-status").textContent = published ? "Publicado" : "Vazio";
      card.querySelector(".slot-placeholder").hidden = published;
      poster.hidden = !published;
      link.hidden = !published;
      if (published) { poster.src = item.poster_url; link.href = item.video_url; }
      else { poster.removeAttribute("src"); link.removeAttribute("href"); }
      title.value = item?.title || "";
      card.querySelector(".slot-file").value = "";
      card.querySelector(".slot-upload").textContent = published ? "Substituir vídeo" : "Publicar vídeo";
    }
    galleryLoaded = true;
    galleryControls();
  }
  async function galleryRefresh() {
    if (galleryBusy) return;
    const generation = ++galleryGeneration;
    try {
      const data = await api("/api/admin/showcase");
      if (generation === galleryGeneration && !galleryBusy) galleryRender(data);
    } catch (_) {
      if (generation !== galleryGeneration) return;
      galleryLoaded = false;
      galleryControls();
      galleryMessage("Galeria indisponível. Confira a migração do banco e atualize o painel.", true);
    }
  }
  async function galleryMutation(card, file = null) {
    if (galleryBusy || !galleryLoaded) return;
    const slot = Number(card.dataset.slot);
    const title = card.querySelector(".slot-title").value.trim();
    if (file && (!title || !file.size || file.size > 6 * 1024 * 1024)) {
      galleryMessage("Informe o título e selecione um MP4 de até 6 MiB.", true); return;
    }
    galleryBusy = true;
    ++galleryGeneration;
    galleryControls();
    galleryMessage(file ? "Enviando e validando o vídeo. A capa será criada automaticamente." : "Removendo vídeo…");
    try {
      const path = "/api/admin/showcase/" + slot + (file ? "?title=" + encodeURIComponent(title) : "");
      const response = await fetch(path, {
        method: file ? "POST" : "DELETE",
        headers: { "X-CSRF-Token": csrf, ...(file ? {"Content-Type":"video/mp4"} : {}) },
        body: file || undefined,
        signal: AbortSignal.timeout(120000),
      });
      if (!response.ok) {
        const msg = response.status === 422 ? "Vídeo inválido. Use MP4 H.264, até 30 s, com áudio AAC opcional." :
          response.status === 413 ? "Arquivo maior que 6 MiB." :
          response.status === 401 || response.status === 403 ? "Sua sessão administrativa expirou. Entre novamente." :
          response.status === 429 ? "Outra operação está em andamento. Tente novamente." : "Não foi possível publicar. Confira o painel.";
        throw new Error(msg);
      }
      galleryRender(await response.json());
      galleryMessage(file ? "Vídeo publicado na página inicial." : "Vídeo removido da página inicial.");
    } catch (error) { galleryMessage(error.message || "Falha na operação.", true); }
    finally { galleryBusy = false; galleryControls(); }
  }
  for (const card of slots) {
    card.querySelector("form").addEventListener("submit", event => {
      event.preventDefault();
      const file = card.querySelector(".slot-file").files[0];
      if (file) galleryMutation(card, file);
    });
    card.querySelector(".slot-delete").addEventListener("click", () => {
      if (window.confirm("Remover este vídeo da página inicial?")) galleryMutation(card);
    });
  }
  galleryControls();
  async function refresh() { $('refresh').disabled=true;try {const data=await api('/api/admin/metrics?days='+$('period').value);render(data);$('dashboard').hidden=false;galleryRefresh();$('login').hidden=true;$('message').textContent='';}catch(e){if(e.status===401 || e.status===403){++galleryGeneration;galleryLoaded=false;galleryControls();$('dashboard').hidden=true;$('login').hidden=false;$('message').textContent='Confirme seu acesso para ver as métricas.';}else $('message').textContent=e.message;}finally{$('refresh').disabled=false;} }
  $('send').addEventListener('click',async()=>{
    $('send').disabled=true;
    try {
      const data=await api('/api/admin/request-code',{});
      challenge=data.challenge;
      try { sessionStorage.setItem('headbop_admin_challenge', JSON.stringify({id:challenge,expires:Date.now()+600000})); } catch (_) {}
      $('verify').hidden=false;
      $('message').textContent='Código enviado ao e-mail autorizado. Confira também o spam.';
      $('code').focus();
      cooldown(60);
    } catch(e) {
      if(e.status===429){
        const seconds=Number.isFinite(e.retryAfter) ? e.retryAfter : 60;
        $('message').textContent=`Aguarde ${Math.ceil(seconds/60)} minuto(s) para solicitar outro código.` + (challenge ? ' Se já recebeu o código desta sessão, use o campo abaixo.' : '');
        cooldown(seconds);
      } else { $('message').textContent=e.message; $('send').disabled=false; }
    }
  });
  $('verify').addEventListener('submit',async e=>{e.preventDefault();const b=e.submitter;b.disabled=true;try{const data=await api('/api/admin/verify',{challenge,code:$('code').value});csrf=data.csrf;$('code').value='';try{sessionStorage.removeItem('headbop_admin_challenge');}catch(_){}await refresh();}catch(error){$('message').textContent=error.message;}finally{b.disabled=false;} });
  $('refresh').addEventListener('click',refresh);$('period').addEventListener('change',refresh);
  $('logout').addEventListener('click',async()=>{try{await api('/api/admin/logout',{});$('dashboard').hidden=true;$('login').hidden=false;$('verify').hidden=true;$('message').textContent='Você saiu do painel.';}catch(e){$('message').textContent=e.message;}});
  try { const saved=JSON.parse(sessionStorage.getItem('headbop_admin_challenge') || 'null'); if(saved?.expires>Date.now() && /^[a-f0-9]{32}$/.test(saved.id)){challenge=saved.id;$('verify').hidden=false;} } catch (_) {}
  (async()=>{try{const session=await api('/api/auth/guest',{});csrf=session.csrf;await refresh();}catch(e){$('message').textContent='Não foi possível conectar. Recarregue a página para tentar novamente.';}})();
})();
