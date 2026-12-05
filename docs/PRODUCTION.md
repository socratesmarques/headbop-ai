# Produção comercial — Render + Docker + Supabase

Esta versão implementa o produto, mas **não certifica a implantação real**. Não
publique com vendas habilitadas antes de validar os serviços externos abaixo.
O plano gratuito do Render suspende o serviço e usa disco efêmero; não é uma base
adequada para promessa de disponibilidade comercial. Não há keep-alive artificial.

## Infraestrutura

- Uma instância Linux, um worker Uvicorn, uma renderização ativa e outra na fila.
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
