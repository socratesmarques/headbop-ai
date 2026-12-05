# Headbop AI

Uma imagem, um trecho de música e uma animação no ritmo. Estúdio com tema escuro,
preparação automática, presets Auto/Smooth/Hard/Velocity, pincel inteligente,
recorte manual, articulação opcional e controles avançados.

**Modelo comercial:** dois previews gratuitos concluídos por identidade de navegador,
sem cadastro. Preview de até 6 segundos com identificação Headbop. Acesso premium de
R$ 15,99 no total (produto de R$ 15,00 + taxa Cakto de R$ 0,99), em pagamento único, libera MP4 completo e projeto editável XML Headbop, sem
limitação comercial de previews/downloads. Os limites técnicos continuam valendo.
A aplicação só concede premium após confirmação do pedido na API Cakto e verificação
do e-mail; o navegador não decide a autorização.

**Estado:** implementação disponível para configurar e validar. Não habilite vendas
sem Supabase, Cakto, SMTP, proxy e operação verificados. Veja o
[relatório de entrega](docs/PRODUCTION_REPORT.md) e o [guia de produção](docs/PRODUCTION.md).

## Desenvolvimento local

Requer Python 3.12/3.13 e FFmpeg/ffprobe no PATH:

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.lock
pip install --no-deps -e .
HEADBOP_ENV=development HEADBOP_COMMERCE=1 uvicorn headbop.main:app --host 0.0.0.0 --port 3000 --no-proxy-headers
```

Abra `http://localhost:3000`. Nesse modo o banco comercial é SQLite local, para
experimentação e testes. O checkout fica desativado sem configuração. O editor local
histórico sem monetização continua disponível com `HEADBOP_COMMERCE=0`.
**Em produção o freemium é obrigatório e SQLite não é aceito.**

Copie `.env.example` para seu gerenciador de ambiente. O Uvicorn não carrega `.env`
automaticamente; exporte as variáveis ou use o mecanismo do seu ambiente. Nunca
versione credenciais. Não existem pagamentos aprovados fictícios no runtime.

## Produção

Render/Docker executam um único worker. `PORT`, `RENDER_EXTERNAL_URL` e `/api/health`
são suportados. Dados comerciais e sessões ficam no Supabase Postgres; mídia e
renderização permanecem no servidor. Arquivos são temporários e podem ser perdidos
em restart/deploy sem disco persistente. Licenças e contagens não dependem deles.

```bash
docker build -t headbop-ai .
# Configure Supabase e demais variáveis do guia antes de usar HEADBOP_ENV=production.
docker run --rm --env-file .env -p 3000:3000 headbop-ai
```

- [Produção, requisitos, Render e recuperação](docs/PRODUCTION.md)
- [Cakto, Supabase, franquia e autenticação](docs/COMMERCE.md)
- [Arquitetura e análise inicial](docs/ARCHITECTURE.md)
- [Contrato XML e motor](docs/CONTRACT.md)
- [Regras para alterações](AGENTS.md)

## Limites e formatos

Imagem PNG/JPEG/WebP de até 20 MiB e 16 megapixels, normalizada até 1600 px.
Áudio de até 20 MiB: selecione um trecho de 0,5–30 segundos antes de analisar.
O trecho é normalizado em WAV mono 22050 Hz; o original temporário é removido.
MP4 H.264/AAC: 24/30/60 FPS, saída 640/720/1080 e formatos original, quadrado ou
vertical. As dimensões finais dependem do aspecto. XML v1/v2 incorpora imagem,
áudio, máscara e animação conforme o esquema; não é XML genérico para outros editores.

O motor v2 é padrão. A preparação usa BPM, energia e confiança rítmica para propor
movimento equilibrado; ajustes manuais e motor legado continuam disponíveis.
Análise musical e recorte são heurísticos: revise o resultado antes de exportar.
A ilustração animada da home é demonstrativa, não um resultado prometido para qualquer imagem.

## Testes

```bash
ruff check .
pytest -q
python scripts/browser_smoke.py
python scripts/i18n_browser_test.py
python scripts/brush_browser_test.py
python scripts/commerce_browser_test.py
python scripts/container_commerce_smoke.py --image headbop-ai
```

Para integração PostgreSQL, aplique a migration em um **banco descartável** e defina
`HEADBOP_TEST_DB_URL` com o papel `headbop_server`. Esses testes apagam as tabelas do
schema de teste; nunca use produção. Sem essa variável, os casos PostgreSQL são
explicitamente pulados. A CI os executa com um serviço Postgres dedicado.

O editor preserva oito idiomas. Novas mensagens comerciais têm português e inglês,
com fallback inglês nos outros idiomas; páginas de termos, privacidade e suporte
estão em português. Suporte comercial: Socrates — socratescosta5555@gmail.com.

Licença do código: [MIT](LICENSE).

A demonstração da home usa uma foto licenciada e um vídeo gerado pelo motor v2.
Consulte [créditos e reconstrução da mídia](docs/ASSET_CREDITS.md).

### Conferir Cakto e SMTP antes de vender

O diagnóstico opcional `HEADBOP_COMMERCE_PREFLIGHT=1` verifica as conexões no próprio
servidor, com vendas ainda desativadas. Um e-mail real exige configuração explícita
e autorização; a tentativa não se repete após restart. Veja os estados de resultado
e o procedimento completo em [produção](docs/PRODUCTION.md#diagnóstico-das-credenciais-sem-abrir-vendas).

## Fila e qualidade premium

Uma renderização por vez e até três aguardando, sujeitas às cotas de disco e
à restrição de uma tarefa por identidade/grupo de convidados. Premium recebe
prioridade entre tarefas aguardando; um render em andamento não é interrompido.
Após esperar dois orçamentos de render, tarefas antigas têm precedência para
evitar espera indefinida. O prazo de reserva/cliente inclui a espera limitada.
Cancelamentos e falhas não consomem previews. Full HD (1080) e 60 FPS exigem
licença atual ao editar, importar XML e iniciar/executar o render; 24/30 FPS e
640/720 permanecem selecionáveis. Previews gratuitos continuam em 640 px/24 FPS.

## Monitoramento privado

O painel `/admin` mostra visitas estimadas, fontes, telas, uso do estúdio, checkout,
licenças ativas e situação da fila/webhooks. Habilite `HEADBOP_ANALYTICS_ENABLED=1`
e configure `HEADBOP_ADMIN_EMAIL` no servidor após aplicar todas as migrations.
Acesso por código enviado somente ao administrador, vinculado ao navegador.
Detalhes de retenção, limites e operação: [ANALYTICS.md](docs/ANALYTICS.md).
