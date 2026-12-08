# Relatório de implementação — 5 de dezembro de 2026

## Resultado e condição de lançamento

Implementação na branch `dev/production-commerce`, baseada em `531c2d3` da main.
Na entrega inicial, o deploy ainda não havia sido realizado (atualização abaixo).
**O produto ainda não está homologado para abrir vendas**: faltam credenciais/configuração externa e testes
reais dos provedores descritos abaixo. `CAKTO_ENABLED=0` é o padrão seguro.

## Atualização após o merge e revisão da demonstração

Em 05/12/2026, o commit `6bd881a` foi publicado no Render. A conexão com o Supabase
foi configurada com papel restrito e certificado TLS. A validação HTTP real confirmou
health/FFmpeg, sessão segura de visitante, dois previews disponíveis, bloqueio de
premium adulterado e revogação da sessão no logout. Pagamentos seguem desativados;
Cakto, entrega de e-mail e demais pendências operacionais não foram homologados.

A revisão `dev/refine-landing-demo` substitui a ilustração por uma foto licenciada
com vídeo de seis segundos gerado pelo motor v2. Remove os controles fictícios,
o fundo claro e a moldura inclinada; usa pausa/progresso reais, pôster estático
para movimento reduzido e pausa fora da tela. Foto e vídeo somam cerca de 803 KiB,
servidos localmente; a home não chama serviços externos para carregar a mídia.
Créditos, licença separada e reconstrução estão em `ASSET_CREDITS.md`.

Validação local da revisão: Ruff, quatro suítes de navegador e verificação visual
em desktop/mobile. Exercitados reprodução/pausa pelo teclado, movimento reduzido,
interrupção fora da tela, falha de mídia com pôster e larguras de 320 a 1440 px.
A suíte Python detectou que o crédito do fotógrafo precisava ser reconhecido como
nome próprio no catálogo; corrigido e revalidado. Os testes de banco dedicados
ficam para o PostgreSQL descartável do CI, sem tocar no Supabase de produção.

## Análise inicial e problemas corrigidos

O repositório foi revisado antes das alterações: FastAPI, autenticação própria com
SQLite, projetos locais com donos imutáveis, frontend sem framework, análise
Librosa, composição OpenCV, codificação FFmpeg e motores/XML v1 e v2. A base tinha
484 testes passando. Foram preservados os contratos de upload, isolamento,
limites de armazenamento, um render ativo e uma vaga de fila, edição manual,
pincel inteligente, histórico, idiomas existentes e `/api/health`.

Os principais problemas para comercialização eram a ausência de autorização
premium e de dados comerciais persistentes, autenticação SQLite dependente do
disco local, fluxo inicial com passos manuais obrigatórios, apresentação sem
pagamento/recuperação, falta de validação explícita do proxy e dependências de
desenvolvimento na imagem de produção. A auditoria também identificou alertas no
Pillow 12.3.0; o runtime agora usa Pillow 13.0.0.

## Entregas

- Interface escura/verde-limão refinada, presets informados pelo áudio, motor v2
  padrão, ajustes avançados recolhidos e pincel opcional. Personalização preservada.
- Modal baseado na referência, responsivo, fechamento/Escape, foco controlado,
  recuperação por e-mail e pedido, preço e benefícios compatíveis com MP4/XML.
- Dois previews gratuitos bem-sucedidos por identidade. Reserva atômica impede
  concorrência ultrapassar a franquia; erros/cancelamentos não cobram. Previews
  separados de até 6 segundos, 640 px, 24 FPS, com identificação no vídeo.
- Backend exige licença atual para vídeo completo, Range/inline e XML; premium
  continua sujeito aos limites técnicos. Proteção proporcional por rede com HMAC.
- Integração Cakto oficial: checkout hospedado, assinatura/timestamp de webhook,
  inbox persistente, idempotência, consulta autenticada do pedido, verificação de
  produto/BRL/R$15 e revogação. Não há aprovação fictícia em produção.
- Recuperação com código de uso único enviado ao e-mail da compra, validade e
  tentativas limitadas, sessão rotacionada, sem transferir projetos entre donos.
- Supabase Postgres privado: dez tabelas, índices, constraints, RLS forçado, papel
  restrito, TLS verificado e pool limitado. Migração offline da autenticação antiga.
- Menos trabalho por frame, limites de threads, preview sem renderizar o vídeo
  completo antes, imagem sem ferramentas de teste e execução sem root.
- SEO, Open Graph, favicon, sitemap/robots, demonstração, FAQ, termos, privacidade
  e suporte configurável: Socrates / socratescosta5555@gmail.com.
- README, AGENTS, documentação operacional/comercial, `.env.example`, blueprint
  Render, Compose e CI com PostgreSQL, navegadores e smoke de contêiner.

## Evidências de validação

- Base original: **484 testes Python passaram**.
- Suíte completa final: **537 testes passaram** em 94,61 segundos. Um caso
  é pulado intencionalmente: migração para SQLite, pois o destino é PostgreSQL.
  Inclui compensação de confirmação SQL perdida e preservação de sessões na migração.
  Há um aviso de depreciação do TestClient/HTTPX, sem falha de execução.
- `ruff check .`, `git diff --check` e `pip check`: passaram.
- `pip-audit -r requirements-runtime.lock --no-deps --disable-pip`: nenhuma
  vulnerabilidade conhecida encontrada na consulta executada. Isso não substitui
  auditoria dos pacotes Debian nem garante ausência de vulnerabilidades futuras.
- `browser_smoke.py`: passou com render real, áudio/MP4, XML v1/v2 e edição.
- `i18n_browser_test.py`: passou nas oito línguas do editor, com trocas repetidas.
- `brush_browser_test.py`: passou em desktop, toque, teclado, desfazer/refazer,
  máscaras, falhas e ausência de render automático involuntário.
- Os quatro scripts de navegador também passaram no GitHub Actions, junto com
  os 537 testes, lint e auditoria de dependências.
  [Execução e logs](https://github.com/socratesmarques/headbop-ai/actions/runs/47537048477/job/145726699319).
- `commerce_browser_test.py`: passou com dois previews reais, bloqueios HTTP,
  modal, preservação do projeto, foco e larguras **320/390/768/1024/1440 px**.
- Testes comerciais rodaram tanto em SQLite de desenvolvimento quanto em
  PostgreSQL 17 descartável, incluindo RLS/permissões, reservas concorrentes,
  duplicação/revogação de pagamentos, códigos expirados e persistência entre
  instâncias. Os provedores externos foram substituídos apenas nos testes.
- Docker: construção concluída, imagem aproximadamente **1,29 GB** não comprimida.
  A execução local do smoke completo de produção ficou bloqueada por falta de
  espaço do host de 8 GB com driver VFS, ao copiar camadas para iniciar contêineres.
  O mesmo smoke **passou no GitHub Actions** após corrigir a espera pelo servidor
  PostgreSQL definitivo e a descoberta da porta efêmera após reinício: `PORT=3107`,
  origem Render, TLS `verify-full`, cookie seguro, sessão/franquia persistentes após
  reinício, checkout desativado, UID 10001 e `pip check`.
  [Execução e logs](https://github.com/socratesmarques/headbop-ai/actions/runs/47537496808/job/145728098725).
  Isso valida o contêiner com PostgreSQL descartável, não uma conta Supabase/Render real.
- Produção existente: `/api/health` respondeu 200 após uma primeira consulta expirar.
  Essa leitura não é teste de carga nem valida o código desta branch no Render.

## Configuração externa obrigatória

1. Criar/selecionar Supabase, aplicar migration, definir senha do papel restrito,
   montar CA, configurar URI com `verify-full`, backups e restauração testada.
2. Se preservar usuários/projetos antigos, parar escritores, fazer backup e usar
   a migração offline; manter os IDs dos donos e o diretório de mídia.
3. Configurar produto único Cakto de R$15, checkout, credenciais de leitura de
   pedidos e webhook assinado. Testar compra real controlada, pendência, recusa,
   duplicação, reembolso e chargeback na conta autorizada, sem usar evento fixo
   do painel como prova de pagamento.
4. Configurar SMTP/STARTTLS e remetente autorizado; validar entrega, caixa de spam
   e recuperação de acesso no dispositivo original e em outro navegador.
5. Confirmar os proxies reais do Render e configurar apenas esses IPs/CIDRs.
   Testar spoofing no ingresso real. Manter a chave HMAC estável entre deploys.
6. Provisionar capacidade adequada e medir carga/latência/memória. Ponto inicial
   recomendado: 2 vCPU / 4 GiB, uma instância/worker; não é benchmark nem promessa
   de capacidade. O Render gratuito pode suspender e perder arquivos locais.
7. Validar reinício real, recuperação de eventos e restauração de backup; monitorar
   webhooks pendentes e reenvios. Não foi implementado artifício para manter o
   Render gratuito acordado nem reconciliação periódica de todos os pedidos.
8. Revisar informações legais e definir retenção comercial, exclusão de dados,
   atendimento e política operacional de reembolso com o responsável. Nenhum
   CNPJ, endereço, testemunho, SLA ou prazo jurídico foi inventado.

## Limitações conhecidas

- Identidades anônimas dependem da sessão: não existe identificação perfeita de
  uma pessoa sem cadastro/fingerprinting. O limite diário por rede reduz abuso;
  redes compartilhadas podem atingir o limite juntas.
- Mídia continua local e temporária. O banco comercial persistente não transforma
  arquivos em backup; recuperar premium em outro navegador não transfere projetos.
- Comercialização nova está em português/inglês, com fallback em inglês nos demais
  idiomas; o editor mantém seus oito idiomas. Revisão humana das traduções segue útil.
- Licenças vitalícias continuam sujeitas a reembolso/chargeback e aos limites
  técnicos. Reversões de disputas precisam de revisão administrativa documentada.
- Falhas simultâneas de banco/processo exigem observabilidade e conciliação; testes
  não cobrem todas as interrupções possíveis de infraestrutura distribuída.
- Não foram executados teste de carga em infraestrutura comercial, pentest externo,
  varredura CVE da imagem Debian ou homologação real de Cakto/Supabase/SMTP/Render.

## Diagnóstico operacional — 05/12/2026

- Adicionado diagnóstico opcional no servidor para OAuth/permissão de leitura Cakto
  e STARTTLS/login SMTP, sem abrir vendas nem expor respostas dos provedores.
- Envio de e-mail de teste somente com destinatário/UUID configurados após autorização.
  Reserva persistente evita repetição por restart/concorrência; falhas ambíguas não
  são reenviadas. Nenhum pedido/licença fictício é criado.
- 18 testes específicos passaram: TLS obrigatório, ausência de envio por padrão,
  sanitização dos logs, permissão de leitura sem baixar pedidos, concorrência,
  reinício, timeout sem repetição e ausência de alteração da configuração de vendas.
- Credenciais externas, recebimento do e-mail, webhook e compra real ainda dependem
  da validação operacional após este deploy. Não considerar esses testes unitários
  prova de funcionamento das contas externas.

### Evidência externa e refinamento do diagnóstico

- CI do PR #8: **555 testes passaram, 1 skip**, quatro fluxos de navegador, auditoria
  e build/smoke Docker passaram. Deploy `dep-dca6mkbtqb8s73fog9gg` ficou Live.
- Em 05/12/2026 às 16:53 e 17:07 (São Paulo), as verificações reais do Render
  retornaram `cakto=auth_failed smtp=auth_failed email=not_sent`, inclusive após
  atualização das credenciais pelo operador. Nenhum e-mail foi enviado.
- Vendas permanecem desligadas. Para diferenciar credenciais, escopo, IP e conta
  sem expor respostas, o diagnóstico agora identifica a etapa Cakto e códigos
  HTTP/SMTP previamente permitidos. O motivo específico ainda requer nova execução.

## Total do checkout aprovado — 05/12/2026

- Após autorizar os IPs Render na Brevo, Cakto/SMTP autenticaram. O único e-mail de
  teste foi aceito e o operador confirmou o recebimento. Webhook sem assinatura
  foi rejeitado com HTTP 401. Webhook legítimo, compra e recuperação ainda pendem.
- Checkout público mostrou produto R$ 15,00 + taxa R$ 0,99, total R$ 15,99, somente
  Pix. O operador aprovou anunciar **R$ 15,99**. Base e taxa na Cakto são preservadas.
- Home, oito idiomas, modal e termos exibem o total; modal/home explicam a composição.
  O texto do provedor deixa de prometer cartão antes de sua habilitação na Cakto.
- Backend confere base 1500 e total 1599 centavos, sem desconto, e persiste 1599.
  Isso corrige a rejeição que a comparação antiga com total 1500 causaria.
  Nenhum pedido foi fabricado em produção. A confirmação de uma compra real continua
  obrigatória antes de declarar a operação comercial validada.
- Testes acrescentados para total persistido/recuperação, totais/base/descontos
  divergentes, valores não finitos e apresentação do preço em telas pequenas.

## Abertura solicitada pelo operador — 05/12/2026

O operador solicitou habilitar vendas com o total de R$ 15,99 e remover os links
GitHub da interface pública. OAuth Cakto, autenticação SMTP e recebimento do e-mail
foram confirmados. Compra real, assinatura do webhook em produção e recuperação
de uma licença paga continuam pendentes; habilitar checkout não certifica esse fluxo.

## Fila e qualidade premium

Uma renderização por vez e até três aguardando, sujeitas às cotas de disco e
à restrição de uma tarefa por identidade/grupo de convidados. Premium recebe
prioridade entre tarefas aguardando; um render em andamento não é interrompido.
Após esperar dois orçamentos de render, tarefas antigas têm precedência para
evitar espera indefinida. O prazo de reserva/cliente inclui a espera limitada.
Cancelamentos e falhas não consomem previews. Full HD (1080) e 60 FPS exigem
licença atual ao editar, importar XML e iniciar/executar o render; 24/30 FPS e
640/720 permanecem selecionáveis. Previews gratuitos continuam em 640 px/24 FPS.

Validação desta alteração: testes locais direcionados (109 aprovados, 33 de
Postgres ignorados sem banco descartável), navegador comercial com dois previews
reais e bloqueio dos controles pagos, oito idiomas em desktop/390/320 px e Ruff.
A primeira suíte completa teve 552 aprovações e uma falha de catálogo dos novos
rótulos; o catálogo foi corrigido e sua suíte passou. CI completo acompanha o PR.

## Analytics e administração — 05/12/2026

Implementados analytics próprios com retenção de 90 dias e painel `/admin`
protegido por código enviado ao e-mail do operador. Nenhuma permissão comercial
é derivada da telemetria. Métricas não expõem registros individuais.

Testes direcionados: 5 aprovados e 1 Postgres ignorado sem banco descartável;
navegador real aprovado para login, saída, opt-out e 320/390/768/1440 px.
A suíte completa, Postgres descartável, Docker e demais fluxos acompanham o PR.
Supabase advisors não apresentou alertas antes da migration. Verificação final
de grants/RLS e coleta ocorrerá após aplicar a migration e publicar.

Não inclui monitoramento externo de uptime nem alertas automáticos. O painel
consulta o próprio serviço e não detecta o período em que ele fica suspenso.
Visitas anteriores à ativação não podem ser reconstruídas com precisão.

Validação adicional: suíte local completa com 559 aprovações e 35 testes
ignorados (Postgres não configurado localmente). No CI, a migration e a
persistência Postgres passaram; o teste de inventário esperava dez tabelas e
foi atualizado para incluir as quatro novas, mantendo a exigência de RLS
forçado em todas. Migration aplicada no Supabase; grants públicos ausentes
e advisors sem alertas após aplicação.

Correção do acesso administrativo: uma recusa pelo intervalo de um minuto
consumia a franquia horária antes de ser negada. Verificação/reserva das duas
janelas agora é atômica; o frontend mostra Retry-After e preserva o desafio
em reload sem guardar o código. Testes usam SMTP capturado localmente; nenhum
novo e-mail real de diagnóstico foi enviado para esta correção.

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


## Rascunho local e preparação de áudio no navegador

O botão "Testar movimento agora" usa Web Audio e Canvas para estimar energia e
ataques e animar a imagem inteira por até seis segundos. É um rascunho com
identificação Headbop, não um MP4 nem uma reprodução fiel do motor v2; não
grava arquivos no servidor nem reserva franquia de renders oficiais. A UI
respeita o bloqueio comercial conhecido. Toda autorização de exportação,
franquia oficial e renderização continua no backend.

Quando há recorte escolhido e a mídia compatível tem até 120 segundos, o
navegador pode enviar o trecho mono PCM16 22050 Hz em vez do arquivo completo,
somente se a transferência ficar menor. A decodificação local tem espera
limitada e fallback para o caminho existente. O servidor aceita sem FFmpeg
somente WAV canônico de 44 bytes de cabeçalho com tamanhos, duração e parâmetros
exatos; outros arquivos seguem a validação e o recorte FFmpeg anteriores.
A análise musical definitiva permanece no servidor; dados de ritmo do
rascunho nunca são enviados ou aceitos como confiáveis.

Verificação isolada das funções JavaScript publicadas: sinal sintético de
120 BPM detectado como 120, onze ataques em seis segundos, silêncio sem BPM
e WAV de 264644 bytes a 22050 Hz. Incluídos testes de cabeçalho PCM, limites e fluxo comercial no CI; a suíte completa e o desempenho real no
Render ainda não foram executados neste ambiente. Não há promessa de
latência, capacidade concorrente ou compatibilidade com todos os navegadores.


## Prévia de ajustes do projeto no dispositivo

O estúdio oferece um segundo teste local, após a análise, que usa a timeline
canônica retornada pela API, em vez da estimativa inicial de energia. Canvas
compõe imagem inteira, rig v2 de camada única ou corpo/cabeça, com interpolação
de keyframes e transformações relativas. Resolução de trabalho de até 480 px,
duração de até seis segundos e identificação visual; composição no navegador
não promete igualdade pixel a pixel com o MP4 OpenCV/FFmpeg. Recorte legado
sem rig v2 mantém o preview oficial como fallback.

A API fornece somente seis segundos de PCM e camadas fixas do próprio projeto,
com sessão, verificação de acesso, limites de requisição e no-store. Rascunhos
não iniciam jobs nem consomem previews oficiais. O backend ainda gera
keyframes quando ajustes precisam ser salvos e mantém todas as autorizações
de MP4/XML. O navegador reutiliza mídia na sessão e invalida o cache quando
máscara/rig/projeto mudam; trocar preset não recarrega a imagem e máscara quando
inalteradas. Abrir projeto do histórico não inicia render automaticamente.

Verificações isoladas do JavaScript: interpolação de posição/rotação,
interpolação relativa da cabeça, dimensão vertical 270x480 e sinal de rotação
compatível com OpenCV. Adicionados testes de propriedade, corte de áudio,
franquia e reprodução sem POST de render no navegador. CI completo e
benchmark de capacidade no Render pendentes nesta entrega; sem alteração de
plano, cobrança ou configuração de produção.


## Redesign e galeria pública

Três espaços de vídeo são administrados no painel /admin e exibidos na landing page com reprodução sob demanda. Aceita MP4 H.264, áudio AAC opcional, até 30 s e 6 MiB por slot. Somente mídia explicitamente publicada é pública; projetos continuam privados. Capa JPEG é extraída no servidor. URLs revisionadas, suporte a Range e cache de mídia por 120 segundos evitam downloads simultâneos na abertura. A tabela privada showcase_videos tem três slots, RLS forçado e acesso restrito ao backend. A migration supabase/migrations/20261208150000_showcase_videos.sql deve ser aplicada antes da publicação; o banco de produção não foi alterado.

Validação isolada de FFprobe e FFmpeg: vídeo sintético H.264 de 1 s, 160x120, gerou JPEG 480x360. Testes de API e navegador foram adicionados. Não foi possível clonar o repositório no ambiente local devido a DNS, portanto CI completo e revisão visual no navegador permanecem pendentes. Não houve mudança de plano ou cobrança.
