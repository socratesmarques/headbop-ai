# Modelo comercial e integração Cakto

## Contrato

Produção sempre ativa o controle comercial. Desenvolvimento pode executar o editor
histórico com `HEADBOP_COMMERCE=0`; use `1` para testar o freemium. Nenhuma opção do
frontend concede premium. `CAKTO_ENABLED=0` mantém vendas indisponíveis, sem
pagamentos simulados ou checkout fictício.

Cada identidade tem dois previews concluídos. Antes da fila, uma transação reserva
uma vaga. Reservas contam para admissão, mas não como sucesso; falhas e cancelamentos
liberam a vaga. Reservas abandonadas expiram após o orçamento máximo da fila mais
120 segundos. O contador persiste em Supabase, independentemente da mídia local.
Reabrir um resultado pronto não gera outro consumo. Alterar configurações invalida
o resultado e uma nova renderização usa outra vaga.

Preview gratuito: até 6 segundos, 640 px, 24 FPS e identificação Headbop no vídeo.
Ele é gerado diretamente, sem renderizar o arquivo completo antes nem fazer uma
segunda codificação. `/preview` serve apenas esse arquivo. `/video`, com qualquer
valor de `download` ou requisição Range, e `/export` consultam a licença no backend.
Depois da compra, `POST /render?full=true` produz o MP4 completo com os ajustes
salvos. Conteúdos já recebidos pelo navegador não podem ser revogados retroativamente.

Premium não tem a franquia comercial, mas mantém os limites técnicos de CPU,
concorrência, disco, duração, resolução, upload e taxa de requisições.

## Identidade e privacidade

Sessão opaca HttpOnly, Secure em produção, SameSite=Strict, hash do token no banco,
CSRF nas alterações e origem canônica. Convidados têm projetos isolados. Em produção,
a sessão dura sete dias; apagar cookies ou usar outro navegador cria outra identidade.
Não é possível provar que dois visitantes anônimos são a mesma pessoa sem exigir
identificação. A prevenção proporcional usa limites persistentes de criação,
renderização e até seis previews gratuitos concluídos/reservados por rede por dia.
Redes compartilhadas podem atingir esse limite conjuntamente. Não há fingerprinting.

O escopo de rede é um HMAC com chave privada estável; os identificadores diários dos
previews são removidos após 48h pela limpeza. A associação de rede da identidade é
mantida para as cotas técnicas. Não se armazenam IPs crus nas tabelas comerciais.

## Banco

Aplique `supabase/migrations/202612050001_commerce.sql` como proprietário do banco.
Schema privado `headbop`, fora dos schemas expostos pelo PostgREST. Dez tabelas:
`users`, `sessions`, `guest_owners`, `rate_limits`, `preview_jobs`, `orders`,
`licenses`, `license_access`, `webhook_events`, `recovery_challenges`.

O runtime conecta diretamente ao Postgres do Supabase com o papel dedicado
`headbop_server` (ou seu nome com sufixo do projeto no session pooler). Todas as
tabelas têm RLS habilitado e forçado, política exclusiva para esse papel, índices,
PKs/FKs e constraints. `anon`, `authenticated` e PUBLIC não têm acesso ao schema.
Não há chave service role no frontend; a aplicação não precisa dessa chave.

A migração não contém senha. Defina uma senha forte para o papel pelo administrador
e salve a URI somente em `SUPABASE_DB_URL`. Use conexão direta ou **session pooler**;
transaction pooling não é suportado porque o adaptador configura a sessão SQL.
Obrigatórios em produção: `sslmode=verify-full` e certificado raiz confiável.
O papel da aplicação não pode criar tabelas ou contornar RLS. Transações curtas usam
um advisory lock para serializar contagem, concessão e revogação; rede e SMTP ficam
fora das transações. O serviço atual continua de instância única.

## Configuração Cakto

Documentação oficial consultada em 05/12/2026:

- [Webhooks](https://docs.cakto.com.br/conceitos/webhooks)
- [Autenticação OAuth2](https://docs.cakto.com.br/authentication)
- [Consulta de pedido](https://docs.cakto.com.br/api-reference/orders/retrieve)
- [Checkout hospedado](https://docs.cakto.com.br/comece-aqui/criar-checkout).

1. Cadastre produto de pagamento único (`unique`), base R$ 15,00, BRL, com taxa de
   serviço Cakto de R$ 0,99 ao comprador: **total anunciado e cobrado R$ 15,99**.
   Não altere a base para R$ 15,99 mantendo essa taxa, pois somaria R$ 16,98. Não ative assinatura,
   parcelamento inteligente ou cupons que alterem o total. Configure o checkout oficial.
2. Configure `CAKTO_PRODUCT_ID` e `CAKTO_CHECKOUT_URL=https://pay.cakto.com.br/...`.
3. Crie credenciais com escopo `read orders`; defina `CAKTO_CLIENT_ID` e
   `CAKTO_CLIENT_SECRET`. O cliente reutiliza o token OAuth até próximo de expirar.
4. Cadastre `https://DOMINIO/api/webhooks/cakto`, selecione o produto e eventos
   `purchase_approved`, `purchase_refused`, `pix_gerado`, `pix_expirado`, `refund`,
   `chargeback`, `refund_requested` (boleto/PicPay, se habilitados).
5. Salve a chave secreta gerada em `CAKTO_WEBHOOK_SECRET`. O receptor exige HMAC-SHA256
   `v1=...`, calculado sobre `timestamp.corpo_cru`, e timestamp dentro de 300 segundos.
   Não aceita apenas `secret` no JSON. V1 objeto e V2 lista são suportados.
6. Configure SMTP com STARTTLS e remetente autorizado, operador e suporte. Teste a
   entrega real e autenticação de domínio no provedor de e-mail.
7. Só então ative `CAKTO_ENABLED=1`. A inicialização recusa configuração incompleta.

O endpoint confirma 202 somente após persistir os eventos mínimos. Não guarda o corpo
completo, cartões, CPF, endereços ou segredo do webhook. A fila é processada a cada
15 segundos, com retentativas exponenciais até uma hora entre tentativas. Interrupção
não perde o evento; o próximo processo retoma pendências. Eventos ignorados ficam
marcados. Falhas não incluem dados sensíveis nos logs.

Cada evento é deduplicado por hash de semântica (evento, pedido, estado e datas do
pagamento/revogação), sem incluir timestamp de entrega. Só o pedido consultado na API
oficial pode conceder licença: ID correspondente, produto correto, BRL, `baseAmount`
de 1500 centavos, `amount` total de 1599 centavos, sem desconto, produto único,
sem assinatura/plano e estado `paid`. A documentação oficial define `baseAmount`
antes de taxas/descontos e `amount` após taxas/descontos; não se usa o líquido do
produtor nem se subtrai `fees`. O banco grava o total verificado de 1599 centavos. O evento de teste
fixo do painel não representa uma compra da conta e não basta para conceder acesso.

Refund/chargeback autenticado suspende imediatamente a licença e depois é conciliado.
Uma revogação terminal não é desfeita por aprovação atrasada ou resposta antiga da API.
Recusa, autorização sem pagamento e pendência não dão acesso. Uma reversão legítima de
contestação exige revisão administrativa documentada ou novo pedido; não há reativação
automática por evento antigo.

**Monitoramento obrigatório:** a Cakto não promete repetir automaticamente respostas
HTTP de erro; acompanhe o histórico e reenvie entregas recusadas. Para eventos aceitos,
monitore `webhook_events` em `received` com tentativas crescentes. Nenhum agendamento
artificial mantém o Render gratuito acordado. Não há reconciliação periódica de todos
os pedidos sem webhook: configure alertas e conciliação operacional na Cakto.

## Recuperação

`POST /api/access/recover` recebe e-mail + número/UUID do pedido e retorna a mesma
mensagem genérica e um desafio opaco, exista ou não uma licença. Se houver compra
ativa correspondente, envia código de oito dígitos ao e-mail armazenado/verificado
pela consulta Cakto. Código expira em dez minutos, tem cinco tentativas, é de uso
único e fica vinculado à identidade solicitante. O banco mantém somente seu HMAC.
Há limites por rede, e-mail, usuário e globais.

`POST /api/access/verify` verifica o código e a licença atual em transação, associa
o acesso à identidade atual e troca sessão/CSRF. Projetos continuam com o mesmo dono;
recuperar premium em outro navegador não transfere projetos de terceiros. Revogação
afeta todas as identidades associadas à licença. A aplicação nunca retorna o código
nem permite um modo de aprovação fictícia em produção.

## Operação e retenção

Backups do Supabase devem incluir o schema privado. Dados comerciais não expiram com
o TTL dos projetos. Desafios e limites expiram; falhas antigas de preview são removidas.
Histórico de sucesso e pedidos/licenças permanece para contagem e recuperação.
Defina com o responsável os prazos jurídicos de retenção, procedimento de exclusão,
backup/restauração e atendimento antes de abrir vendas. A UI usa o responsável
Socrates e o suporte informado; não inventa CNPJ, endereço, SLA ou prazo de reembolso.

## Fila e qualidade premium

Uma renderização por vez e até três aguardando, sujeitas às cotas de disco e
à restrição de uma tarefa por identidade/grupo de convidados. Premium recebe
prioridade entre tarefas aguardando; um render em andamento não é interrompido.
Após esperar dois orçamentos de render, tarefas antigas têm precedência para
evitar espera indefinida. O prazo de reserva/cliente inclui a espera limitada.
Cancelamentos e falhas não consomem previews. Full HD (1080) e 60 FPS exigem
licença atual ao editar, importar XML e iniciar/executar o render; 24/30 FPS e
640/720 permanecem selecionáveis. Previews gratuitos continuam em 640 px/24 FPS.
