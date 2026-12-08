# Produção comercial — Render + Docker + Supabase

Esta versão implementa o produto, mas **não certifica a implantação real**. Não
publique com vendas habilitadas antes de validar os serviços externos abaixo.
O plano gratuito do Render suspende o serviço e usa disco efêmero; não é uma base
adequada para promessa de disponibilidade comercial. Não há keep-alive artificial.

## Infraestrutura

- Uma instância Linux, um worker Uvicorn, uma renderização ativa e até três aguardando na fila.
- Ponto de partida recomendado: **2 vCPU, 4 GiB RAM e pelo menos 4 GiB de disco útil**
  para os limites padrão (2 GiB de mídia mais reservas/sistema). Não é um benchmark
  de capacidade: faça teste de carga com seus áudios, recortes e resoluções.
- Render pago sem suspensão para vendas, HTTPS, domínio canônico e alertas.
- Supabase Postgres persistente, backup e restore testados, TLS validado e papel
  restrito. Não mover mídia/processamento para o Supabase.
- SMTP com STARTTLS, remetente autenticado e entrega testada. Produto/checkout Cakto
  configurados conforme [COMMERCE.md](COMMERCE.md).

## Preparação

1. Faça backup do volume e identifique a revisão implantada. O código anterior à
   monetização permite exportação gratuita: rollback público para ele reabre acesso.
2. Aplique a migration do diretório `supabase/migrations` como administrador.
3. Defina senha de `headbop_server` fora do repositório. Copie o certificado raiz do
   Supabase para um Secret File do Render, por exemplo `/etc/secrets/supabase-ca.crt`.
4. Configure as variáveis de `.env.example` no Render; não copie `.env` para a imagem.
   `HEADBOP_ENV=production`, `SUPABASE_DB_URL` com `sslmode=verify-full`, chave privada
   estável e `HEADBOP_PUBLIC_ORIGIN` (ou `RENDER_EXTERNAL_URL`) são obrigatórios.
5. Comece com `CAKTO_ENABLED=0`. O estúdio funciona com dois previews; o checkout
   fica indisponível até todas as credenciais estarem configuradas.
6. Configure Cakto/SMTP, verifique pagamentos e recuperação reais em ambiente
   controlado e habilite vendas após revisão dos dados comerciais e políticas.

A imagem usa `PORT` fornecida pelo Render (8000 se ausente), usuário sem root,
FFmpeg/libsndfile e somente dependências de runtime. OpenCV, BLAS, OMP e Numba têm
threads limitadas. FFmpeg usa duas threads, frames são enviados por pipe, sem
armazenar a sequência inteira. O preview gratuito codifica somente até seis
segundos. O motor reutiliza os tempos de keyframes durante a renderização.

`GET /api/health` permanece público e compatível. Ele confirma o processo e FFmpeg,
**não** a entrega SMTP, a Cakto ou o estado do Supabase. Monitore também requisições
funcionais autenticadas, idade da fila de pagamentos, disco, memória, 429 e erros.

## Proxy e identificação de clientes

O Docker executa Uvicorn com `--no-proxy-headers`. O próprio backend consulta
`HEADBOP_TRUSTED_PROXIES`: IPs/CIDRs de ingressos confirmados, separados por vírgula.
Sem configuração, ignora os headers e limita pelo peer TCP — seguro contra spoofing,
mas todos os visitantes atrás de um mesmo proxy podem compartilhar cotas.

Não use `*`, `0.0.0.0/0` ou `::/0`. Confirme os ingressos efetivos do Render; não
confunda IPs de saída com endereços de entrada. A cadeia `X-Forwarded-For` é percorrida
da direita para a esquerda até o primeiro salto não confiável. Headers arbitrários
enviados diretamente por clientes não participam da identidade. Teste com duas redes
e headers forjados antes de vendas. Não publique a porta direta do backend.

O Compose é uma alternativa de servidor próprio, requer `.env` e certificado local
mapeado. Caddy sobrescreve `X-Forwarded-For`. Configure só o endereço/rede privada
exclusiva desse Caddy como confiável; não presuma que todas as redes privadas sejam
seguras. Consulte [orientação oficial Render](https://render.com/articles/how-to-proxy-analytics-through-your-own-domain).

## Sessões antigas e migração

Se houver SQLite/volume persistente existente, pare os escritores e faça backup.
A migration SQL cria estrutura vazia; **não importa contas automaticamente**.
Use `python scripts/migrate_sqlite_auth.py /caminho/security.sqlite3` com
`SUPABASE_DB_URL` no ambiente e destino sem identidades. O script preserva IDs,
hashes e sessões, sem mover os arquivos `.owner`. Recusa bancos já comerciais
para não zerar franquias por uma migração incompleta. Os hashes antigos de rede
não se tornam HMAC retroativamente; novas identidades usam a chave configurada.

Se o Render atual usa `/tmp`, o deploy pode perder mídia e o SQLite anterior.
Planeje a transição e peça que projetos sejam exportados antes da manutenção.
Projetos sem dono continuam exigindo adoção offline via CLI; XML importado sempre
pertence à sessão atual. Nunca atribua automaticamente todos os projetos a um dono.

## Reinício, falhas e retenção

Licenças, pedidos, eventos, sessões e franquias persistem no Supabase. Mídias continuam
locais: no disco efêmero podem sumir em restart/deploy; no disco persistente expiram
pelo TTL configurado (24h sem atualização, limpeza a cada cinco minutos). O histórico
de compra não representa backup de projetos. Arquivos e processos em andamento têm
limites; erros e cancelamento removem saída incompleta e liberam fila/reservas.

Após interrupção, jobs locais ficam em erro e podem ser reenviados. Reservas comerciais
órfãs expiram sem consumo; a franquia pode ficar temporariamente reservada até o prazo
máximo da fila. Eventos Cakto já aceitos são retomados automaticamente. Eventos que
não chegaram enquanto o Render estava suspenso dependem do reenvio/histórico Cakto.

Não aumente workers nem réplicas: arquivos, filas e reservas técnicas são locais.
Escalar requer fila/worker compartilhado e armazenamento de mídia planejado, sem
remover os limites atuais. Premium continua sujeito à capacidade.

## Validação antes da abertura

- Aplicar migration, testar papel restrito/RLS, backup/restore e reconexão.
- Dois previews reais, terceiro bloqueado, falha/cancelamento sem consumo.
- MP4 completo/XML bloqueados por HTTP direto sem licença, inclusive Range/inline.
- Compra legítima, webhook repetido, pendência, recusa, reembolso e chargeback.
- E-mail/pedido/código, expiração, tentativas e recuperação em novo navegador.
- Reinício sem reset de licença/franquia; ausência de mídia tratada corretamente.
- Browser mobile/desktop, teclado e testes reais Safari/iOS/Firefox adicionais.
- Spoofing de proxy, carga, memória/disco, alertas, disponibilidade e políticas.

Comandos reproduzíveis e evidências ficam em [PRODUCTION_REPORT.md](PRODUCTION_REPORT.md).
A interface comercial nova tem português e inglês; outros idiomas mantêm o editor
existente e usam inglês nas mensagens comerciais novas. Revise traduções antes de
campanhas internacionais. Páginas comerciais/jurídicas são em português.

## Diagnóstico das credenciais sem abrir vendas

Defina `HEADBOP_COMMERCE_PREFLIGHT=1` e mantenha `CAKTO_ENABLED=0` para um deploy
controlado. Na inicialização, o servidor verifica OAuth e permissão de leitura de
pedidos na Cakto, sem baixar a lista de clientes, e STARTTLS/autenticação SMTP.
O log `Commerce preflight` contém apenas estados fixos, nunca respostas, segredos,
e-mails ou pedidos. Não existe endpoint público de diagnóstico. O subprocesso tem
prazo total de 40 segundos e não impede a inicialização se o provedor falhar.
`/api/health` e a autorização comercial mantêm seus contratos existentes.

Para **um único e-mail real autorizado**, configure também
`HEADBOP_PREFLIGHT_EMAIL_TO` e um UUID novo em `HEADBOP_PREFLIGHT_EMAIL_RUN_ID`.
A tentativa é reservada atomicamente no Supabase antes da conexão externa, em um
bucket operacional de `rate_limits` com janela de dez anos e chave HMAC, sem guardar
o destinatário. Restart, concorrência e resultado SMTP ambíguo não repetem o envio
com esse UUID. Preserve a chave privada, não limpe esse bucket e não reutilize uma
configuração de diagnóstico expirada. Se a tentativa falhar, outro envio exige nova
autorização e novo UUID. O modo local usa o mesmo contrato no SQLite de desenvolvimento.

`email=accepted` significa aceitação SMTP, **não** entrega na caixa de entrada.
Confirme recebimento/spam e depois teste recuperação de uma compra legítima.
`unknown` significa que não foi possível concluir se o provedor aceitou; não reenvie
automaticamente. `already_attempted` confirma que o envio não foi repetido.
Após coletar o resultado, salve `HEADBOP_COMMERCE_PREFLIGHT=0` e esvazie as duas
variáveis de envio. Não altere a chave de privacidade. Os testes não concedem licença,
não confirmam assinatura de webhook, preço de checkout ou situação da conta Cakto.

No Render Free, as portas SMTP 25/465/587 são bloqueadas. A Brevo oferece STARTTLS
na porta 2525, usando o **login SMTP e a chave SMTP** do painel (não a chave API).
Verifique o remetente na Brevo. Um remetente Gmail pode sofrer reescrita pelo
provedor e filtragem de spam; isso não equivale a um domínio próprio autenticado.
A conta transacional também deve estar habilitada. Não são garantias de entrega.
Referências: [Render Free](https://render.com/docs/free),
[SMTP Brevo](https://help.brevo.com/hc/en-us/articles/7924908994450-Send-transactional-emails-using-Brevo-SMTP),
[portas Brevo](https://help.brevo.com/hc/en-us/articles/10905415650322-Which-SMTP-port-should-I-use-Port-587-465-or-2525).

### Interpretar recusas do diagnóstico

- `token_rejected_400/401/403`: recusa na emissão do token Cakto. Confira o par de
  credenciais, estado da chave e escopos; a consulta de pedidos ainda não ocorreu.
- `orders_rejected_401/403`: o token foi emitido, mas a consulta foi recusada.
  Confira `read` e `orders`, restrições da conta e validade do token.
- `smtp_rejected_535`: a Brevo não verificou login/chave SMTP.
- `smtp_rejected_525`: segundo a Brevo, IP de origem não autorizado. Confira o
  alerta de segurança e autorize apenas a origem legítima; não desative a proteção
  global por tentativa. `450` pode indicar conta transacional ainda sem ativação;
  `454` indica falha temporária de autenticação.

Somente códigos numéricos conhecidos são registrados. Textos das respostas e
conteúdo das credenciais continuam privados. O diagnóstico OAuth usa os mesmos
campos documentados que o cliente de pedidos (`client_id` e `client_secret`).
Referência: [recusas SMTP Brevo](https://help.brevo.com/hc/en-us/articles/115000188150-Troubleshooting-Issues-with-Brevo-SMTP).

## Fila e qualidade premium

Uma renderização por vez e até três aguardando, sujeitas às cotas de disco e
à restrição de uma tarefa por identidade/grupo de convidados. Premium recebe
prioridade entre tarefas aguardando; um render em andamento não é interrompido.
Após esperar dois orçamentos de render, tarefas antigas têm precedência para
evitar espera indefinida. O prazo de reserva/cliente inclui a espera limitada.
Cancelamentos e falhas não consomem previews. Full HD (1080) e 60 FPS exigem
licença atual ao editar, importar XML e iniciar/executar o render; 24/30 FPS e
640/720 permanecem selecionáveis. Previews gratuitos continuam em 640 px/24 FPS.

## Analytics e painel administrativo

Aplique também a migration `analytics_admin`; o CI e o smoke Docker percorrem
todas as migrations em ordem. Configure `HEADBOP_ANALYTICS_ENABLED=1` e
`HEADBOP_ADMIN_EMAIL` para habilitar `/admin`. Não há credencial pública de banco.
Veja [ANALYTICS.md](ANALYTICS.md) para métricas, acesso, limites e retenção.

## Recorte de áudio e aviso de fila

Uploads continuam limitados a 20 MiB por arquivo. Para áudio longo, o navegador
lê metadados e oferece início/duração e escuta local, sem decodificar todo o
áudio via Web Audio. Se o navegador não reconhecer o formato, o usuário pode
definir o intervalo manualmente. O servidor exige início finito entre 0 e
86400 s e duração de 0,5–30 s, faz seek com FFmpeg e valida o resultado.
Intervalos fora do arquivo são recusados; XML continua contendo somente o
áudio do projeto, preservando o limite e a timeline. Timeout, whitelist de
formatos/protocolos, cotas e limpeza do upload original permanecem ativos.

Fila global cheia retorna `queue_full`, distinta de tarefa já pendente no
mesmo escopo (`render_pending`). A oferta premium só aparece para acesso
gratuito informado pelo backend; não altera a admissão e não promete vaga
imediata quando as quatro vagas estão ocupadas.


## Diagnóstico de latência da análise

A imagem Docker executa `python -m headbop.warmup` no build, usando áudio
sintético sem dados de usuários. O cache Numba fica em `/opt/headbop-numba`,
com alvo de CPU genérico para permitir reutilização entre builder e runtime.
Isso reduz recompilações, mas não elimina importações nativas ou garante
latência específica. OpenCV usa uma thread para limitar contenção de CPU.

No Render, procure por `Project analysis outcome=` nos logs da aplicação.
O registro contém somente resultado, duração total e duração em segundos
por etapa (normalização, decodificação, análise musical, segmentação,
preparação, rig, keyframes e persistência), sem mídia ou identificadores.
Compare a primeira análise após restart com análises subsequentes usando
o mesmo trecho e imagem; monitore CPU, memória, falhas e latência.
Não trate o plano Free como capacidade comercial validada.

A alteração não aumenta a concorrência nem altera a fila, a autorização
ou a qualidade do render. Antes de aumentar réplicas é necessário migrar
mídia e fila local para serviços compartilhados, conforme descrito acima.
