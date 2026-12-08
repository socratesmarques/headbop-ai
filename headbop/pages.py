"""Public, indexable commercial pages with escaped operator configuration."""
import html
import os
from pathlib import Path
from fastapi.responses import HTMLResponse, Response

STATIC = Path(__file__).parent / "static"


def install_pages(app, config, store):
    origin = config.origin or "http://localhost:3000"
    operator = html.escape(os.getenv("HEADBOP_OPERATOR", "Socrates"))
    support = os.getenv("HEADBOP_SUPPORT_EMAIL", "socratescosta5555@gmail.com")
    # Restrict the mailto attribute independently from the visible text.
    from .commerce import normalized_email
    support = html.escape(normalized_email(support), quote=True)
    contact = f'<a href="mailto:{support}">{support}</a>'
    retention = f"{store.ttl / 3600:g} horas"
    content = {
        "terms": ("Termos de uso", f"""
<h2>Crie com arquivos que você pode usar</h2><p>O Headbop transforma uma imagem e um trecho de áudio em animação. Envie apenas arquivos sobre os quais você tenha os direitos ou as autorizações necessárias. Você mantém os direitos sobre seus arquivos. Não use o serviço para conteúdo ilegal, invasão de privacidade ou consumo automatizado abusivo de recursos.</p>
<h2>Experimente antes de comprar</h2><p>Você pode usar o estúdio sem cadastro e concluir dois previews gratuitos por identidade de navegador. O preview tem até 6 segundos, resolução reduzida e identificação Headbop. Falhas e cancelamentos não consomem previews. Há limites compartilhados por rede para reduzir abuso; eles não dão acesso aos projetos de outras pessoas.</p>
<h2>Acesso premium</h2><p>O total é R$ 15,99 em pagamento único pelo checkout oficial da Cakto: R$ 15,00 do produto mais R$ 0,99 de taxa de serviço da Cakto, já incluída no total anunciado. A compra confirmada libera acesso vitalício às funcionalidades premium do Headbop, sem mensalidade nem limitação comercial de previews e downloads. Não é um serviço de armazenamento vitalício. O MP4 completo inclui todo o áudio aceito no projeto, até 30 segundos; o XML é um projeto editável no formato Headbop, não um formato universal de editores de vídeo.</p>
<p>Continuam valendo os limites técnicos: até 20 MiB por arquivo, imagem de até 16 megapixels, trecho selecionado de áudio entre 0,5 e 30 segundos, cotas de armazenamento e fila. A resolução de saída depende da configuração e das proporções da imagem; não garantimos ganho de detalhe por ampliação.</p>
<h2>Acesso e disponibilidade</h2><p>A liberação depende da confirmação legítima do pagamento e da verificação de um código enviado ao e-mail da compra. Pagamentos pendentes ou recusados não liberam acesso. Reembolsos e contestações revogam a licença associada. Em caso de divergência, entre em contato para análise.</p>
<p>O processamento pode ficar indisponível durante manutenção, falhas ou esgotamento da capacidade. Arquivos são temporários: baixe seus projetos. A licença é persistente e pode ser recuperada em outro navegador, mas isso não restaura mídias removidas.</p>
<h2>Reembolsos e atendimento</h2><p>Solicite suporte ou reembolso a {contact}, informando o número do pedido. Também é possível usar os canais indicados no comprovante da Cakto. Os direitos aplicáveis ao consumidor permanecem preservados; esta página não restringe direitos legais nem promete prazos que não foram confirmados.</p>
<h2>Responsável</h2><p>{operator} · {contact}.</p>"""),
        "privacy": ("Política de privacidade", f"""
<h2>Quem responde pelos dados</h2><p>{operator}, contato {contact}. Use esse endereço para dúvidas e solicitações de acesso, correção ou exclusão de dados.</p>
<h2>Arquivos e projetos</h2><p>Imagem e áudio são processados no servidor Render com Librosa, OpenCV e FFmpeg. Não são enviados a serviços externos de IA nem usados por esta aplicação para treinar modelos. Projetos ficam isolados por sessão e são removidos após {retention} sem atualização, em limpeza periódica. Podem ser perdidos antes disso em reinícios ou implantações com disco temporário. Não envie arquivos como única cópia.</p>
<h2>Identidade e segurança</h2><p>Um cookie HttpOnly identifica sua sessão; não contém a licença premium. O backend consulta a autorização no banco. Sessões comerciais duram até sete dias. O idioma é salvo localmente no navegador. Não usamos fingerprinting, publicidade comportamental ou cookies de marketing nesta aplicação.</p>
<p>Para limitar abuso, mantemos identificadores HMAC de rede no servidor, protegidos por uma chave privada. Os identificadores usados na franquia diária são removidos após 48 horas, na limpeza periódica; os limites de requisição expiram por janela. A associação de rede da sessão é mantida com a identidade. Esses identificadores são pseudônimos, não dados anônimos. A infraestrutura pode ter logs próprios de conexão, segundo suas políticas.</p>
<h2>Compra e recuperação</h2><p>O Supabase armazena identidades, sessões em hash, contagem de previews, e-mail e referência do pedido, estado do pagamento, licença e registros mínimos de eventos. A Cakto recebe o pagamento em seu próprio checkout. O Headbop não armazena dados de cartão, CPF ou cópias completas dos webhooks. O provedor de e-mail configurado entrega códigos de acesso. Códigos são guardados apenas em hash e expiram em 10 minutos.</p>
<h2>Métricas de uso</h2><p>Medimos páginas vistas, origem por categoria, tamanho de tela e atividade recente. Um identificador aleatório por aba é guardado no sessionStorage e convertido no servidor em um HMAC que muda diariamente; as métricas ficam por até 90 dias. Não guardamos IP, URL completa, parâmetros de campanha, nome, e-mail ou conteúdo dos arquivos nas tabelas de visitas. Esses registros são pseudônimos e não identificam com precisão pessoas únicas. DNT e Global Privacy Control desativam a coleta de visitas. Contagens operacionais de previews e pagamentos continuam necessárias ao serviço.</p><button id="analytics-optout" type="button">Desativar métricas de visitas neste navegador</button><p id="analytics-choice" role="status"></p>
<h2>Retenção e seus pedidos</h2><p>Identidades, contagens e registros de compra e licença permanecem enquanto necessários à recuperação do acesso e à prevenção de abuso. A licença não expira quando o servidor reinicia. Solicitações de exclusão são avaliadas pelo responsável, incluindo eventuais obrigações de conservação de registros. Informe seu pedido ao suporte; não envie senhas, códigos de acesso ou dados de cartão.</p>
<p>Render, Supabase, Cakto e o provedor de e-mail participam da operação e podem processar dados em regiões diferentes. Consulte também suas políticas.</p>"""),
        "support": ("Suporte e reembolsos", f"""
<h2>Fale com {operator}</h2><p>Escreva para {contact}. Para compras, informe o número do pedido e o e-mail usado no checkout. Para falhas, descreva a etapa e a mensagem exibida. Não envie cartão, senha ou código de verificação. Não há um prazo de resposta anunciado nesta página.</p>
<h2>Já paguei e o acesso não abriu</h2><p>Volte ao estúdio e escolha “Já comprei. Acessar”. Informe e-mail e número do pedido e confirme o código enviado ao e-mail da compra. Verifique a caixa de spam. A confirmação pode depender do processamento do pagamento; pagamento pendente não libera premium. Se o problema continuar, fale com o suporte.</p>
<h2>Como solicitar reembolso</h2><p>Use o contato acima ou as instruções no comprovante da Cakto. O pedido será tratado conforme as condições da compra e os direitos aplicáveis ao consumidor. Após a confirmação do reembolso, a licença correspondente é revogada.</p>
<h2>Renderização e arquivos</h2><p>Um preview que falha ou é cancelado não usa sua franquia. Em caso de fila cheia, aguarde e tente novamente. Projetos são temporários, com retenção de até {retention} sem atualização, e podem ser perdidos em reinícios com disco efêmero. Salve o XML premium para continuar o trabalho posteriormente.</p>""")
    }

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def home():
        return (STATIC / "index.html").read_text().replace("https://headbop-ai.onrender.com", html.escape(origin, quote=True))

    @app.get("/robots.txt", include_in_schema=False)
    def robots():
        return Response(f"User-agent: *\nAllow: /\nDisallow: /api/\nDisallow: /openapi.json\nDisallow: /admin\nSitemap: {origin}/sitemap.xml\n", media_type="text/plain")

    @app.get("/sitemap.xml", include_in_schema=False)
    def sitemap():
        urls = "".join(f"<url><loc>{html.escape(origin + path)}</loc></url>" for path in ("/", "/terms", "/privacy", "/support"))
        return Response(f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>', media_type="application/xml")

    def page(route):
        title, body = content[route]
        return HTMLResponse(f'''<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{title} — Headbop</title><meta name="description" content="{title} do Headbop. Informações de acesso, arquivos e atendimento."><link rel="canonical" href="{html.escape(origin)}/{route}"><link rel="icon" href="/static/favicon.svg"><link rel="stylesheet" href="/static/style.css"><link rel="stylesheet" href="/static/product.css"><link rel="stylesheet" href="/static/redesign.css"><script src="/static/analytics.js" defer></script></head><body><main class="legal-page"><a href="/">← Headbop</a><h1>{title}</h1><p>Atualizado em 5 de dezembro de 2026.</p>{body}<nav class="legal-links"><a href="/terms">Termos</a><a href="/privacy">Privacidade</a><a href="/support">Suporte</a></nav></main></body></html>''')

    for route in content:
        # Defaults must not become an overridable public query parameter.
        def make_endpoint(selected):
            def public_page():
                return page(selected)
            return public_page
        app.add_api_route("/" + route, make_endpoint(route), include_in_schema=False)
