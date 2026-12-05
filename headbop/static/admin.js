(() => {
  const $ = id => document.getElementById(id);
  let csrf = '', challenge = '';
  const labels = {direct:'Direto / origem indisponível',google:'Google',instagram:'Instagram',tiktok:'TikTok',youtube:'YouTube',facebook:'Facebook',other:'Outros sites',mobile:'Celular',tablet:'Tablet',desktop:'Computador',reserved:'Aguardando / processando',succeeded:'Concluídos',failed:'Falhas / cancelamentos',paid:'Pagos',refunded:'Reembolsados',chargeback:'Chargebacks',pending:'Pendentes',refused:'Recusados'};
  async function api(path, body) {
    const response = await fetch(path,{method:body === undefined ? 'GET':'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},body:body === undefined ? undefined:JSON.stringify(body),signal:AbortSignal.timeout(25000)});
    const data = response.status === 204 ? {} : await response.json();
    if (!response.ok) { const error = new Error(response.status === 429 ? 'Limite de tentativas. Aguarde antes de tentar novamente.' : data.code === 'invalid_recovery_code' ? 'Código inválido, expirado ou já utilizado.' : 'Não foi possível concluir. Tente novamente.'); error.status=response.status; throw error; }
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
  async function refresh() { $('refresh').disabled=true;try {const data=await api('/api/admin/metrics?days='+$('period').value);render(data);$('dashboard').hidden=false;$('login').hidden=true;$('message').textContent='';}catch(e){if(e.status===401 || e.status===403){$('dashboard').hidden=true;$('login').hidden=false;$('message').textContent='Confirme seu acesso para ver as métricas.';}else $('message').textContent=e.message;}finally{$('refresh').disabled=false;} }
  $('send').addEventListener('click',async()=>{ $('send').disabled=true;try{ const data=await api('/api/admin/request-code',{});challenge=data.challenge;$('verify').hidden=false;$('message').textContent='Código enviado ao e-mail autorizado. Confira também o spam.';$('code').focus();}catch(e){$('message').textContent=e.message;}finally{setTimeout(()=>{$('send').disabled=false;},60000);} });
  $('verify').addEventListener('submit',async e=>{e.preventDefault();const b=e.submitter;b.disabled=true;try{const data=await api('/api/admin/verify',{challenge,code:$('code').value});csrf=data.csrf;$('code').value='';await refresh();}catch(error){$('message').textContent=error.message;}finally{b.disabled=false;} });
  $('refresh').addEventListener('click',refresh);$('period').addEventListener('change',refresh);
  $('logout').addEventListener('click',async()=>{try{await api('/api/admin/logout',{});$('dashboard').hidden=true;$('login').hidden=false;$('verify').hidden=true;$('message').textContent='Você saiu do painel.';}catch(e){$('message').textContent=e.message;}});
  (async()=>{try{const session=await api('/api/auth/guest',{});csrf=session.csrf;await refresh();}catch(e){$('message').textContent='Não foi possível conectar. Recarregue a página para tentar novamente.';}})();
})();
