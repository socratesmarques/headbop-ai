# Analytics próprios e monitoramento

## Acesso

Abra `/admin`. O botão Enviar código envia apenas ao `HEADBOP_ADMIN_EMAIL`
configurado no servidor, nunca a um destinatário informado pelo navegador.
O código tem oito dígitos, vale dez minutos, admite cinco tentativas e está
vinculado à sessão que o solicitou. O e-mail só deve ser solicitado ao entrar.
Após verificação há rotação de bearer/CSRF e privilégio administrativo por uma
hora. A permissão premium não concede administração. Sair do painel revoga só
o privilégio administrativo e preserva o estúdio. Alterar o e-mail configurado
invalida códigos e permissões anteriores. Cookies continuam HttpOnly/Secure em
produção, SameSite=Strict, com proteção de origem e CSRF.

Limites: um envio por minuto, cinco por hora, globais. As duas janelas são
verificadas atomicamente antes da reserva: recusas por intervalo não consomem
a franquia horária. O botão mostra o tempo recebido em Retry-After; o desafio
(nunca o código) é preservado no sessionStorage até expirar para permitir reload. A falha de SMTP invalida
o código, sem repetição automática. O painel não expõe e-mails, pedidos
individuais, nomes, tokens, códigos ou mídias. Não há endpoint de diagnóstico
que devolva código nem um administrador definido pelo frontend.

## O que os números significam

- Visitas: identificadores aleatórios por aba/dia. SessionStorage e HMAC diário;
  não são pessoas únicas nem usuários cadastrados. Nova aba, dados apagados e
  mudança de dia podem contar novamente. Não há fingerprinting.
- Páginas vistas: carregamentos e navegação home/estúdio; atividade recente é
  interação em aba visível nos últimos cinco minutos, não uma conexão ao vivo.
- Origem: primeira categoria de origem observada por aba/dia, sem guardar
  hostname, URL, caminho, parâmetros ou IDs de campanha. Sem referrer = direto
  ou indisponível. Dispositivo é uma faixa de largura da tela, não UA/device ID.
- Estúdio: abas/dia que visitaram o estúdio. Checkout: solicitações aceitas pelo
  backend para abrir checkout, não compras nem visitantes únicos.
- Renderizações: estado real das reservas criadas no período. Falhas incluem
  cancelamentos e reservas expiradas. Estatísticas antigas de falhas podem ser
  removidas pela retenção comercial.
- Pagamentos: estado atual de todos os pedidos e licenças; não são faturamento
  do período escolhido. Valor bruto das licenças ativas inclui taxa do comprador,
  não é saldo líquido. Reembolsos/chargebacks revogam licenças. Não há atribuição
  de compras individuais a visitas, nem taxa de conversão de coorte inventada.
- Operação: fila em memória e inbox persistente dos webhooks. Recarregue manualmente.

## Privacidade, capacidade e persistência

Coleta própria, sem dependência paga ou domínio adicional. `HEADBOP_ANALYTICS_ENABLED`
é opt-in no servidor. O cliente não cria sessão de autenticação ao medir visita.
DNT/GPC e a escolha na política de privacidade desativam a coleta de visitas.
Contagens comerciais/operacionais não são afetadas por essa escolha. Nenhum
conteúdo de projeto, IP cru ou identificador de usuário vai às tabelas de visitas.
Identificadores são pseudônimos, não dados garantidamente anônimos.

Retenção: 90 dias, limpeza na inicialização e a cada cinco minutos enquanto o
processo funciona. Sem histórico retroativo. Fonte/tela são enums fixos; rejeitamos
campos extras e corpos acima de 1 KiB. Limites de ingestão: 600/min global,
120/min por origem de rede confiável e 5.000 eventos/dia global. Eventos excedentes
são recusados sem bloquear o estúdio. Bots, testes, bloqueadores e esses limites
podem afetar a precisão. Telemetria do navegador não autoriza compras nem acesso.

Supabase: tabelas privadas analytics_visits, analytics_counts, admin_challenges
e admin_sessions; RLS forçado, papel headbop_server, sem grants anon/authenticated.
Métricas e sessões sobrevivem a restart; mídia continua local. A versão local usa
SQLite somente no desenvolvimento. Aplique todas as migrations antes de habilitar.

Não há heartbeat periódico, ping artificial, uptime externo ou alerta por e-mail
implementado. Um painel hospedado no próprio serviço não mede sua indisponibilidade
quando ele está suspenso. CPU/memória/logs continuam no Render; mantenha a supervisão
dos webhooks Cakto. Esta implementação não elimina as limitações do Render Free.

## Validação

`pytest -q tests/test_analytics.py` verifica coleta sem identidade, origem, schema,
DNT/GPC, recusa de métricas sem privilégio, isolamento do código, replay, expiração,
tentativas, saída, retenção e persistência Postgres descartável.
`python scripts/analytics_browser_test.py` verifica navegação real, login por código
capturado somente no processo de teste, painel responsivo e opt-out. Nunca rode
limpeza de testes com o banco de produção.
