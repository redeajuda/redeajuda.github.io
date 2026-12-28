#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Gera o site de vaquinhas a partir de dados/campanhas.json.

Uso, dentro desta pasta:   python gerar.py      (no Linux: python3 gerar.py)
  --sem-imagens       não refaz as imagens dos anúncios (mais rápido)
  --so-previa         das imagens, faz só a da prévia do link (é o que o GitHub usa para publicar)
  --refazer-imagens   refaz todas as imagens dos anúncios, mesmo sem mudança
  --confirmar-pix     marca como conferidas as chaves PIX e a conta do PIX automático novas ou
                      trocadas (só depois de testar cada uma: veja o LEIA-ME)

Cria:
  publicar/             o site pronto para ir ao ar. SÓ esta pasta sobe para a hospedagem:
                        index.html, privacidade.html, 404.html, c/<id>/index.html,
                        o painel do cliente (PASTA_DO_PAINEL), assets/, img/ (fotos sem os
                        dados escondidos), doacoes.json (as vaquinhas abertas para o PIX automático: o servidor
                        de pagamentos lê), _headers (cabeçalhos de segurança), robots.txt, sitemap.xml e
                        .well-known/security.txt
  anuncios/             kit de anúncios da Meta (só para você): anuncios/index.html, e em
                        anuncios/<id>/ as imagens de cada formato e os textos

As pastas publicar/ e anuncios/ são refeitas pelo gerador: não guarde nada seu dentro delas.
Fotos ficam em img/ (por exemplo img/<id>/capa.jpg).
As imagens dos anúncios precisam do Node.js e do Edge ou do Chrome (ferramentas/criativos.mjs).
A segurança do site está explicada em SEGURANCA.txt.
"""
import datetime
import hashlib
import html
import json
import math
import os
import pathlib
import re
import shutil
import subprocess
import sys
import urllib.parse

from ferramentas import baixar_dependencias, chaves_pix, limpar_imagens

RAIZ = pathlib.Path(__file__).resolve().parent
DADOS = RAIZ / "dados" / "campanhas.json"
TRAVA_PIX = RAIZ / "dados" / "chaves-pix-conferidas.json"
PASTA_PUBLICAR = RAIZ / "publicar"
PASTA_ANUNCIOS = RAIZ / "anuncios"
# Onde fica o painel do cliente. Nenhuma página do site leva até ele: só abre para quem tem este endereço. Isso evita
# curiosos, mas não é a proteção, porque o repositório é público. O que protege é a chave do GitHub: sem ela, o painel
# não mostra nem muda nada.
PASTA_DO_PAINEL = "painel-3x7rpr"
VERSOES_ANUNCIOS = PASTA_ANUNCIOS / ".versoes.json"
RENDERIZADOR = RAIZ / "ferramentas" / "criativos.mjs"
VERSAO_RENDERIZADOR = "1"
# formato, largura, altura, nome, onde usar
FORMATOS = [
    ("feed", 1080, 1350, "Feed 4:5", "Feed do Facebook e do Instagram"),
    ("quadrado", 1080, 1080, "Quadrado 1:1", "Feed, Marketplace e coluna da direita"),
    ("stories", 1080, 1920, "Stories e Reels 9:16", "Stories e Reels"),
    ("link", 1200, 630, "Link 1,91:1", "Prévia do link no Facebook e no WhatsApp"),
]
LINK_MAX_KB = 280      # acima de ~300 KB o WhatsApp não mostra a foto da prévia
TITULO_MAX = 40        # título do anúncio: a Meta corta o que passar disso
DESCRICAO_MAX = 30
# Tudo o que o site carrega vem dele mesmo (ferramentas/baixar_dependencias.py trouxe as
# letras e a biblioteca do QR code). Nada do Google Fonts nem de CDN.
ASSETS_PUBLICOS = ["assets/estilo.css", "assets/site.js", "assets/qrcode.js", "assets/painel.css",
                   "assets/painel.js", "assets/fontes/fontes.css",
                   "assets/fontes/fraunces-latin.woff2", "assets/fontes/fraunces-latin-ext.woff2",
                   "assets/fontes/inter-latin.woff2", "assets/fontes/inter-latin-ext.woff2",
                   "assets/fontes/OFL-fraunces.txt", "assets/fontes/OFL-inter.txt"]
FONTES_PRINCIPAIS = ["assets/fontes/fraunces-latin.woff2", "assets/fontes/inter-latin.woff2"]
QR_JS = "assets/qrcode.js"
# Recursos do navegador que o site não usa ficam desligados (copiar e compartilhar continuam).
PERMISSOES = ("accelerometer=(), autoplay=(), camera=(), display-capture=(), encrypted-media=(), "
              "fullscreen=(), geolocation=(), gyroscope=(), hid=(), idle-detection=(), magnetometer=(), "
              "microphone=(), midi=(), payment=(), picture-in-picture=(), publickey-credentials-get=(), "
              "screen-wake-lock=(), serial=(), usb=(), xr-spatial-tracking=()")
# example.com é reservado (RFC 2606): ninguém consegue cadastrar uma chave PIX nele.
DOMINIO_DE_EXEMPLO = "@example.com"
# O servidor do PIX automático (servidor/pagamentos.js) mora na Cloudflare de quem recebe, neste tipo de endereço.
SERVIDOR = re.compile(r"https://[a-z0-9-]{1,63}\.[a-z0-9-]{1,63}\.workers\.dev")
SELO_PIX = re.compile(r"[0-9a-f]{32}")
SELOS_MAX = 5
ID_MAX = 51           # o id entra no nome que a doação leva no Mercado Pago, que tem limite
MINIMO_PADRAO = 20
VALORES_PADRAO = [20, 30, 50, 100, 150, 200]
CHAMADA_PADRAO = "Ajude *quem precisa* com uma doação."
# O Instagram não aceita hífen no nome do perfil: ninguém consegue criar este.
PERFIL_DE_EXEMPLO = "seu-perfil"
FOTO_PESADA_KB = 450
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
         "agosto", "setembro", "outubro", "novembro", "dezembro"]

avisos = []
erros = []
VERSAO = {}
IMAGENS = {}       # caminho em img/ -> bytes já sem os dados escondidos (preenchido na conferência)
LIMPEZA = {}       # caminho em img/ -> o que foi tirado dele
FORMAS = {"pix"}   # como as vaquinhas abertas recebem (main() acerta antes de montar as páginas)

# Ícones em traço (24x24), desenhados no estilo da coleção Lucide.
ICONES = {
    "coracao": '<path d="M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z"/>',
    "escudo": '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="m9 12 2 2 4-4"/>',
    "extrato": '<path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><path d="m9 11 3 3L22 4"/>',
    "copiar": '<rect width="14" height="14" x="8" y="8" rx="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/>',
    "compartilhar": '<circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><path d="m8.59 13.51 6.83 3.98"/><path d="m15.41 6.51-6.82 3.98"/>',
    "voltar": '<path d="m12 19-7-7 7-7"/><path d="M19 12H5"/>',
    "seguir": '<path d="M5 12h14"/><path d="m12 5 7 7-7 7"/>',
    "relogio": '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',
    "pessoas": '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
    "qr": '<rect width="5" height="5" x="3" y="3" rx="1"/><rect width="5" height="5" x="16" y="3" rx="1"/><rect width="5" height="5" x="3" y="16" rx="1"/><path d="M21 16h-3a2 2 0 0 0-2 2v3"/><path d="M21 21v.01"/><path d="M12 7v3a2 2 0 0 1-2 2H7"/><path d="M3 12h.01"/><path d="M12 3h.01"/><path d="M12 16v.01"/><path d="M16 12h1"/><path d="M21 12v.01"/><path d="M12 21v-1"/>',
    "facebook": '<path d="M18 2h-3a5 5 0 0 0-5 5v3H7v4h3v8h4v-8h3l1-4h-4V7a1 1 0 0 1 1-1h3z"/>',
    "instagram": '<rect width="20" height="20" x="2" y="2" rx="5" ry="5"/><path d="M16 11.37A4 4 0 1 1 12.63 8 4 4 0 0 1 16 11.37z"/><path d="M17.5 6.5h.01"/>',
    "whatsapp": '<path d="M7.9 20A9 9 0 1 0 4 16.1L2 22Z"/><g transform="translate(7.6 7.4) scale(.4)" stroke-width="3.6"><path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72 12.84 12.84 0 0 0 .7 2.81 2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45 12.84 12.84 0 0 0 2.81.7A2 2 0 0 1 22 16.92z"/></g>',
    "link": '<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>',
    "check": '<path d="M20 6 9 17l-5-5"/>',
    "fechar": '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
    "alvo": '<circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="6"/><circle cx="12" cy="12" r="2"/>',
    "info": '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>',
    "livro": '<path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z"/><path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z"/>',
    "abrir": '<path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><path d="M15 3h6v6"/><path d="M10 14 21 3"/>',
    "cartao": '<rect width="20" height="14" x="2" y="5" rx="2"/><path d="M2 10h20"/>',
    "usuario": '<path d="M18 20a6 6 0 0 0-12 0"/><circle cx="12" cy="10" r="4"/><circle cx="12" cy="12" r="10"/>',
    # Daqui para baixo, só o painel usa.
    "ajuda": '<circle cx="12" cy="12" r="10"/><path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3"/><path d="M12 17h.01"/>',
    "ajustes": '<path d="M4 21v-7"/><path d="M4 10V3"/><path d="M12 21v-9"/><path d="M12 8V3"/><path d="M20 21v-5"/><path d="M20 12V3"/><path d="M2 14h4"/><path d="M10 8h4"/><path d="M18 16h4"/>',
    "alerta": '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z"/><path d="M12 9v4"/><path d="M12 17h.01"/>',
    "cadeado": '<rect width="18" height="11" x="3" y="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
    "camera": '<path d="M14.5 4h-5L7 7H4a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3l-2.5-3z"/><circle cx="12" cy="13" r="3"/>',
    "chave": '<circle cx="7.5" cy="15.5" r="5.5"/><path d="m21 2-9.6 9.6"/><path d="m15.5 7.5 3 3L22 7l-3-3"/>',
    "estrela": '<path d="m12 2 3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01L12 2z"/>',
    "historico": '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/><path d="M12 7v5l4 2"/>',
    "lapis": '<path d="M12 20h9"/><path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4Z"/>',
    "lixeira": '<path d="M3 6h18"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6"/><path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>',
    "mais": '<path d="M5 12h14"/><path d="M12 5v14"/>',
    "olho": '<path d="M2 12s3-7 10-7 10 7 10 7-3 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/>',
    "opcoes": '<circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/><circle cx="5" cy="12" r="1"/>',
}


# ---------------------------------------------------------------- ajudantes

def e(texto):
    return html.escape(str(texto), quote=True)


def icone(nome, classe=""):
    extra = f" {classe}" if classe else ""
    return (f'<svg class="icone{extra}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" '
            f'focusable="false">{ICONES[nome]}</svg>')


def caixa_icone(nome, classe=""):
    extra = f" {classe}" if classe else ""
    return f'<span class="icone-caixa{extra}">{icone(nome)}</span>'


def numero_br(valor, casas=2):
    s = f"{float(valor or 0):,.{casas}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def reais(valor):
    return "R$ " + numero_br(valor)


def reais_curto(valor):
    v = float(valor or 0)
    return "R$ " + (numero_br(v, 0) if v == int(v) else numero_br(v))


def colar_valores(corpo):
    """Cola o R$ no número, para a linha não quebrar entre os dois. Só no texto, nunca nos atributos."""
    return re.sub(r">[^<>]+<", lambda m: re.sub(r"R\$ (?=\d)", "R$\u00a0", m.group(0)), corpo)


def plural(n, singular, plural_):
    return singular if n == 1 else plural_


def hoje():
    """O dia de hoje. No GitHub vale o dia da mudança (SOURCE_DATE_EPOCH, a variável padrão para isso): gerar de
    novo a mesma versão dá os mesmos arquivos, e o monitor consegue comparar."""
    momento = os.environ.get("SOURCE_DATE_EPOCH", "")
    if momento.isdigit():
        return datetime.datetime.fromtimestamp(int(momento), datetime.timezone.utc).date()
    return datetime.date.today()


def ler_data(iso):
    if not iso:
        return None
    try:
        return datetime.date.fromisoformat(str(iso))
    except ValueError:
        avisos.append(f"Data inválida: {iso!r}. Use o formato AAAA-MM-DD.")
        return None


def data_br(iso):
    d = ler_data(iso)
    return d.strftime("%d/%m/%Y") if d else e(iso or "")


def data_extenso(iso):
    d = ler_data(iso)
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}" if d else e(iso or "")


def porcentagem(c):
    meta = float(c.get("meta") or 0)
    if meta <= 0:
        return 0.0
    return max(0.0, arrecadado(c) / meta * 100)


def arrecadado(c):
    """Tudo o que a vaquinha já recebeu: o que foi anotado à mão e o que o PIX automático tinha somado na última
    publicação. Com a página aberta, o site.js troca esse número pelo do momento."""
    return float(c.get("arrecadado") or 0) + float((c.get("mercadopago") or {}).get("valor") or 0)


def doacoes_de(c):
    return int(c.get("doacoes") or 0) + int((c.get("mercadopago") or {}).get("doacoes") or 0)


def pct_texto(p):
    s = f"{p:.1f}"
    if s.endswith(".0"):
        s = s[:-2]
    return s.replace(".", ",") + "%"


def eh_externo(src):
    return bool(re.match(r"^(https?:)?//", src or ""))


def caminho(src, prefixo):
    if not src:
        return ""
    return src if eh_externo(src) else prefixo + src.lstrip("/")


def sem_embaralhar(texto):
    """A Cloudflare troca e-mails por "[email protected]", e a chave PIX pode ser um e-mail.
    Esta marca diz para não mexer (o cabeçalho no-transform em cabecalhos_http também)."""
    return f"<!--email_off-->{texto}<!--/email_off-->"


def endereco_absoluto(site, relativo):
    oficial = endereco_oficial(site)
    return oficial + relativo.lstrip("/") if oficial and relativo else ""


def endereco_oficial(site):
    """https://dominio/ (com a pasta, se houver), ou "" se o site ainda não tem endereço."""
    url = (site.get("url") or "").strip()
    if not url:
        return ""
    partes = urllib.parse.urlsplit(url)
    caminho_url = partes.path if partes.path.endswith("/") else partes.path + "/"
    return f"https://{(partes.hostname or '').lower()}{caminho_url}"


def dominio(site):
    """Só o nome do site, como aparece na barra do navegador (sem https://)."""
    oficial = endereco_oficial(site)
    return oficial[len("https://"):].rstrip("/") if oficial else ""


def base_do_site(site):
    """Pasta do site no domínio ("/" quase sempre). Usada pela página 404."""
    oficial = endereco_oficial(site)
    return urllib.parse.urlsplit(oficial).path if oficial else "/"


def repositorio(site):
    """conta/repositório do GitHub onde o site mora, ou "" se ainda não dá para saber. Com domínio próprio,
    vem de site.repositorio; no endereço gratuito, sai do próprio endereço."""
    if (site.get("repositorio") or "").strip():
        return site["repositorio"].strip()
    nome = dominio(site).partition("/")[0]
    if not nome.endswith(".github.io"):
        return ""
    return f"{nome[:-len('.github.io')]}/{base_do_site(site).strip('/') or nome}"


def com_destaque(texto):
    """Escapa o texto e transforma *trecho* em destaque."""
    return re.sub(r"\*(.+?)\*", r"<em>\1</em>", e(texto))


def valor_minimo(site):
    try:
        v = float(site.get("doacao_minima", MINIMO_PADRAO))
    except (TypeError, ValueError):
        v = MINIMO_PADRAO
    return max(1.0, v)


def valores_sugeridos(site):
    minimo = valor_minimo(site)
    valores = site.get("valores_sugeridos") or VALORES_PADRAO
    limpos = sorted({float(v) for v in valores
                     if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= minimo})
    return limpos or [minimo]


def esta_aberta(c):
    return c.get("status", "aberta") == "aberta"


def automatica(c):
    """Recebe pelo PIX automático, que o servidor de pagamentos cria e confirma no Mercado Pago?"""
    return (c.get("mercadopago") or {}).get("ligado") is True


def tem_chave(c):
    """Tem uma chave PIX comum? Numa vaquinha com PIX automático ela é a reserva, para quando ele falhar."""
    return bool((c.get("pix") or {}).get("chave"))


def servidor(site):
    """Endereço do servidor de pagamentos, ou "" se o PIX automático ainda não foi ligado no painel."""
    return ((site.get("pagamentos") or {}).get("servidor") or "").strip().rstrip("/")


def selos_pix(site):
    """As chaves PIX que podem receber pelo PIX automático, conferidas no teste do painel. Cada selo é a impressão digital
    de uma chave (seloDoCodigo, no assets/site.js). O site não mostra PIX para nenhuma outra, nem que o servidor de
    pagamentos seja invadido. Lista vazia: o destino não está travado."""
    return list((site.get("pagamentos") or {}).get("selos_pix") or [])


def formas_do_site(site, campanhas):
    """Para os textos que falam do site inteiro: "auto" (PIX automático), "pix" (chave comum) ou os dois. Sem
    vaquinha aberta, vale o que as próximas vão usar."""
    abertas = {"auto" if automatica(c) else "pix" for c in campanhas if esta_aberta(c)}
    return abertas or {"auto" if servidor(site) else "pix"}


def por_forma(automatico, comum, os_dois):
    """Escolhe o texto do site inteiro conforme o jeito como as vaquinhas abertas recebem."""
    return os_dois if len(FORMAS) > 1 else automatico if "auto" in FORMAS else comum


def pedido_de_doacao(site):
    """O pedido que vai na imagem do anúncio e na prévia do link."""
    return f"Doe pelo PIX a partir de {reais_curto(valor_minimo(site))}"


def perfil_instagram(site):
    """Nome do perfil, sem @. Vazio se o site não usa o Instagram."""
    return (site.get("instagram") or "").strip().lstrip("@")


def contatos(site):
    """O Instagram vem primeiro: é lá que ficam as novidades e os comprovantes."""
    lista = []
    insta = perfil_instagram(site)
    if insta:
        # O perfil de exemplo aparece sem link, só para mostrar o lugar dele.
        lista.append({"rotulo": f"@{insta}", "icone": "instagram", "classe": "social-instagram",
                      "url": "" if insta == PERFIL_DE_EXEMPLO else f"https://instagram.com/{insta}"})
    zap = re.sub(r"\D", "", site.get("whatsapp") or "")
    if zap:
        lista.append({"rotulo": "WhatsApp", "url": f"https://wa.me/{zap}",
                      "icone": "whatsapp", "classe": "social-whatsapp"})
    face = (site.get("facebook") or "").strip()
    if face:
        lista.append({"rotulo": "Facebook", "url": face,
                      "icone": "facebook", "classe": "social-facebook"})
    return lista


def elo(contato, conteudo="", classe=""):
    """Link para um contato. O perfil de exemplo não tem endereço: vira só texto."""
    conteudo = conteudo or e(contato["rotulo"])
    atributo = f' class="{classe}"' if classe else ""
    if not contato["url"]:
        return f"<span{atributo}>{conteudo}</span>"
    return f'<a{atributo} href="{e(contato["url"])}" target="_blank" rel="noopener">{conteudo}</a>'


def convite_contato(site, de_qual="de cada vaquinha", encerrada=False):
    """Título e texto da parte que leva para o Instagram (ou para os outros contatos)."""
    if not perfil_instagram(site):
        return "Fale com a gente", "Ficou com alguma dúvida? É só chamar."
    if encerrada:
        return "Veja no Instagram como foi", f"As fotos e os comprovantes {de_qual} estão no nosso perfil."
    return ("Acompanhe pelo Instagram",
            f"As novidades e os comprovantes {de_qual} são publicados no nosso perfil. "
            "Ficou com alguma dúvida? É só chamar por lá.")


def classe_largura(p):
    """Largura em classe do CSS (w-0 a w-100): a política de segurança não deixa usar style=."""
    if p <= 0:
        return "w-0"
    return f"w-{min(100, max(1, round(p)))}"


def barra(p, grande=False):
    largura = min(p, 100)
    classe = "barra barra-grande" if grande else "barra"
    return (f'<div class="{classe}" role="progressbar" aria-label="Parte da meta já arrecadada" '
            f'aria-valuemin="0" aria-valuemax="100" aria-valuenow="{largura:.0f}">'
            f'<span class="{classe_largura(largura)}"></span></div>')


def texto_doacoes(n):
    return f"{numero_br(n, 0)} {plural(n, 'doação', 'doações')}"


def centavos(valor):
    return round(float(valor or 0) * 100)


def ao_vivo(c):
    """Marcas para o site.js pôr o total do momento, só nas vaquinhas abertas com PIX automático: o que foi anotado à mão
    e o que o PIX automático tinha somado na última publicação (centavos e doações). Dentro do bloco, cada número tem um
    data-n (veja mostrarTotal, no site.js)."""
    if not (automatica(c) and esta_aberta(c)):
        return ""
    somado = c["mercadopago"]
    return (f' data-total-de="{e(c["id"])}" data-meta="{centavos(c.get("meta"))}"'
            f' data-por-fora="{centavos(c.get("arrecadado"))} {int(c.get("doacoes") or 0)}"'
            f' data-somado="{centavos(somado.get("valor"))} {int(somado.get("doacoes") or 0)}"')


def botoes_contato(site):
    itens = "".join(elo(c, f'{icone(c["icone"])}<span>{e(c["rotulo"])}</span>', f'botao-social {c["classe"]}')
                    for c in contatos(site))
    return f'<div class="contatos-botoes">{itens}</div>' if itens else ""


def botoes_compartilhar():
    return f"""<div class="compartilhar">
      <a class="botao-social social-whatsapp" data-share="whatsapp" href="#" target="_blank" rel="noopener">{icone('whatsapp')}<span>WhatsApp</span></a>
      <a class="botao-social social-facebook" data-share="facebook" href="#" target="_blank" rel="noopener">{icone('facebook')}<span>Facebook</span></a>
      <button type="button" class="botao-social" data-share="copiar">{icone('link')}<span>Copiar link</span></button>
      <button type="button" class="botao-social" data-share="nativo" hidden>{icone('compartilhar')}<span>Mais</span></button>
    </div>"""


# ---------------------------------------------------------------- moldura

def tem_pixel(site):
    return bool((site.get("meta_pixel") or "").strip())


def politica(site, *, cabecalho=False, do_painel=False, com_servidor=False):
    """Política de segurança de conteúdo (CSP): o navegador só roda e só carrega o que vem do
    próprio site. Com o Pixel da Meta configurado, libera também os endereços da Meta.
    Só a página com PIX automático pode falar com o servidor de pagamentos, e com nenhum outro.
    O painel nunca carrega nada da Meta: conversa com o GitHub e com o servidor de pagamentos (de qualquer conta da
    Cloudflare, porque é nele que o endereço é testado antes de valer) e mostra a foto que está sendo escolhida.
    Trusted Types: nenhum script consegue enfiar HTML ou código na página por texto."""
    pixel = tem_pixel(site) and not do_painel
    meta_js = " https://connect.facebook.net" if pixel else ""
    meta_img = " https://www.facebook.com" if pixel else ""
    partes = [
        "default-src 'none'",
        f"script-src 'self'{meta_js}",
        "style-src 'self'",
        f"img-src 'self'{meta_img}{' blob:' * do_painel}",
        "font-src 'self'",
    ]
    conversa = ["https://api.github.com", "https://*.workers.dev"] if do_painel else [servidor(site)] * com_servidor
    if pixel:
        conversa += ["https://www.facebook.com", "https://connect.facebook.net"]
    if conversa:
        partes.append(f"connect-src {' '.join(conversa)}")
    partes += [
        "base-uri 'none'",
        "form-action 'none'",
        "object-src 'none'",
        "require-trusted-types-for 'script'",
        "trusted-types " + ("default" if pixel else "'none'"),
    ]
    if cabecalho:
        # Só vale como cabeçalho HTTP (na meta-tag o navegador ignora): ninguém põe o site num iframe.
        partes.append("frame-ancestors 'none'")
    return "; ".join(partes)


def pagina(*, site, titulo, descricao, prefixo, corpo, url="", imagem="", imagem_alt="",
           imagem_tamanho=None, extra_head="", classe="", indexar=True, com_servidor=False):
    og = []
    if url:
        og.append(f'<link rel="canonical" href="{e(url)}">')
        og.append(f'<meta property="og:url" content="{e(url)}">')
    if imagem:
        og.append(f'<meta property="og:image" content="{e(imagem)}">')
        if imagem.startswith("https://"):
            og.append(f'<meta property="og:image:secure_url" content="{e(imagem)}">')
        if imagem_tamanho:
            og.append('<meta property="og:image:type" content="image/jpeg">')
            og.append(f'<meta property="og:image:width" content="{imagem_tamanho[0]}">')
            og.append(f'<meta property="og:image:height" content="{imagem_tamanho[1]}">')
        if imagem_alt:
            og.append(f'<meta property="og:image:alt" content="{e(imagem_alt)}">')
        og.append('<meta name="twitter:card" content="summary_large_image">')
    pixel = (site.get("meta_pixel") or "").strip()
    if pixel:
        # O site.js só liga o Pixel depois que a pessoa aceita (LGPD).
        og.append(f'<meta name="pixel-meta" content="{e(pixel)}" data-privacidade="{prefixo}privacidade.html">')
    oficial = endereco_oficial(site)
    if oficial:
        # O site.js compara com o endereço aberto: numa cópia, esconde o PIX e avisa.
        og.append(f'<meta name="endereco-oficial" content="{e(oficial)}">')
    if com_servidor:
        # O site.js pede a ele o PIX de cada doação e o total do momento.
        travado = f' data-selos-pix="{e(" ".join(selos_pix(site)))}"' if selos_pix(site) else ""
        og.append(f'<meta name="servidor-de-pagamentos" content="{e(servidor(site))}"{travado}>')
    if not indexar:
        og.append('<meta name="robots" content="noindex">')
    og_html = "\n".join(og)
    v_css = VERSAO.get("css", "1")
    v_js = VERSAO.get("js", "1")
    v_fontes = VERSAO.get("fontes", "1")
    preload = "\n".join(f'<link rel="preload" href="{prefixo}{f}" as="font" type="font/woff2" crossorigin>'
                        for f in FONTES_PRINCIPAIS)
    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{politica(site, com_servidor=com_servidor)}">
<meta name="referrer" content="strict-origin-when-cross-origin">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{e(titulo)}</title>
<meta name="description" content="{e(descricao)}">
<meta name="color-scheme" content="light">
<meta name="theme-color" content="#fbf8f3">
<meta property="og:type" content="website">
<meta property="og:locale" content="pt_BR">
<meta property="og:site_name" content="{e(site['nome'])}">
<meta property="og:title" content="{e(titulo)}">
<meta property="og:description" content="{e(descricao)}">
{og_html}
<link rel="icon" href="{prefixo}img/icone.svg" type="image/svg+xml">
{preload}
<link rel="stylesheet" href="{prefixo}assets/fontes/fontes.css?v={v_fontes}">
<link rel="stylesheet" href="{prefixo}assets/estilo.css?v={v_css}">
{extra_head}
</head>
<body class="{classe}">
<a class="pular" href="#conteudo">Pular para o conteúdo</a>
{colar_valores(corpo)}
<script src="{prefixo}assets/site.js?v={v_js}" defer></script>
</body>
</html>
"""


def menu(site, prefixo):
    """As partes da página inicial, no topo e no rodapé."""
    partes = [("campanhas", "Campanhas")]
    if contatos(site):
        partes.append(("acompanhe", "Instagram" if perfil_instagram(site) else "Contato"))
    return "\n      ".join(f'<a href="{prefixo}index.html#{parte}">{nome}</a>' for parte, nome in partes)


def topo(site, prefixo, cta):
    return f"""<header class="topo">
  <div class="topo-dentro">
    <a class="marca" href="{prefixo}index.html"><img src="{prefixo}img/icone.svg" alt="" width="36" height="36"><span>{e(site['nome'])}</span></a>
    <nav class="topo-nav" aria-label="Principal">
      {menu(site, prefixo)}
    </nav>
    {cta}
  </div>
</header>"""


def rodape(site, prefixo):
    ano = hoje().year
    itens = "".join(elo(c, f'{icone(c["icone"])}<span>{e(c["rotulo"])}</span>') for c in contatos(site))
    fale = f"""<div class="rodape-col">
      <p class="rodape-titulo">Fale com a gente</p>
      {itens}
    </div>""" if itens else ""
    frase = "Vaquinhas solidárias com doação por PIX."
    if perfil_instagram(site):
        frase += " As novidades e os comprovantes são publicados no Instagram."
    permissao = ""
    if (site.get("meta_pixel") or "").strip():
        permissao = f'<a href="{prefixo}privacidade.html#pixel" data-rever-pixel>Permissão de medição</a>'
    endereco = (f"Endereço oficial: <strong>{e(dominio(site))}</strong>. " if dominio(site) else "")
    confira = "Antes de confirmar um PIX, confira no app do banco se o nome do recebedor é o mesmo da página."
    return f"""<footer class="rodape">
  <div class="rodape-dentro">
    <div class="rodape-marca">
      <a class="marca marca-clara" href="{prefixo}index.html"><img src="{prefixo}img/icone.svg" alt="" width="36" height="36"><span>{e(site['nome'])}</span></a>
      <p>{frase}</p>
    </div>
    <nav class="rodape-col" aria-label="Links do rodapé">
      <p class="rodape-titulo">Navegue</p>
      {menu(site, prefixo)}
      <a href="{prefixo}privacidade.html">Privacidade</a>
      {permissao}
    </nav>
    {fale}
  </div>
  <div class="rodape-base">
    <div class="rodape-base-dentro">
      <p>© {ano} {e(site['nome'])}</p>
      <p>{endereco}{confira}</p>
    </div>
  </div>
</footer>"""


# ---------------------------------------------------------------- pedaços das campanhas

def selos(c, com_categoria=False):
    itens = []
    if com_categoria and c.get("categoria"):
        itens.append(f'<span class="selo selo-categoria">{e(c["categoria"])}</span>')
    if c.get("exemplo"):
        itens.append('<span class="selo selo-exemplo">Exemplo</span>')
    if c.get("status") == "encerrada":
        itens.append(f'<span class="selo selo-encerrada">{icone("check")}Concluída</span>')
    juntos = "".join(itens)
    return f'<div class="selos">{juntos}</div>' if itens else ""


def quantas_doacoes(c):
    """O número de doações some quando ainda não há nenhuma. Na vaquinha ao vivo ele fica escondido, à espera."""
    n = doacoes_de(c)
    if not n and not ao_vivo(c):
        return ""
    return f'<span data-n="doacoes"{"" if n else " hidden"}>{texto_doacoes(n)}</span>'


def progresso(c, compacto=False):
    p = porcentagem(c)
    classe = "progresso progresso-compacto" if compacto else "progresso"
    return f"""<div class="{classe}"{ao_vivo(c)}>
      <p class="progresso-valores"><strong data-n="valor">{reais(arrecadado(c))}</strong><span>de {reais(c.get('meta'))}</span></p>
      {barra(p)}
      <p class="progresso-rodape"><span><strong data-n="parte">{pct_texto(p)}</strong> da meta</span>{quantas_doacoes(c)}</p>
    </div>"""


def destaque(c, prefixo):
    link = f"{prefixo}c/{c['id']}/index.html"
    foto = e(caminho(c.get("capa"), prefixo))
    return f"""<article class="destaque">
      <a class="destaque-foto" href="{link}" tabindex="-1" aria-hidden="true"><img src="{foto}" alt="" width="1200" height="675">{selos(c)}</a>
      <div class="destaque-texto">
        <span class="categoria">{e(c.get('categoria', ''))}</span>
        <h3><a href="{link}">{e(c['titulo'])}</a></h3>
        <p class="destaque-resumo">{e(c['resumo'])}</p>
        {progresso(c)}
        <div class="destaque-acoes">
          <a class="botao botao-cheio botao-grande" href="{link}#doar">{icone('coracao')}<span>Doar agora</span></a>
          <a class="botao botao-fantasma botao-grande" href="{link}"><span>Ler a história</span>{icone('seguir')}</a>
        </div>
      </div>
    </article>"""


def cartao(c, prefixo):
    link = f"{prefixo}c/{c['id']}/index.html"
    foto = e(caminho(c.get("capa"), prefixo))
    mais = "Ver como foi" if c.get("status") == "encerrada" else "Ver campanha"
    return f"""<article class="cartao">
      <div class="cartao-foto"><img src="{foto}" alt="" width="1200" height="675" loading="lazy">{selos(c, com_categoria=True)}</div>
      <div class="cartao-corpo">
        <h3><a href="{link}">{e(c['titulo'])}</a></h3>
        <p class="cartao-resumo">{e(c['resumo'])}</p>
        {progresso(c, compacto=True)}
        <span class="cartao-mais">{mais}{icone('seguir')}</span>
      </div>
    </article>"""


# ---------------------------------------------------------------- página inicial

def pagina_inicial(site, campanhas):
    prefixo = ""
    abertas = [c for c in campanhas if esta_aberta(c)]
    encerradas = [c for c in campanhas if c.get("status") == "encerrada"]
    vivas = [c for c in abertas if automatica(c)]

    total = sum(arrecadado(c) for c in campanhas)
    doacoes = sum(doacoes_de(c) for c in campanhas)
    numeros = []

    def numero(valor, rotulo, nome="", escondido=False):
        marcas = f' data-n="{nome}"' * bool(nome and vivas) + " hidden" * escondido
        numeros.append(f"<div{marcas}><dt>{e(rotulo)}</dt><dd>{valor}</dd></div>")

    if total > 0 or vivas:
        numero("R$ " + numero_br(math.floor(total), 0), "arrecadados até hoje", "soma", total <= 0)
    if doacoes > 0 or vivas:
        numero(numero_br(doacoes, 0), plural(doacoes, "doação recebida", "doações recebidas"), "soma-doacoes", doacoes <= 0)
    if abertas:
        numero(len(abertas), plural(len(abertas), "campanha aberta", "campanhas abertas"))
    if encerradas:
        numero(len(encerradas), plural(len(encerradas), "campanha concluída", "campanhas concluídas"))
    # O site.js soma aqui o que cada vaquinha com PIX automático tem agora. O resto (as outras e o que foi anotado à mão)
    # já vai pronto.
    resto = centavos(total) - sum(centavos(c["mercadopago"].get("valor")) for c in vivas)
    doacoes_do_resto = doacoes - sum(int(c["mercadopago"].get("doacoes") or 0) for c in vivas)
    vivo = f' data-somar data-por-fora="{resto} {doacoes_do_resto}"' if vivas else ""
    numeros_html = f'<dl class="numeros"{vivo}>{"".join(numeros)}</dl>' if numeros else ""

    insta = perfil_instagram(site)
    if abertas:
        titulo_abertas = "Quem você pode ajudar agora"
        bloco_abertas = destaque(abertas[0], prefixo)
        if len(abertas) > 1:
            outras = "".join(cartao(c, prefixo) for c in abertas[1:])
            bloco_abertas += f"""
    <h3 class="subtitulo-secao">Outras campanhas abertas</h3>
    <div class="grade">{outras}</div>"""
    else:
        titulo_abertas = "A próxima vaquinha aparece aqui"
        enquanto = ""
        if encerradas:
            enquanto = " Enquanto isso, veja como foram as campanhas concluídas."
        elif insta:
            enquanto = f" Quer saber quando abrir? Acompanhe o nosso Instagram, {elo(contatos(site)[0])}."
        bloco_abertas = f"""<div class="vazio-cartao">
      {caixa_icone('coracao')}
      <p><strong>Nenhuma campanha aberta no momento.</strong>{enquanto}</p>
    </div>"""

    bloco_encerradas = ""
    if encerradas:
        lista = "".join(cartao(c, prefixo) for c in encerradas)
        bloco_encerradas = f"""<section class="secao" id="concluidas" aria-labelledby="t-concluidas">
    <div class="secao-topo">
      <p class="sobretitulo">Campanhas concluídas</p>
      <h2 id="t-concluidas">O que já conseguimos juntos</h2>
    </div>
    <div class="grade">{lista}</div>
  </section>"""

    garantias = [
        ("escudo", "Recebedor identificado", "O nome de quem recebe aparece na hora do PIX e no app do seu banco."),
        por_forma(("extrato", "Total na hora", "Cada doação entra no total assim que o pagamento é confirmado."),
                  ("extrato", "Valores conferidos", "O total vem do extrato da conta, com a data da última conferência."),
                  ("extrato", "Valores conferidos", "Só entram no total as doações que já chegaram à conta.")),
    ]
    bloco_contato = ""
    if insta:
        garantias.append(("instagram", "Comprovantes no Instagram",
                          "O que foi comprado com o dinheiro é publicado no nosso perfil."))
    garantias_html = "".join(
        f"<li>{caixa_icone(ic)}<div><strong>{e(t)}</strong><span>{e(d)}</span></div></li>" for ic, t, d in garantias
    )
    if contatos(site):
        titulo, texto = convite_contato(site)
        bloco_contato = f"""<section class="secao" id="acompanhe" aria-labelledby="t-acompanhe">
    <div class="acompanhe">
      <span class="acompanhe-icone" aria-hidden="true">{icone(contatos(site)[0]['icone'])}</span>
      <div>
        <h2 id="t-acompanhe">{e(titulo)}</h2>
        <p>{e(texto)}</p>
        {botoes_contato(site)}
      </div>
    </div>
  </section>"""

    # Sem vaquinha aberta não há o que pedir: os botões ficam de fora.
    cta, acoes = "", ""
    if abertas:
        cta = (f'<a class="botao botao-cheio botao-pequeno" href="#campanhas" aria-label="Quero ajudar">{icone("coracao")}'
               '<span class="so-largo">Quero ajudar</span><span class="so-estreito">Ajudar</span></a>')
        acoes = f"""
        <div class="hero-acoes">
          <a class="botao botao-cheio botao-grande" href="#campanhas"><span>Ver campanhas</span>{icone('seguir')}</a>
        </div>"""
    corpo = f"""{topo(site, prefixo, cta)}
<main id="conteudo">
  <section class="hero">
    <div class="hero-dentro">
      <div class="hero-texto">
        <p class="etiqueta">{icone('coracao')}<span>Vaquinhas solidárias</span></p>
        <h1>{com_destaque(site.get('chamada') or CHAMADA_PADRAO)}</h1>
        <p class="hero-lead">{e(site['slogan'])}</p>{acoes}
      </div>
      <ul class="garantias" aria-label="Compromissos de cada campanha">{garantias_html}</ul>
    </div>
    {numeros_html}
  </section>

  <section class="secao" id="campanhas" aria-labelledby="t-campanhas">
    <div class="secao-topo">
      <p class="sobretitulo">Campanhas abertas</p>
      <h2 id="t-campanhas">{titulo_abertas}</h2>
    </div>
    {bloco_abertas}
  </section>

  {bloco_encerradas}

  {bloco_contato}
</main>
{rodape(site, prefixo)}"""

    imagem_propria = site.get("imagem_compartilhar") or ""
    if imagem_propria:
        imagem, tamanho = endereco_absoluto(site, imagem_propria), None
    elif imagem_do_anuncio("_site", "link"):
        imagem, tamanho = endereco_absoluto(site, "compartilhar.jpg"), (1200, 630)
    else:
        imagem, tamanho = "", None
    verificacao = (site.get("meta_verificacao") or "").strip()
    extra = f'<meta name="facebook-domain-verification" content="{e(verificacao)}">' if verificacao else ""
    return pagina(
        site=site,
        titulo=f"{site['nome']} · vaquinhas solidárias",
        descricao=site["slogan"],
        prefixo=prefixo,
        corpo=corpo,
        url=endereco_absoluto(site, "/"),
        imagem=imagem,
        imagem_alt=f"{site['nome']}: {re.sub(r'[*]', '', site.get('chamada') or CHAMADA_PADRAO)}",
        imagem_tamanho=tamanho,
        extra_head=extra,
        indexar=not any(c.get("exemplo") for c in campanhas),   # o Google não deve guardar campanha de exemplo
        com_servidor=bool(vivas),
    )


# ---------------------------------------------------------------- página de campanha

def painel(c, site):
    p = porcentagem(c)
    aberta = esta_aberta(c)
    vivo = ao_vivo(c)
    minimo = valor_minimo(site)
    meta = float(c.get("meta") or 0)
    falta = meta - arrecadado(c)
    chegou = falta <= 0.004

    # Na vaquinha ao vivo as duas frases vão na página, e o site.js mostra a certa.
    falta_html = ""
    if aberta and (vivo or not chegou):
        falta_html += (f'<p class="painel-falta" data-n="falta"{" hidden" * chegou}>{icone("alvo")}'
                       f'<span>Faltam <strong>{reais(max(falta, 0))}</strong> para a meta</span></p>')
    if vivo or chegou:
        falta_html += (f'<p class="painel-falta painel-falta-ok" data-n="atingida"{" hidden" * (not chegou)}>{icone("check")}'
                       f'<span><strong>Meta atingida!</strong> Obrigado a todos que ajudaram.</span></p>')

    if aberta:
        topo_painel = ""
        acoes = f"""<a class="botao botao-cheio botao-grande botao-largo" href="#doar" data-abrir-doacao data-cta-principal>{icone('coracao')}<span>Doar com PIX</span></a>
    <p class="painel-minimo">Doações a partir de {reais_curto(minimo)}, pelo app do seu banco</p>"""
        # Sem JavaScript a janela de doação não abre: mostra a chave PIX aqui mesmo, se houver uma.
        if tem_chave(c):
            sem_janela = f"""<p class="rotulo">Chave PIX</p>
    <p><code class="chave-solta">{e(c['pix']['chave'])}</code></p>
    <p class="dica">Doação mínima de {reais(minimo)}. Confira se o banco mostra o nome <strong>{e(c['pix']['titular'])}</strong>.</p>"""
        else:
            sem_janela = '<p class="dica">O JavaScript do seu navegador está desligado. Ligue para poder doar.</p>'
        chave_manual = f"""<noscript><div class="painel-bloco">
    {sem_janela}
  </div></noscript>"""
    else:
        topo_painel = f'<p class="painel-status">{icone("check")}<span>Campanha concluída</span></p>'
        acoes = (elo(contatos(site)[0], f'{icone("instagram")}<span>Ver no Instagram</span>',
                     "botao botao-fantasma botao-largo") if perfil_instagram(site) else "")
        chave_manual = ""

    def conferencia(rotulo, quando, explicacao, marca=""):
        return f'<div{marca}><span class="rotulo">{rotulo}</span><strong>{quando}</strong><p>{explicacao}</p></div>'

    if vivo:
        # O site.js troca a primeira pela segunda quando o servidor responde. Se ele não responder, a página não mente.
        somado_em = c["mercadopago"].get("em") or c.get("atualizado_em")
        conferencias = conferencia("Última conferência", data_br(somado_em), "Total até essa data. O de agora aparece assim que "
                                   "o servidor de pagamentos responder.", ' data-n="antes"')
        conferencias += conferencia("Total automático", "Atualizado na hora", "Cada doação entra aqui assim que o pagamento é "
                                    "confirmado.", ' data-n="agora" hidden')
    else:
        somado = c.get("mercadopago") or {}
        conferencias = conferencia("Última conferência", data_br(max(c.get("atualizado_em") or "", somado.get("em") or "")),
                                   "Soma das doações confirmadas até essa data." if somado.get("valor") else
                                   "Total conferido no extrato da conta.")

    return f"""<div class="painel" id="doar"{vivo}>
  {topo_painel}
  <p class="painel-valor"><strong data-n="valor">{reais(arrecadado(c))}</strong><span>arrecadados</span></p>
  <p class="painel-meta">de {reais(meta)}</p>
  {barra(p, grande=True)}
  <p class="painel-linha"><span><strong data-n="parte">{pct_texto(p)}</strong> da meta</span>{quantas_doacoes(c)}</p>
  {falta_html}
  {acoes}
  <div class="painel-bloco">
    <p class="rotulo">Compartilhe esta campanha</p>
    {botoes_compartilhar()}
  </div>
  <div class="painel-bloco">
    <div class="info-linha">{caixa_icone('relogio')}{conferencias}</div>
  </div>
  {chave_manual}
</div>"""


def secao_gastos(c):
    itens = c.get("uso_do_dinheiro") or []
    if not itens:
        return ""
    total = sum(float(i.get("valor") or 0) for i in itens)
    base = max(total, 0.01)
    linhas = []
    for i in itens:
        v = float(i.get("valor") or 0)
        linhas.append(
            f'<li><div class="gasto-linha"><span>{e(i.get("item", ""))}</span><strong>{reais(v)}</strong></div>'
            f'<div class="gasto-barra"><span class="{classe_largura(v / base * 100)}"></span></div></li>'
        )
    if abs(total - float(c.get("meta") or 0)) > 0.009:
        avisos.append(
            f"Campanha '{c['id']}': os itens de 'uso_do_dinheiro' somam {reais(total)}, "
            f"mas a meta é {reais(c.get('meta'))}."
        )
    juntas = "".join(linhas)
    # É o plano de compras, não os comprovantes (que ficam no Instagram).
    titulo = "O que estava na meta" if c.get("status") == "encerrada" else "O que a meta vai pagar"
    return f"""<section class="bloco" aria-labelledby="t-gastos">
      <h2 id="t-gastos">{caixa_icone('alvo')}{titulo}</h2>
      <ul class="gastos">{juntas}</ul>
      <p class="gastos-total"><span>Total</span><strong>{reais(total)}</strong></p>
    </section>"""


def secao_contato(c, site):
    if not contatos(site):
        return ""
    titulo, texto = convite_contato(site, "desta vaquinha", c.get("status") == "encerrada")
    return f"""<section class="bloco" id="acompanhe" aria-labelledby="t-acompanhe">
      <h2 id="t-acompanhe">{caixa_icone(contatos(site)[0]['icone'])}{e(titulo)}</h2>
      <p>{e(texto)}</p>
      {botoes_contato(site)}
    </section>"""


def recebedor(c, site):
    """O nome que o app do banco mostra para quem doa."""
    return (site["pagamentos"] if automatica(c) else c["pix"])["titular"]


def quem_recebe(c, site):
    """A frase da janela que diz para quem vai o dinheiro."""
    relacao = ((c["mercadopago"] if automatica(c) else c["pix"]).get("relacao") or "").strip().rstrip(".")
    return f"O dinheiro vai para <strong>{e(recebedor(c, site))}</strong>{f', que {e(relacao)}' if relacao else ''}."


RESUMO_DO_VALOR = """<div class="valor-resumo">
        <div><span>Valor da doação</span><strong data-valor-escolhido></strong></div>
        <button type="button" class="link-botao" data-ir="valor">Mudar valor</button>
      </div>"""


def etapa_do_valor(c, site):
    minimo = valor_minimo(site)
    botoes = "".join(
        f'<button type="button" class="valor" data-valor="{v:.2f}"><small>R$</small>'
        f'{numero_br(v, 0 if v == int(v) else 2)}</button>'
        for v in valores_sugeridos(site)
    )
    return f"""<section class="etapa" data-etapa="valor">
      <h2 class="etapa-titulo" tabindex="-1" data-foco>Quanto você quer doar?</h2>
      <div class="opcoes-valor" role="group" aria-label="Valores sugeridos">{botoes}</div>
      <form class="outro" data-outro-valor novalidate>
        <label for="outro-valor">Outro valor</label>
        <div class="outro-linha">
          <div class="input-dinheiro"><span aria-hidden="true">R$</span><input id="outro-valor" name="valor" inputmode="decimal" autocomplete="off" placeholder="0,00" aria-describedby="dica-valor"></div>
          <p class="dica" id="dica-valor" data-dica>Valor mínimo: {reais(minimo)}</p>
          <button type="submit" class="botao botao-cheio">Continuar</button>
        </div>
      </form>
      <p class="dialogo-garantia">{icone('escudo')}<span>{quem_recebe(c, site)}</span></p>
    </section>"""


def codigo_e_qr(titular, nome="copiaecola"):
    """O código para colar e o QR code, com o aviso para conferir o nome. O site.js preenche os dois."""
    return f"""<div class="pix-blocos">
        <div class="copia-bloco">
          <label for="{nome}">PIX copia e cola</label>
          <textarea id="{nome}" readonly rows="4" data-copiaecola></textarea>
          <button type="button" class="botao botao-cheio botao-grande botao-largo" data-copiar="#{nome}" data-copiado="Código copiado! No app do banco, confira se o recebedor é {titular}.">{icone('copiar')}<span>Copiar código PIX</span></button>
        </div>
        <div class="qr-bloco" data-qr-bloco>
          <div class="qr" data-qr role="img" aria-label="QR code do PIX"></div>
          <p class="qr-legenda"><span class="so-toque">Vai pagar por outro celular? Aponte a câmera do app do banco para o QR code.</span><span class="so-mouse">Abra o app do banco no celular e aponte a câmera para o QR code.</span></p>
        </div>
      </div>"""


def confira_e_pague(titular):
    return f"""<div class="confira">{icone('escudo')}<p><strong>Confira antes de confirmar:</strong> o app do banco deve mostrar <strong>{titular}</strong> como recebedor. Se aparecer outro nome, não confirme.</p></div>
      <ol class="como-pagar">
        <li>Abra o app do seu banco na área PIX.</li>
        <li>Escaneie o QR code ou cole o código copiado.</li>
        <li>Confira o nome do recebedor e confirme.</li>
      </ol>"""


def etapas_do_automatico(c, site):
    """O e-mail, que o Mercado Pago exige, e o PIX feito na hora pelo servidor de pagamentos. O agradecimento só aparece
    quando o Mercado Pago confirma que o dinheiro chegou."""
    reserva = ""
    if tem_chave(c):
        reserva = f"""
        <div data-reserva>
          <button type="button" class="botao botao-fantasma botao-largo" data-ir="pix">Doar com o PIX comum</button>
          <p class="dica">Ele vai para <strong>{e(c['pix']['titular'])}</strong> e só demora mais para aparecer no total.</p>
        </div>"""
    return f"""<section class="etapa" data-etapa="email" hidden>
      <h2 class="etapa-titulo" tabindex="-1" data-foco>Qual é o seu e-mail?</h2>
      {RESUMO_DO_VALOR}
      <form class="outro" data-gerar-pix novalidate>
        <label for="email-doador">Seu e-mail</label>
        <input class="campo-email" id="email-doador" name="email" type="email" inputmode="email" autocomplete="email" autocapitalize="none" spellcheck="false" maxlength="128" placeholder="nome@exemplo.com" aria-describedby="dica-email">
        <p class="dica" id="dica-email" data-dica-email>O Mercado Pago pede um e-mail para fazer o PIX. Este site não guarda o seu.</p>
        <button type="submit" class="botao botao-cheio botao-grande botao-largo">{icone('qr')}<span>Gerar o PIX</span></button>
      </form>
      <div class="sem-pix" data-sem-pix hidden>
        <p role="alert" data-sem-pix-motivo></p>{reserva}
      </div>
    </section>

    <section class="etapa" data-etapa="pix-automatico" hidden>
      <h2 class="etapa-titulo" tabindex="-1" data-foco>Pague com PIX</h2>
      {RESUMO_DO_VALOR}
      {codigo_e_qr(e(recebedor(c, site)), "copiaecola-automatico")}
      <div class="esperando" data-esperando><span class="esperando-sinal" aria-hidden="true"></span><p aria-live="polite"><strong data-esperando-titulo>Esperando o pagamento…</strong><span data-esperando-texto>Depois de pagar, volte para esta página: a confirmação aparece sozinha.</span></p></div>
      {confira_e_pague(e(recebedor(c, site)))}
      <button type="button" class="botao botao-fantasma botao-largo etapa-fim" data-ja-paguei>{icone('check')}<span>Já paguei</span></button>
    </section>"""


def etapa_do_pix(c, site):
    """O PIX comum, com a chave da vaquinha: o código é montado no aparelho de quem doa, sem servidor nenhum."""
    pix = c["pix"]
    aviso = ""
    if c.get("exemplo"):
        aviso = (f'<p class="aviso-exemplo">{icone("info")}<span>Campanha de exemplo: este código '
                 'não funciona. Troque pela chave PIX real em dados/campanhas.json.</span></p>')
    titular = e(pix["titular"])
    return f"""<section class="etapa" data-etapa="pix" hidden>
      <h2 class="etapa-titulo" tabindex="-1" data-foco>Pague com PIX</h2>
      {aviso}
      {RESUMO_DO_VALOR}
      {codigo_e_qr(titular)}
      {confira_e_pague(titular)}
      <details class="chave-manual">
        <summary>Prefere digitar a chave PIX?</summary>
        <div class="chave-manual-corpo">
          <div class="chave-linha"><code id="chave-pix">{sem_embaralhar(e(pix.get('chave', '')))}</code><button type="button" class="botao-mini" data-copiar="#chave-pix" data-copiado="Chave copiada! Confira se o banco mostra {titular}.">{icone('copiar')}<span>Copiar</span></button></div>
          <p class="dica">Digite o valor no app do banco (mínimo de {reais(valor_minimo(site))}) e confira se aparece o nome <strong>{titular}</strong>.</p>
        </div>
      </details>
      <button type="button" class="botao botao-fantasma botao-largo etapa-fim" data-ir="obrigado">{icone('check')}<span>Já fiz o PIX</span></button>
    </section>"""


def janela_doacao(c, site):
    onde_ver = (f" As novidades e os comprovantes saem no Instagram {elo(contatos(site)[0])}."
                if perfil_instagram(site) else "")
    contas, etapas, recados = "", [etapa_do_valor(c, site)], ""
    if automatica(c):
        contas += " data-automatico"
        etapas.append(etapas_do_automatico(c, site))
        recados += f"""
      <p data-recado="confirmada" hidden>A sua doação de <strong data-valor-confirmado></strong> foi confirmada e já está no total da página.{onde_ver}</p>"""
    if tem_chave(c):
        pix = c["pix"]
        contas += f' data-chave="{e(pix["chave"])}" data-titular="{e(pix["titular"])}" data-cidade="{e(pix["cidade"])}"'
        etapas.append(etapa_do_pix(c, site))
        recados += f"""
      <p data-recado="a-conferir" hidden>Sua doação entra no total da página assim que for conferida no extrato.{onde_ver}</p>"""
    juntas = "\n\n    ".join(etapas)
    return f"""<dialog class="dialogo" id="janela-doar" aria-labelledby="janela-titulo" data-minimo="{valor_minimo(site):.2f}"{contas}>
  <div class="dialogo-caixa">
    <div class="dialogo-alca" aria-hidden="true"></div>
    <header class="dialogo-topo">
      <div>
        <p class="dialogo-sobre">Doação para</p>
        <p class="dialogo-campanha" id="janela-titulo">{e(c['titulo'])}</p>
      </div>
      <button type="button" class="fechar" data-fechar aria-label="Fechar">{icone('fechar')}</button>
    </header>

    {juntas}

    <section class="etapa obrigado" data-etapa="obrigado" hidden>
      <div class="obrigado-icone">{icone('coracao', 'cheio')}</div>
      <h2 class="etapa-titulo" tabindex="-1" data-foco>Muito obrigado!</h2>{recados}
      <p class="obrigado-convite">Quer ajudar mais um pouco? Mande para quem também pode ajudar:</p>
      {botoes_compartilhar()}
      <button type="button" class="botao botao-cheio botao-largo etapa-fim" data-fechar>Fechar</button>
    </section>
  </div>
</dialog>"""


def secao_seguranca(c, site):
    """Como doar sem cair em golpe: o que conferir e o que a campanha nunca pede."""
    nomes = dict.fromkeys([recebedor(c, site)] + ([c["pix"]["titular"]] if tem_chave(c) else []))
    nomes_html = " ou ".join(f"<strong>{e(nome)}</strong>" for nome in nomes)
    itens = [f"O PIX desta campanha vai só para {nomes_html}. Se o app do banco mostrar outro nome, não confirme."]
    if automatica(c):
        itens.append("Para doar, esta página pede só o valor e um e-mail. Ninguém precisa da sua senha, do seu CPF nem de "
                     "dados de cartão.")
    oficiais = []
    if dominio(site):
        oficiais.append(f"O endereço oficial é <strong>{e(dominio(site))}</strong>")
    if perfil_instagram(site):
        oficiais.append(f"o Instagram oficial é <strong>{elo(contatos(site)[0])}</strong>")
    if oficiais:
        juntos = " e ".join(oficiais)
        itens.append(f"{juntos[0].upper()}{juntos[1:]}. Desconfie de páginas e perfis parecidos, "
                     "mesmo que tenham as mesmas fotos.")
    itens.append("Ninguém da campanha pede doação por mensagem particular, por ligação, para outra chave PIX ou "
                 "por outro link. Os contatos oficiais são só os desta página.")
    itens.append("Vai pagar no mesmo celular? Depois de colar o código, confira o nome e o valor no app "
                 "do banco: existe vírus de celular que troca o código copiado.")
    if contatos(site):
        onde = "pelo nosso Instagram" if perfil_instagram(site) else "pelos contatos acima"
        itens.append(f"Viu uma cópia desta campanha ou um perfil falso com estas fotos? Avise {onde}.")
    lista = "".join(f"<li>{icone('check')}<span>{t}</span></li>" for t in itens)
    return f"""<section class="bloco" id="seguranca" aria-labelledby="t-seguranca">
      <h2 id="t-seguranca">{caixa_icone('escudo')}Doe com segurança</h2>
      <ul class="lista-seguranca">{lista}</ul>
    </section>"""


def pagina_campanha(c, site, imagem_link=False):
    """imagem_link: existe c/<id>/compartilhar.jpg (feita junto com os anúncios)."""
    prefixo = "../../"
    p = porcentagem(c)
    aberta = esta_aberta(c)
    exemplo = bool(c.get("exemplo"))
    url = endereco_absoluto(site, f"c/{c['id']}/")

    faixa = ""
    if exemplo:
        faixa = (f'<div class="faixa-exemplo"><p>{icone("info")}<span>Campanha de exemplo: '
                 'troque pelos dados reais antes de divulgar.</span></p></div>')

    if exemplo:
        selo_status = '<span class="selo selo-exemplo">Exemplo</span>'
    elif not aberta:
        selo_status = f'<span class="selo selo-encerrada">{icone("check")}Concluída</span>'
    else:
        selo_status = ""
    if exemplo and not aberta:
        selo_status += f'<span class="selo selo-encerrada">{icone("check")}Concluída</span>'

    capa = e(caminho(c.get("capa"), prefixo))
    capa_alt = e(c.get("capa_descricao") or c["titulo"])
    historia = "".join(f"<p>{e(par)}</p>" for par in c.get("historia") or [])
    faixa_dados = "".join(
        f'<div class="faixa-dado"><span class="icone-redondo{cor}">{icone(ic)}</span>'
        f'<div><span>{rotulo}</span><strong>{e(valor)}</strong></div></div>'
        for ic, cor, rotulo, valor in (
            ("coracao", "", "Para ajudar", c.get("beneficiario")),
            ("relogio", " icone-verde", "Vaquinha aberta em", data_br(c.get("criada_em"))),
        ) if valor)

    if aberta:
        cta = (f'<a class="botao botao-cheio botao-pequeno" href="#doar" data-abrir-doacao aria-label="Doar">'
               f'{icone("coracao")}<span>Doar</span></a>')
    else:
        cta = (f'<a class="botao botao-fantasma botao-pequeno topo-opcional" '
               f'href="{prefixo}index.html#campanhas">Ver campanhas</a>')

    barra_fixa = ""
    janela = ""
    if aberta:
        barra_fixa = f"""<div class="barra-fixa" data-barra-fixa{ao_vivo(c)}>
  <div class="barra-fixa-texto"><strong data-n="valor">{reais(arrecadado(c))}</strong><span data-n="resumo">de {reais(c.get('meta'))} · {pct_texto(p)}</span></div>
  <a class="botao botao-cheio" href="#doar" data-abrir-doacao>{icone('coracao')}<span>Doar com PIX</span></a>
</div>"""
        janela = janela_doacao(c, site)

    convite = f"{c['titulo']}. Conheça a história e ajude:"
    corpo = f"""{topo(site, prefixo, cta)}
{faixa}
<main id="conteudo" class="campanha" data-campanha="{e(c['id'])}" data-url="{e(url)}" data-titulo="{e(c['titulo'])}" data-convite="{e(convite)}">
  <div class="cabeca">
    <a class="voltar" href="{prefixo}index.html#campanhas">{icone('voltar')}<span>Todas as campanhas</span></a>
    <div class="cabeca-selos"><span class="categoria">{e(c.get('categoria', ''))}</span>{selo_status}</div>
    <h1>{e(c['titulo'])}</h1>
    <p class="resumo">{e(c['resumo'])}</p>
    <figure class="capa-moldura"><img src="{capa}" alt="{capa_alt}" width="1200" height="675" fetchpriority="high"></figure>
    <div class="faixa-dados">{faixa_dados}</div>
  </div>

  <aside class="lateral" aria-label="Arrecadação e doação">
    {painel(c, site)}
  </aside>

  <div class="corpo">
    <section class="bloco historia" aria-labelledby="t-historia">
      <h2 id="t-historia">{caixa_icone('livro')}A história</h2>
      {historia}
    </section>
    {secao_gastos(c)}
    {secao_contato(c, site)}
    {secao_seguranca(c, site) if aberta else ""}
  </div>
</main>
{janela}
{barra_fixa}
{rodape(site, prefixo)}"""

    alt_capa = c.get("capa_descricao") or c["titulo"]
    if imagem_link:
        imagem, tamanho = endereco_absoluto(site, f"c/{c['id']}/compartilhar.jpg"), (1200, 630)
        # a imagem é a peça do anúncio: foto + título + pedido
        pedido = pedido_de_doacao(site) if aberta else "Obrigado a todos que ajudaram"
        alt_imagem = f"{c['titulo']}: {pedido[0].lower()}{pedido[1:]}. Foto: {alt_capa}"
    elif foto_aceita_na_previa(c.get("capa")):
        imagem, tamanho, alt_imagem = endereco_absoluto(site, c.get("capa", "")), None, alt_capa
    else:
        imagem, tamanho, alt_imagem = "", None, alt_capa
    return pagina(
        site=site,
        titulo=f"{c['titulo']} · {site['nome']}",
        descricao=c["resumo"],
        prefixo=prefixo,
        corpo=corpo,
        url=url,
        imagem=imagem,
        imagem_alt=alt_imagem,
        imagem_tamanho=tamanho,
        extra_head=(f'<script src="{prefixo}{QR_JS}?v={VERSAO.get("qr", "1")}" defer></script>'
                    if aberta else ""),
        classe="com-barra-fixa" if aberta else "",
        indexar=not exemplo,
        com_servidor=bool(ao_vivo(c)),
    )


# ---------------------------------------------------------------- privacidade

def pagina_privacidade(site):
    prefixo = ""
    pixel = (site.get("meta_pixel") or "").strip()
    responsavel = (site.get("responsavel") or "").strip()
    quem = f"Quem responde pelos dados deste site é {e(responsavel)}. " if responsavel else ""
    canais = [elo(c) for c in contatos(site)]
    email = (site.get("email") or "").strip()
    if email:
        canais.append("e-mail " + sem_embaralhar(f'<a href="mailto:{e(email)}">{e(email)}</a>'))
    contato = f" Fale com a gente: {', '.join(canais)}." if canais else ""
    if pixel:
        bloco_pixel = f"""<section class="bloco" id="pixel" aria-labelledby="t-pixel">
      <h2 id="t-pixel">{caixa_icone('info')}Pixel da Meta (Facebook e Instagram)</h2>
      <p>As campanhas são divulgadas em anúncios do Facebook e do Instagram. Para saber se os anúncios funcionam, o site pode usar o Pixel da Meta. <strong>Ele só é ligado se você tocar em “Pode medir”.</strong> Se você recusar, nada é enviado à Meta. A sua escolha fica guardada só no seu navegador.</p>
      <p>Com a sua permissão, o site avisa à Meta quando você abre uma página, quando gera um PIX e quando {por_forma("o pagamento é confirmado", "toca em “Já fiz o PIX”", "o pagamento é confirmado ou você toca em “Já fiz o PIX”")}, junto com o valor escolhido. A Meta pode ligar essas visitas à sua conta do Facebook ou do Instagram, conforme a <a href="https://www.facebook.com/privacy/policy/" target="_blank" rel="noopener">política de privacidade dela</a>.</p>
      <p><button type="button" class="botao botao-fantasma botao-pequeno" data-rever-pixel>Mudar minha escolha</button></p>
    </section>"""
    else:
        bloco_pixel = ""
    no_aparelho = "o código PIX é montado no seu próprio aparelho, e o site não recebe nada"
    no_banco = "O pagamento acontece no app do seu banco: o site não vê nem recebe dados da sua conta."
    automatico = ("o site pede um e-mail, porque o Mercado Pago exige um para fazer o PIX. Ele vai para o Mercado Pago, que "
                  "recebe o pagamento e segue a política de privacidade dele, e não fica guardado aqui")
    doacao = por_forma(f"Para doar não há cadastro nem login. Além do valor, {automatico}. {no_banco}",
                       f"Para doar não há cadastro, login nem formulário: {no_aparelho}. {no_banco}",
                       f"Para doar não há cadastro nem login. Quando o PIX tem confirmação automática, {automatico}. Quando não "
                       f"tem, {no_aparelho}. {no_banco}")
    tecnicos = "pode registrar dados técnicos da visita, como o endereço IP e o navegador, para manter o site no ar e protegido contra ataques"
    if "auto" in FORMAS:
        titulo_dados = "O que acontece com os seus dados"
        servidor_html = """
      <p>Para confirmar a doação e somar o total, o servidor de pagamentos do site guarda a vaquinha, o valor, a data e se o PIX foi pago, sem o seu nome nem o seu e-mail. Contra abusos, ele guarda também o seu endereço de internet embaralhado, por cerca de um dia.</p>"""
        visita = (f"As letras e o desenho do QR code ficam no próprio site. O total de cada vaquinha vem do servidor de pagamentos, "
                  f"que fica na Cloudflare. Como em qualquer site, a empresa que hospeda o site e a que hospeda esse servidor podem{tecnicos[4:]}.")
    else:
        titulo_dados = "O site não guarda dados seus"
        servidor_html = ""
        fora = ", a não ser a Meta, se você permitir a medição dos anúncios (veja abaixo)" if pixel else ""
        visita = (f"As letras e o gerador de QR code ficam no próprio site: nenhuma empresa de fora fica sabendo da sua visita{fora}. "
                  f"Como em qualquer site, a empresa que hospeda o site {tecnicos}.")
    corpo = f"""{topo(site, prefixo, f'<a class="botao botao-fantasma botao-pequeno topo-opcional" href="index.html#campanhas">Ver campanhas</a>')}
<main id="conteudo" class="texto-simples">
  <div class="texto-simples-dentro">
    <a class="voltar" href="index.html">{icone('voltar')}<span>Página inicial</span></a>
    <h1>Privacidade</h1>
    <p class="resumo">O que acontece com os seus dados quando você visita o site {e(site['nome'])} e doa para uma campanha.</p>
    <section class="bloco" aria-labelledby="t-dados">
      <h2 id="t-dados">{caixa_icone('escudo')}{titulo_dados}</h2>
      <p>{doacao}</p>{servidor_html}
      <p>{visita}</p>
    </section>
    {bloco_pixel}
    <section class="bloco" aria-labelledby="t-direitos">
      <h2 id="t-direitos">{caixa_icone('pessoas')}Seus direitos</h2>
      <p>{quem}Pela Lei Geral de Proteção de Dados (Lei 13.709/2018), você pode pedir informações sobre os seus dados, corrigir ou pedir que sejam apagados.{contato}</p>
    </section>
  </div>
</main>
{rodape(site, prefixo)}"""
    return pagina(
        site=site,
        titulo=f"Privacidade · {site['nome']}",
        descricao=f"Como o site {site['nome']} trata os seus dados.",
        prefixo=prefixo,
        corpo=corpo,
        url=endereco_absoluto(site, "privacidade.html"),
    )


# ---------------------------------------------------------------- página 404

def pagina_404(site):
    """Endereço que não existe. Os links partem da raiz do site, porque esta página
    aparece em qualquer endereço (ex.: /c/campanha-que-nao-existe/)."""
    prefixo = base_do_site(site)
    cta = (f'<a class="botao botao-fantasma botao-pequeno topo-opcional" '
           f'href="{prefixo}index.html#campanhas">Ver campanhas</a>')
    corpo = f"""{topo(site, prefixo, cta)}
<main id="conteudo" class="texto-simples">
  <div class="texto-simples-dentro">
    <a class="voltar" href="{prefixo}index.html">{icone('voltar')}<span>Página inicial</span></a>
    <h1>Página não encontrada</h1>
    <p class="resumo">O endereço pode ter sido digitado errado, ou a página saiu do ar.</p>
    <section class="bloco" aria-labelledby="t-link">
      <h2 id="t-link">{caixa_icone('escudo')}Chegou aqui por um link?</h2>
      <p>Todas as campanhas verdadeiras estão na lista da página inicial. Se alguém mandou um link pedindo PIX que não abre aqui, desconfie.</p>
      <p><a class="botao botao-cheio" href="{prefixo}index.html#campanhas"><span>Ver as campanhas</span>{icone('seguir')}</a></p>
    </section>
  </div>
</main>
{rodape(site, prefixo)}"""
    return pagina(
        site=site,
        titulo=f"Página não encontrada · {site['nome']}",
        descricao=site["slogan"],
        prefixo=prefixo,
        corpo=corpo,
        indexar=False,
    )


# ---------------------------------------------------------------- painel do cliente

def pagina_painel(site):
    """Onde o cliente cuida das vaquinhas (PASTA_DO_PAINEL). Aqui vai só a moldura, igual para qualquer visita: sem a
    chave do GitHub de quem cuida do site, ela não mostra nem muda nada. O resto é feito por assets/painel.js."""
    prefixo = "../"
    versao = lambda nome: VERSAO.get(nome, "1")
    figuras = "".join(f'<symbol id="i-{nome}" viewBox="0 0 24 24">{desenho}</symbol>' for nome, desenho in ICONES.items())
    preload = "\n".join(f'<link rel="preload" href="{prefixo}{f}" as="font" type="font/woff2" crossorigin>'
                        for f in FONTES_PRINCIPAIS)
    oficial = endereco_oficial(site)
    etiqueta = f'<meta name="endereco-oficial" content="{e(oficial)}">\n' if oficial else ""
    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{politica(site, do_painel=True)}">
<meta name="referrer" content="no-referrer">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Painel · {e(site['nome'])}</title>
<meta name="robots" content="noindex, nofollow">
<meta name="color-scheme" content="light">
<meta name="theme-color" content="#fbf8f3">
{etiqueta}<link rel="icon" href="{prefixo}img/icone.svg" type="image/svg+xml">
{preload}
<link rel="stylesheet" href="{prefixo}assets/fontes/fontes.css?v={versao('fontes')}">
<link rel="stylesheet" href="{prefixo}assets/estilo.css?v={versao('css')}">
<link rel="stylesheet" href="{prefixo}assets/painel.css?v={versao('painel_css')}">
<script src="{prefixo}{QR_JS}?v={versao('qr')}" defer></script>
<script src="{prefixo}assets/site.js?v={versao('js')}" defer></script>
<script src="{prefixo}assets/painel.js?v={versao('painel_js')}" defer></script>
</head>
<body class="pn">
<a class="pular" href="#conteudo">Pular para o conteúdo</a>
<svg hidden aria-hidden="true">{figuras}</svg>
<header class="topo">
  <div class="topo-dentro">
    <a class="marca" href="#inicio"><img src="{prefixo}img/icone.svg" alt="" width="36" height="36"><span>{e(site['nome'])}</span></a>
    <span class="pn-etiqueta">Painel</span>
    <div class="pn-topo-acoes" id="pn-acoes"></div>
  </div>
</header>
<main id="conteudo" class="pn-dentro" tabindex="-1" data-nome="{e(site['nome'])}" data-repositorio="{e(repositorio(site))}" data-oficial="{e(oficial)}" data-perfil-exemplo="{PERFIL_DE_EXEMPLO}">
  <p class="pn-carregando">Abrindo o painel…</p>
  <noscript><p class="pn-carregando">O painel precisa de JavaScript. Ligue o JavaScript nas configurações do navegador e abra de novo.</p></noscript>
</main>
</body>
</html>
"""


# ---------------------------------------------------------------- anúncios da Meta

def foto_aceita_na_previa(src):
    """Facebook e WhatsApp não mostram SVG na prévia do link."""
    return bool(src) and bool(re.search(r"\.(jpe?g|png|webp|gif)(\?.*)?$", src, re.I))


def foto_do_anuncio(c):
    anuncio = c.get("anuncio") or {}
    return anuncio.get("foto") or c.get("capa") or ""


def posicao_da_foto(c):
    pos = str((c.get("anuncio") or {}).get("posicao_foto") or "center")
    return pos if re.fullmatch(r"[a-z0-9%. -]{1,40}", pos) else "center"


def molde_criativo(site, *, foto, titulo_html, pedido, pedido_icone, meta_html="", chip="",
                   chip_ok=False, posicao="center", concluida=False, exemplo=False):
    """Página que vira imagem. O formato vem no endereço: molde.html?f=feed|quadrado|stories|link."""
    prefixo = "../../"
    if chip:
        marca_ok = icone("check") if chip_ok else ""
        chip_html = f'<span class="chip{" chip-ok" if chip_ok else ""}">{marca_ok}{e(chip)}</span>'
    else:
        chip_html = ""
    if foto:
        foto_html = (f'<div class="foto"><img src="{e(caminho(foto, prefixo))}" alt="" '
                     f'style="object-position:{posicao}">{chip_html}</div>')
    else:
        foto_html = (f'<div class="foto foto-vazia"><img class="enfeite" src="{prefixo}img/icone.svg" '
                     'alt=""></div>')
    classes = "peca"
    if concluida:
        classes += " peca-ok"
    if exemplo:
        classes += " peca-exemplo"
    faixa = ""
    if exemplo:
        faixa = ('<div class="exemplo-faixa">Exemplo · não publique este anúncio</div>'
                 '<div class="exemplo-marca" aria-hidden="true">EXEMPLO</div>')
    meta = f'<p class="meta">{meta_html}</p>' if meta_html else ""
    # O endereço oficial na imagem ajuda quem vê o anúncio a reconhecer o site verdadeiro.
    endereco = f"<small>{e(dominio(site))}</small>" if dominio(site) else ""
    classe_icone = "cheio" if pedido_icone == "coracao" else ""
    return f"""<!DOCTYPE html>
<html lang="pt-BR" data-f="feed">
<head>
<meta charset="utf-8">
<meta name="robots" content="noindex">
<title>Peça de anúncio · {e(site['nome'])}</title>
<link rel="stylesheet" href="{prefixo}assets/fontes/fontes.css?v={VERSAO.get('fontes', '1')}">
<link rel="stylesheet" href="{prefixo}assets/anuncio.css?v={VERSAO.get('anuncio', '1')}">
<script>document.documentElement.setAttribute('data-f', new URLSearchParams(location.search).get('f') || 'feed');</script>
</head>
<body>
<div class="{classes}">
  {foto_html}
  <div class="painel">
    <h1>{titulo_html}</h1>
    <p class="pedido">{icone(pedido_icone, classe_icone)}<span>{e(pedido)}</span></p>
    <div class="base">
      <p class="marca"><img src="{prefixo}img/icone.svg" alt=""><span>{e(site['nome'])}{endereco}</span></p>
      {meta}
    </div>
  </div>
  {faixa}
</div>
</body>
</html>
"""


def meta_atingida(c):
    return arrecadado(c) >= float(c.get("meta") or 0) - 0.004


def molde_campanha(c, site):
    anuncio = c.get("anuncio") or {}
    aberta = c.get("status", "aberta") == "aberta"
    frase = (anuncio.get("frase") or c["titulo"]).strip()
    if aberta:
        return molde_criativo(
            site, foto=foto_do_anuncio(c), posicao=posicao_da_foto(c),
            chip=c.get("categoria", ""), titulo_html=e(frase),
            pedido=pedido_de_doacao(site), pedido_icone="coracao",
            meta_html=f"Meta <strong>{reais_curto(c.get('meta'))}</strong>",
            exemplo=bool(c.get("exemplo")),
        )
    return molde_criativo(
        site, foto=foto_do_anuncio(c), posicao=posicao_da_foto(c),
        chip="Meta atingida" if meta_atingida(c) else "Vaquinha concluída", chip_ok=True, titulo_html=e(frase),
        pedido="Obrigado a todos que ajudaram", pedido_icone="coracao",
        meta_html=f"<strong>{reais_curto(arrecadado(c))}</strong> arrecadados",
        concluida=True, exemplo=bool(c.get("exemplo")),
    )


def molde_site(site):
    return molde_criativo(
        site, foto="", titulo_html=com_destaque(site.get("chamada") or CHAMADA_PADRAO),
        pedido=pedido_de_doacao(site), pedido_icone="coracao",
    )


def lista_gastos(c, limite=4):
    itens = c.get("uso_do_dinheiro") or []
    linhas = [f"• {i.get('item', '')}: {reais_curto(i.get('valor'))}" for i in itens[:limite]]
    if len(itens) > limite:
        resto = sum(float(i.get("valor") or 0) for i in itens[limite:])
        linhas.append(f"• Outros itens: {reais_curto(resto)}")
    return "\n".join(linhas)


def textos_anuncio(c, site):
    """Textos prontos para o Gerenciador de Anúncios. Os de 'anuncio' no JSON têm preferência."""
    anuncio = c.get("anuncio") or {}
    aberta = c.get("status", "aberta") == "aberta"
    minimo = reais_curto(valor_minimo(site))
    meta = reais_curto(c.get("meta"))
    titulo = c["titulo"].strip()
    resumo = c["resumo"].strip()
    gastos = lista_gastos(c)
    historia = [p.strip() for p in c.get("historia") or [] if p.strip()]
    insta = bool(perfil_instagram(site))
    link = endereco_absoluto(site, f"c/{c['id']}/") or f"[endereço do site]/c/{c['id']}/"
    curto = titulo if len(titulo) <= TITULO_MAX else ""
    frase = titulo if titulo[-1:] in ".!?" else titulo + "."

    if aberta:
        def principal(comprovantes, fecho):
            itens = [f"Meta: {meta}", f"Doe a partir de {minimo}, pelo app do seu banco"] + [comprovantes] * insta
            return f"{resumo}\n\n" + "\n".join(f"✅ {i}" for i in itens) + f"\n\n{fecho}"

        textos = [principal("Comprovantes publicados no nosso Instagram", "Toque no link para ajudar. Obrigado! 💚")]
        if historia:
            textos.append(f"{historia[0]}\n\n{frase} Doe a partir de {minimo} pelo link.")
        if gastos:
            textos.append(f"{titulo}\n\nO que a meta vai pagar:\n{gastos}\nTotal: {meta}\n\n"
                          f"Doe a partir de {minimo} pelo link.")
        textos.append(f"{frase}\n\nUma doação a partir de {minimo} já ajuda. É por PIX, direto no app do seu banco, e "
                      "leva cerca de um minuto."
                      + ("\n\nAs novidades e os comprovantes saem no nosso Instagram." if insta else ""))
        titulos = [t for t in (curto, pedido_de_doacao(site), "Sua ajuda faz diferença") if t]
        descricoes = ["Comprovantes no Instagram"] * insta + ["Leva cerca de um minuto", "Doação por PIX"]
        botao = "Doar agora (se não aparecer na lista, use Saiba mais)"
        legenda = principal("Comprovantes publicados aqui no perfil", "🔗 Link na bio para doar. Obrigado! 💚")
        fecho_insta = "🔗 Link na bio para doar."
    else:
        doacoes = doacoes_de(c)
        com_doacoes = f" com {texto_doacoes(doacoes)}" if doacoes else ""
        cada_uma = " Cada uma ajudou." if doacoes > 1 else ""
        total = reais_curto(arrecadado(c))
        if meta_atingida(c):
            abertura = f"Conseguimos! 💚 {titulo}: a meta de {meta} foi atingida{com_doacoes}."
            chamada = "Meta atingida! Obrigado"
        else:
            abertura = f"{titulo}: a vaquinha terminou com {total} arrecadados{com_doacoes}. 💚"
            chamada = "Obrigado a quem ajudou"
        fotos = " As fotos e os comprovantes estão no nosso Instagram." if insta else ""
        textos = [
            f"{abertura}\n\nObrigado a todos que ajudaram!{fotos}",
            f"{titulo}: foram {total} arrecadados{com_doacoes}.{cada_uma} 💚\n\n"
            "Conheça também as campanhas abertas.",
        ]
        titulos = [t for t in (chamada, "Conheça as campanhas abertas", curto) if t]
        descricoes = ["Campanha concluída", "Obrigado a quem ajudou"]
        botao = "Saiba mais"
        fecho_insta = "🔗 Campanhas abertas no link da bio."
        legenda = f"{abertura}\n\nObrigado a todos que ajudaram!\n\n{fecho_insta}"

    if anuncio.get("textos"):
        legenda = f"{anuncio['textos'][0]}\n\n{fecho_insta}"
    textos = [str(t) for t in anuncio.get("textos") or []] or textos
    titulos = [str(t) for t in anuncio.get("titulos") or []] or titulos
    descricoes = [str(t) for t in anuncio.get("descricoes") or []] or descricoes
    return {
        "link": link,
        "textos": textos,
        "titulos": titulos,
        "descricoes": descricoes,
        "botao": botao,
        "instagram": legenda,
        "facebook": f"{textos[0]}\n\n🔗 {link}",
    }


def texto_arquivo(c, t):
    linhas = [f"ANÚNCIO: {c['titulo']}", "=" * 60]
    if c.get("exemplo"):
        linhas += ["", "*** CAMPANHA DE EXEMPLO: NÃO PUBLIQUE ESTE ANÚNCIO ***"]
    linhas += ["", f"Link da campanha: {t['link']}", ""]
    for i, texto in enumerate(t["textos"], 1):
        linhas += [f"TEXTO PRINCIPAL, opção {i}", "-" * 40, texto, ""]
    linhas += [f"TÍTULOS (até {TITULO_MAX} letras)", "-" * 40]
    linhas += [f"{x}   [{len(x)}]" for x in t["titulos"]]
    linhas += ["", f"DESCRIÇÕES (até {DESCRICAO_MAX} letras)", "-" * 40]
    linhas += [f"{x}   [{len(x)}]" for x in t["descricoes"]]
    linhas += ["", f"BOTÃO: {t['botao']}", "",
               "LEGENDA PARA POST NO INSTAGRAM", "-" * 40, t["instagram"], "",
               "POST NO FACEBOOK", "-" * 40, t["facebook"], "",
               "IMAGENS DESTA PASTA", "-" * 40]
    linhas += [f"{f}-{la}x{al}.jpg   {nome}: {onde}" for f, la, al, nome, onde in FORMATOS]
    return "\n".join(linhas) + "\n"


def impressao(rel):
    """Muda quando a foto muda: assim o gerador sabe quando refazer a imagem."""
    if not rel or eh_externo(rel):
        return rel or ""
    arquivo = RAIZ / rel
    if not arquivo.exists():
        return "faltando:" + rel
    return hashlib.md5(arquivo.read_bytes()).hexdigest()


def renderizar(trabalhos):
    """Chama ferramentas/criativos.mjs. Devolve {id_da_imagem: versão} do que deu certo."""
    node = shutil.which("node")
    if not node:
        avisos.append("Node.js não encontrado: as imagens dos anúncios não foram feitas. "
                      "Instale o Node.js (nodejs.org) e rode o gerador de novo.")
        return {}
    pedido = PASTA_ANUNCIOS / ".trabalhos.json"
    pedido.write_text(json.dumps({"trabalhos": trabalhos}, ensure_ascii=False), encoding="utf-8")
    print(f"Fazendo {len(trabalhos)} imagem(ns) de anúncio...", flush=True)
    try:
        proc = subprocess.run([node, str(RENDERIZADOR), str(pedido)], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=900)
    except subprocess.TimeoutExpired:
        avisos.append("As imagens dos anúncios demoraram demais e foram interrompidas. Rode o gerador de novo.")
        return {}
    finally:
        pedido.unlink(missing_ok=True)

    por_saida = {t["saida"]: t for t in trabalhos}
    feitas = {}
    sem_letras = False
    for linha in proc.stdout.splitlines():
        try:
            r = json.loads(linha)
        except ValueError:
            continue
        t = por_saida.get(r.get("saida"))
        if not t:
            continue
        if r.get("erro"):
            avisos.append(f"Imagem '{t['id']}': {r['erro']}")
            continue
        for src in r.get("quebradas") or []:
            avisos.append(f"Imagem '{t['id']}': a foto '{src}' não abriu.")
        if not (r.get("fraunces") and r.get("inter")):
            sem_letras = True
            continue  # sem a versão gravada, a próxima rodada tenta de novo
        feitas[t["id"]] = t["versao"]
    if sem_letras:
        avisos.append("As letras não carregaram em algumas imagens de anúncio, que ficaram sem a versão "
                      "gravada. Confira com: python ferramentas/baixar_dependencias.py --conferir")
    if proc.returncode != 0:
        erro = (proc.stderr or "").strip().splitlines()
        avisos.append("As imagens dos anúncios não foram feitas: " + (erro[-1] if erro else f"código {proc.returncode}."))
    return feitas


def preparar_anuncios(site, campanhas, *, sem_imagens=False, refazer=False, so_previa=False):
    """Escreve moldes e textos em anuncios/ e faz as imagens que mudaram (com so_previa, só a da prévia do link)."""
    PASTA_ANUNCIOS.mkdir(exist_ok=True)
    ids = {c["id"] for c in campanhas}
    for pasta in PASTA_ANUNCIOS.iterdir():
        if pasta.is_dir() and pasta.name != "_site" and pasta.name not in ids:
            shutil.rmtree(pasta)
    try:
        versoes = json.loads(VERSOES_ANUNCIOS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        versoes = {}

    pecas = []
    for c in campanhas:
        pasta = PASTA_ANUNCIOS / c["id"]
        pasta.mkdir(exist_ok=True)
        molde = molde_campanha(c, site)
        (pasta / "molde.html").write_text(molde, encoding="utf-8")
        (pasta / "textos.txt").write_text(texto_arquivo(c, textos_anuncio(c, site)), encoding="utf-8")
        pecas.append((c["id"], pasta, molde, foto_do_anuncio(c), FORMATOS))
    pasta_site = PASTA_ANUNCIOS / "_site"
    pasta_site.mkdir(exist_ok=True)
    molde = molde_site(site)
    (pasta_site / "molde.html").write_text(molde, encoding="utf-8")
    pecas.append(("_site", pasta_site, molde, "", [f for f in FORMATOS if f[0] == "link"]))

    fixas = VERSAO_RENDERIZADOR + impressao("img/icone.svg")
    novas, trabalhos = {}, []
    for chave, pasta, molde, foto, formatos in pecas:
        base = hashlib.md5((molde + fixas + impressao(foto)).encode("utf-8")).hexdigest()[:16]
        for nome, largura, altura, _, _ in formatos:
            saida = pasta / f"{nome}-{largura}x{altura}.jpg"
            id_imagem, versao = f"{chave}/{nome}", f"{base}-{nome}"
            if not refazer and saida.exists() and versoes.get(id_imagem) == versao:
                novas[id_imagem] = versao
                continue
            if so_previa and nome != "link":
                continue
            trabalhos.append({
                "id": id_imagem, "versao": versao, "saida": str(saida),
                "url": (pasta / "molde.html").as_uri() + f"?f={nome}",
                "largura": largura, "altura": altura,
                "maxKB": LINK_MAX_KB if nome == "link" else 0,
            })
    refeitas = 0
    if trabalhos and sem_imagens:
        avisos.append(f"{len(trabalhos)} imagem(ns) de anúncio ficaram desatualizadas (--sem-imagens).")
    elif trabalhos:
        feitas = renderizar(trabalhos)
        novas.update(feitas)
        refeitas = len(feitas)
    VERSOES_ANUNCIOS.write_text(json.dumps(novas, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return refeitas


def imagem_do_anuncio(chave, formato):
    for nome, largura, altura, _, _ in FORMATOS:
        if nome == formato:
            arquivo = PASTA_ANUNCIOS / chave / f"{nome}-{largura}x{altura}.jpg"
            return arquivo if arquivo.exists() else None
    return None


def avisos_da_campanha(c, site, t):
    lista = []
    if c.get("exemplo"):
        lista.append(("erro", "Campanha de exemplo: não anuncie. As imagens têm a marca EXEMPLO de propósito."))
    if c.get("status") == "encerrada":
        lista.append(("info", "Campanha concluída: serve para agradecer. Para mostrar o resultado, impulsione o post "
                              "do Instagram com as fotos e os comprovantes."))
    if not site.get("url"):
        lista.append(("aviso", "Falta 'site.url': sem o site no ar, o link do anúncio não existe."))
    foto = foto_do_anuncio(c)
    if foto and not foto_aceita_na_previa(foto):
        lista.append(("aviso", "A foto é um desenho (SVG). Troque por uma foto real em JPG."))
    for x in t["titulos"]:
        if len(x) > TITULO_MAX:
            lista.append(("aviso", f"Título com {len(x)} letras (o ideal é até {TITULO_MAX}): “{x}”."))
    for x in t["descricoes"]:
        if len(x) > DESCRICAO_MAX:
            lista.append(("aviso", f"Descrição com {len(x)} letras (o ideal é até {DESCRICAO_MAX}): “{x}”."))
    return lista


def linhas_do_texto(texto, por_linha=56):
    """Quantas linhas o texto ocupa numa caixa estreita (para o rows do textarea)."""
    return sum(max(1, -(-len(linha) // por_linha)) for linha in texto.split("\n")) + 1


def campo_kit(id_campo, rotulo, valor, limite=0, linhas=0):
    contagem = ""
    if limite:
        passou = " passou" if len(valor) > limite else ""
        contagem = f'<span class="contagem{passou}">{len(valor)}/{limite}</span>'
    if linhas:
        caixa = f'<textarea id="{id_campo}" rows="{linhas}" readonly>{e(valor)}</textarea>'
    else:
        caixa = f'<input id="{id_campo}" value="{e(valor)}" readonly>'
    return f"""<div class="campo">
        <div class="campo-topo"><label for="{id_campo}">{e(rotulo)}</label>{contagem}<button type="button" class="botao-mini" data-copiar="#{id_campo}" data-copiado="Copiado! Agora cole no Gerenciador de Anúncios.">{icone('copiar')}<span>Copiar</span></button></div>
        {caixa}
      </div>"""


def pagina_kit(site, campanhas):
    prefixo = "../"
    pixel = (site.get("meta_pixel") or "").strip()
    gerais = []
    if not site.get("url"):
        gerais.append(("aviso", "O site ainda não está no ar ('site.url' vazio). Publique o site antes de anunciar: "
                                "o anúncio precisa de um link que funcione."))
    if not pixel:
        gerais.append(("info", "Pixel da Meta não configurado. O anúncio funciona sem ele, mas só otimiza por "
                               "cliques no link. Veja “Medir as doações” abaixo."))
    if any(c.get("exemplo") for c in campanhas):
        gerais.append(("erro", "Há campanhas de exemplo no arquivo. Apague-as antes de anunciar."))
    if not campanhas:
        gerais.append(("info", "Ainda não há vaquinhas. As imagens e os textos de cada uma aparecem aqui quando ela for criada."))

    def caixas(lista):
        return "".join(f'<p class="kit-aviso kit-aviso-{tipo}">{icone("info")}<span>{e(msg)}</span></p>'
                       for tipo, msg in lista)

    ordem = ([c for c in campanhas if c.get("status", "aberta") == "aberta"]
             + [c for c in campanhas if c.get("status") == "encerrada"])
    indice = "".join(f'<li><a href="#{e(c["id"])}">{e(c["titulo"])}</a></li>' for c in ordem)
    if indice:
        indice = f'<nav class="kit-indice" aria-label="Campanhas"><ol>{indice}</ol></nav>'
    blocos = []
    for c in ordem:
        t = textos_anuncio(c, site)
        cid = c["id"]
        figuras = []
        for nome, largura, altura, rotulo, onde in FORMATOS:
            arquivo = imagem_do_anuncio(cid, nome)
            if arquivo:
                v = int(arquivo.stat().st_mtime)
                kb = round(arquivo.stat().st_size / 1024)
                src = f"{cid}/{arquivo.name}?v={v}"
                figuras.append(f"""<figure>
          <a href="{src}" target="_blank" rel="noopener"><img src="{src}" alt="{e(rotulo)}: {e(c['titulo'])}" loading="lazy"></a>
          <figcaption><strong>{e(rotulo)}</strong><span>{largura} × {altura} · {kb} KB</span><span>{e(onde)}</span><a class="botao-mini" href="{cid}/{arquivo.name}" download>Baixar</a></figcaption>
        </figure>""")
            else:
                figuras.append(f"""<figure class="sem-imagem"><div>{e(rotulo)}<br>ainda não feita</div>
          <figcaption><strong>{e(rotulo)}</strong><span>Rode python gerar.py (precisa do Node.js).</span></figcaption></figure>""")
        campos = [campo_kit(f"{cid}-link", "Link da campanha (URL do site)", t["link"])]
        for i, texto in enumerate(t["textos"], 1):
            campos.append(campo_kit(f"{cid}-texto-{i}", f"Texto principal, opção {i}", texto,
                                    linhas=linhas_do_texto(texto)))
        for i, x in enumerate(t["titulos"], 1):
            campos.append(campo_kit(f"{cid}-titulo-{i}", f"Título, opção {i}", x, limite=TITULO_MAX))
        for i, x in enumerate(t["descricoes"], 1):
            campos.append(campo_kit(f"{cid}-descricao-{i}", f"Descrição, opção {i}", x, limite=DESCRICAO_MAX))
        campos.append(f'<p class="kit-botao"><strong>Botão:</strong> {e(t["botao"])}</p>')
        organicos = [
            campo_kit(f"{cid}-instagram", "Legenda para post no Instagram", t["instagram"],
                      linhas=linhas_do_texto(t["instagram"])),
            campo_kit(f"{cid}-facebook", "Post na Página do Facebook", t["facebook"],
                      linhas=linhas_do_texto(t["facebook"])),
        ]
        status = "Concluída" if c.get("status") == "encerrada" else "Aberta"
        blocos.append(f"""<section class="kit-campanha" id="{e(cid)}" aria-labelledby="t-{e(cid)}">
    <div class="kit-campanha-topo">
      <div>
        <p class="sobretitulo">{status}{' · exemplo' if c.get('exemplo') else ''}</p>
        <h2 id="t-{e(cid)}">{e(c['titulo'])}</h2>
      </div>
      <a class="botao botao-fantasma botao-pequeno" href="{prefixo}publicar/c/{e(cid)}/index.html" target="_blank" rel="noopener">Ver a página{icone('seguir')}</a>
    </div>
    {caixas(avisos_da_campanha(c, site, t))}
    <div class="kit-imagens">{''.join(figuras)}</div>
    <div class="kit-colunas">
      <div class="kit-caixa"><h3>Textos do anúncio</h3>{''.join(campos)}</div>
      <div class="kit-caixa"><h3>Post sem anúncio (orgânico)</h3>{''.join(organicos)}</div>
    </div>
  </section>""")

    eventos = ("<code>PageView</code>, <code>ViewContent</code> (página da campanha), <code>InitiateCheckout</code> "
               "(gerou o PIX, com o valor) e <code>Donate</code> ("
               + por_forma("o pagamento foi confirmado", "tocou em “Já fiz o PIX”",
                           "o pagamento foi confirmado ou, no PIX comum, a pessoa tocou em “Já fiz o PIX”") + ", com o valor).")
    if pixel:
        medir = (f"<p><strong>Pixel ligado</strong> (ID {e(pixel)}). O site pede permissão ao visitante antes de ligar o Pixel. "
                 f"Eventos enviados: {eventos}</p>")
    else:
        medir = ("<p>Sem Pixel, o anúncio só otimiza por cliques no link. Para medir visitas e doações: no "
                 "<strong>Gerenciador de Eventos</strong> da Meta, crie um Pixel, copie o número dele para "
                 "<code>site.meta_pixel</code> em dados/campanhas.json e rode o gerador.</p>"
                 f"<p>O site pede permissão ao visitante antes de ligar o Pixel (LGPD) e envia: {eventos}</p>")
    medir += ("<p>No PIX, <code>Donate</code> é o que a pessoa diz, não a confirmação do banco: o valor de verdade "
              "continua sendo o do extrato.</p>"
              "<p>Verificação de domínio (Gerenciador de Negócios → Segurança da marca → Domínios): "
              "escolha “meta-tag”, copie só o código de <code>content=\"...\"</code> para "
              "<code>site.meta_verificacao</code> e rode o gerador. A meta-tag vai na página inicial; ela precisa "
              "estar na raiz do domínio.</p>")

    corpo = f"""<header class="topo">
  <div class="topo-dentro">
    <a class="marca" href="{prefixo}publicar/index.html"><img src="{prefixo}img/icone.svg" alt="" width="36" height="36"><span>{e(site['nome'])}</span></a>
    <span class="kit-selo">Kit de anúncios</span>
  </div>
</header>
<main id="conteudo" class="kit">
  <section class="kit-intro">
    <p class="sobretitulo">Só para você</p>
    <h1>Kit de anúncios da Meta</h1>
    <p class="resumo">Imagens e textos de cada vaquinha, prontos para o Gerenciador de Anúncios. Esta página não aparece no site; não divulgue o endereço dela.</p>
    {caixas(gerais)}
    {indice}
  </section>

  <section class="kit-colunas" aria-label="Como anunciar">
    <div class="kit-caixa">
      <h2>Como montar o anúncio</h2>
      <ol class="kit-passos">
        <li>No <strong>Gerenciador de Anúncios</strong>, crie uma campanha com o objetivo <strong>Tráfego</strong>.</li>
        <li>No conjunto de anúncios, escolha o local <strong>Site</strong> e a meta <strong>Maximizar visualizações da página de destino</strong> (precisa do Pixel; sem ele, <strong>Maximizar cliques no link</strong>).</li>
        <li>Público: a cidade da pessoa ajudada e uns 30 km em volta, de 25 a 65+ anos, com o <strong>Público Advantage+</strong> ligado. Quem é da região costuma ajudar mais.</li>
        <li>Orçamento: comece com R$ 10 a R$ 20 por dia por vaquinha, de 5 a 7 dias. Compare o custo por visita com as doações que entraram no extrato.</li>
        <li>Posicionamentos: <strong>Advantage+</strong> (automático).</li>
        <li>No anúncio, escolha a Página do Facebook e o Instagram que aparecem como anunciante e o formato <strong>Imagem única</strong>. Envie a imagem <strong>Feed 4:5</strong>; onde o Gerenciador deixar trocar por posicionamento, use a <strong>Stories 9:16</strong> em Stories e Reels e a <strong>Quadrado 1:1</strong> ou a <strong>Link 1,91:1</strong> nos outros espaços.</li>
        <li>Cole os textos: até 5 opções de texto principal e de título (a Meta testa e mostra a que funciona melhor), a descrição, o link da campanha e o botão.</li>
        <li>Publique. A Meta analisa o anúncio antes de ele começar a rodar.</li>
      </ol>
    </div>
    <div class="kit-caixa">
      <h2>Antes de publicar</h2>
      <ul class="kit-lista">
        <li>A campanha é real e a pessoa ajudada autorizou o texto e as fotos (com criança ou doença, ainda mais cuidado).</li>
        <li>Fotos sem ferimentos, sangue ou sofrimento exposto e sem “antes e depois”: a Meta reprova imagens chocantes.</li>
        <li>O texto não fala da pessoa que vê o anúncio (“Você está endividado?”): a regra de atributos pessoais reprova.</li>
        <li>Sem urgência falsa (“só hoje”, “últimas horas”) e sem valores que não estejam no extrato. O valor arrecadado não vai no anúncio porque muda; ele fica na página.</li>
        <li>Se a Meta disser que o anúncio é sobre <strong>tema social</strong> (saúde, direitos sociais e outros), ela pede a autorização para esses anúncios (documento com foto e comprovante de residência) e o aviso “Pago por”. Outra saída é reescrever o texto falando só do pedido de ajuda, sem debater a causa.</li>
        <li>O perfil do Instagram tem o endereço do site na bio e um destaque com os comprovantes de cada vaquinha: a página manda para lá quem quer conferir.</li>
        <li>O site no ar passou no monitor (<code>python ferramentas/monitor.py</code>) e a conta de anúncios tem um limite de gastos. O porquê está no SEGURANCA.txt.</li>
        <li>Com o site no ar, cole o link no <a href="https://developers.facebook.com/tools/debug/" target="_blank" rel="noopener">Depurador de Compartilhamento</a> e toque em “Extrair novamente” para a prévia aparecer certa.</li>
      </ul>
    </div>
  </section>

  {''.join(blocos)}

  <section class="kit-caixa kit-medir" aria-labelledby="t-medir">
    <h2 id="t-medir">Medir as doações</h2>
    {medir}
  </section>
</main>"""

    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>Kit de anúncios · {e(site['nome'])}</title>
<link rel="icon" href="{prefixo}img/icone.svg" type="image/svg+xml">
<link rel="stylesheet" href="{prefixo}assets/fontes/fontes.css?v={VERSAO.get('fontes', '1')}">
<link rel="stylesheet" href="{prefixo}assets/estilo.css?v={VERSAO.get('css', '1')}">
</head>
<body class="pagina-kit">
{corpo}
<script src="{prefixo}assets/site.js?v={VERSAO.get('js', '1')}" defer></script>
</body>
</html>
"""


# ---------------------------------------------------------------- conferência dos dados

def data_certa(v):
    try:
        return isinstance(v, str) and bool(datetime.date.fromisoformat(v)) and len(v) == 10
    except ValueError:
        return False


def numero_certo(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and 0 <= v < 1e9


TIPOS = {
    "texto": (lambda v: isinstance(v, str), "um texto entre aspas"),
    "data": (data_certa, 'uma data no formato "AAAA-MM-DD" (ex.: "2026-12-21")'),
    "número": (numero_certo, "um número, sem aspas e com ponto nos centavos (ex.: 1250.50)"),
    "inteiro": (lambda v: numero_certo(v) and v == int(v), "um número inteiro, sem aspas (ex.: 23)"),
    "sim ou não": (lambda v: isinstance(v, bool), "true ou false, sem aspas"),
    "bloco": (lambda v: isinstance(v, dict), "um bloco entre chaves { }"),
    "blocos": (lambda v: isinstance(v, list) and all(isinstance(x, dict) for x in v),
               "uma lista [ ] com um bloco { } para cada item"),
    "textos": (lambda v: isinstance(v, list) and all(isinstance(x, str) for x in v),
               "uma lista [ ] de textos entre aspas"),
    "números": (lambda v: isinstance(v, list) and all(numero_certo(x) for x in v),
                "uma lista de números (ex.: [20, 50, 100])"),
}
# Que tipo de valor cada campo aceita. O que é obrigatório é conferido depois.
FORMATO_SITE = {
    "texto": "nome chamada slogan instagram whatsapp facebook email responsavel url repositorio "
             "meta_pixel meta_verificacao imagem_compartilhar",
    "número": "doacao_minima", "números": "valores_sugeridos", "sim ou não": "hsts_preload", "bloco": "pagamentos",
}
FORMATO_PAGAMENTOS = {"texto": "servidor conta titular", "textos": "selos_pix"}
FORMATO_CAMPANHA = {
    "texto": "id status titulo resumo categoria capa capa_descricao beneficiario",
    "data": "criada_em atualizado_em", "número": "meta arrecadado", "inteiro": "doacoes", "textos": "historia",
    "blocos": "uso_do_dinheiro", "bloco": "pix mercadopago anuncio", "sim ou não": "exemplo",
}
FORMATO_PIX = {"texto": "chave titular cidade relacao"}
FORMATO_MERCADOPAGO = {"sim ou não": "ligado", "texto": "relacao", "número": "valor", "inteiro": "doacoes", "data": "em"}
FORMATO_ANUNCIO = {"texto": "frase foto posicao_foto", "textos": "textos titulos descricoes"}
FORMATO_GASTO = {"texto": "item", "número": "valor"}


def conferir_formato(bloco, formato, onde):
    """Anota um erro para cada campo com o tipo errado. Devolve True se estiver tudo certo."""
    antes = len(erros)
    conhecidos = set()
    for tipo, campos in formato.items():
        serve, explicacao = TIPOS[tipo]
        for campo in campos.split():
            conhecidos.add(campo)
            v = bloco.get(campo)
            if v is not None and v != "" and not serve(v):
                erros.append(f"{onde}: '{campo}' deve ser {explicacao}.")
    for campo in bloco:
        if campo not in conhecidos and not campo.startswith("_"):
            avisos.append(f"{onde}: o campo '{campo}' não existe e foi ignorado. Erro de digitação?")
    return len(erros) == antes


EXTENSOES_FOTO = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".svg")
ENDERECOS_FACEBOOK = {"facebook.com", "www.facebook.com", "m.facebook.com", "web.facebook.com",
                      "fb.com", "www.fb.com", "fb.me"}


def conferir_foto(rel, quem):
    """Confere o caminho e o conteúdo de uma imagem e guarda a versão sem dados escondidos."""
    if not rel:
        return
    if eh_externo(rel) or ":" in rel:
        erros.append(f"{quem}: a foto '{rel}' está em outro site. Baixe a foto para a pasta img/ e use o "
                     "caminho dela (ex.: img/minha-campanha/capa.jpg): o site só mostra fotos dele mesmo.")
        return
    limpo = rel.lstrip("/")
    if (not re.fullmatch(r"img/[A-Za-z0-9._/-]+", limpo)
            or any(p in ("", ".", "..") for p in limpo.split("/"))):
        erros.append(f"{quem}: o caminho '{rel}' não serve. A foto fica dentro de img/ e o nome usa só letras "
                     "sem acento, números, ponto e hífen (ex.: img/minha-campanha/capa.jpg).")
        return
    if not limpo.lower().endswith(EXTENSOES_FOTO):
        erros.append(f"{quem}: '{rel}' precisa terminar em .jpg, .png, .webp, .gif ou .svg.")
        return
    if limpo in IMAGENS:
        return
    arquivo = RAIZ / limpo
    if not arquivo.is_file():
        avisos.append(f"{quem}: a foto '{rel}' não existe.")
        return
    dados = arquivo.read_bytes()
    try:
        limpos, tirados, notas = limpar_imagens.limpar(dados, limpo)
    except limpar_imagens.ImagemRecusada as erro:
        erros.append(f"{quem}: a foto '{rel}' foi recusada: {erro}")
        return
    IMAGENS[limpo] = limpos
    if tirados:
        LIMPEZA[limpo] = tirados
    for nota in notas:
        avisos.append(f"{quem}, foto '{rel}': {nota}")
    kb = len(limpos) / 1024
    if kb > FOTO_PESADA_KB:
        avisos.append(f"{quem}: a foto '{rel}' tem {kb:.0f} KB. Para abrir rápido no celular, "
                      f"reduza para uns 1200 px de largura (até {FOTO_PESADA_KB} KB).")


def conferir_anuncio(c, cid):
    anuncio = c.get("anuncio") or {}
    conferir_foto(anuncio.get("foto"), f"Campanha '{cid}', foto do anúncio")
    pos = anuncio.get("posicao_foto")
    if pos and not re.fullmatch(r"[a-z0-9%. -]{1,40}", pos):
        avisos.append(f"Campanha '{cid}': 'anuncio.posicao_foto' não foi entendida. "
                      "Use 'center', 'top', 'bottom' ou algo como '50% 30%'.")
    for x in anuncio.get("titulos") or []:
        if len(x) > TITULO_MAX:
            avisos.append(f"Campanha '{cid}': o título “{x}” tem {len(x)} letras; a Meta corta depois de {TITULO_MAX}.")
    for x in anuncio.get("descricoes") or []:
        if len(x) > DESCRICAO_MAX:
            avisos.append(f"Campanha '{cid}': a descrição “{x}” tem {len(x)} letras; o ideal é até {DESCRICAO_MAX}.")


def conferir_enderecos(site, campanhas):
    """O endereço do site e os contatos viram links: só passa o que é o que diz ser."""
    url = site.get("url")
    if not url:
        avisos.append("'site.url' está vazio: as prévias de link no Facebook/WhatsApp ficam sem foto e a proteção "
                      "contra cópias do site fica desligada. Preencha quando o site estiver no ar.")
    else:
        try:
            partes = urllib.parse.urlsplit(url.strip())
            nome, porta = partes.hostname or "", partes.port
        except ValueError:
            partes, nome, porta = None, "", None
        if partes is None or partes.scheme != "https" or not nome:
            erros.append("'site.url' precisa começar com https:// (ex.: https://www.seusite.com.br).")
        elif partes.username or partes.password or porta or partes.query or partes.fragment:
            erros.append("'site.url' deve ter só o endereço do site, sem usuário, porta, ? nem #.")
        elif not re.fullmatch(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+", nome):
            erros.append(f"'site.url' tem um domínio que não serve: '{nome}'. Domínio com acento precisa ser escrito "
                         "na forma técnica, que começa com xn-- (o Registro.br mostra).")
        elif not re.fullmatch(r"[A-Za-z0-9._~/-]*", partes.path):
            erros.append("'site.url' tem caracteres que não servem depois do domínio.")
        elif partes.path not in ("", "/"):
            avisos.append("'site.url' tem uma pasta depois do domínio. Os cabeçalhos de segurança (_headers), a "
                          "página 404 e o security.txt foram feitos para o site na raiz do domínio.")

    if site.get("repositorio") and not re.fullmatch(r"[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}", site["repositorio"].strip()):
        erros.append("'site.repositorio' deve ser conta/repositório do GitHub (ex.: minhavaquinha/minhavaquinha.github.io).")

    email = site.get("email")
    if email and not re.fullmatch(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", email.strip()):
        erros.append("'site.email' não parece um e-mail.")
    zap = site.get("whatsapp")
    if zap:
        numeros = re.sub(r"\D", "", zap)
        if not (numeros.startswith("55") and len(numeros) in (12, 13)):
            erros.append("'site.whatsapp' deve ter 55, o DDD e o número, só com números (ex.: 5511912345678).")
    insta = perfil_instagram(site)
    if not insta:
        avisos.append("'site.instagram' está vazio: o site não diz onde ficam os comprovantes. "
                      "Quem doa confia mais quando consegue ver e perguntar.")
        citam = [f"site.{campo}" for campo in ("chamada", "slogan") if "instagram" in (site.get(campo) or "").lower()]
        citam += [f"campanha '{c.get('id')}'" for c in campanhas if "instagram" in json.dumps(
            [c.get("titulo"), c.get("resumo"), c.get("historia"), c.get("anuncio")], ensure_ascii=False).lower()]
        if citam:
            avisos.append(f"Estes textos ainda falam em Instagram: {', '.join(citam)}.")
    elif insta == PERFIL_DE_EXEMPLO:
        falta = f"'site.instagram' ainda é o perfil de exemplo ({PERFIL_DE_EXEMPLO}). Coloque o perfil de verdade, sem @."
        (avisos if all(c.get("exemplo") for c in campanhas) else erros).append(falta)
    elif not re.fullmatch(r"[A-Za-z0-9._]{1,30}", insta):
        erros.append("'site.instagram' deve ter só o nome do perfil, sem o link (ex.: minhavaquinha).")
    face = site.get("facebook")
    if face:
        try:
            partes = urllib.parse.urlsplit(face.strip())
            serve = partes.scheme == "https" and partes.hostname in ENDERECOS_FACEBOOK
        except ValueError:
            serve = False
        if not serve:
            erros.append("'site.facebook' deve ser o link da página (ex.: https://www.facebook.com/minhavaquinha).")


def conferir_pagamentos(site):
    """O servidor do PIX automático: onde ele está, em qual conta do Mercado Pago recebe, o nome que o banco mostra e as
    chaves PIX em que o destino está travado."""
    p = site.get("pagamentos") or {}
    if not any((p.get(campo) or "").strip() for campo in ("servidor", "conta", "titular")):
        site.pop("pagamentos", None)
        return
    for campo in ("conta", "titular"):
        p[campo] = (p.get(campo) or "").strip()
    p["servidor"] = servidor(site)
    if not SERVIDOR.fullmatch(p["servidor"]):
        erros.append("'site.pagamentos.servidor' precisa ser o endereço que a Cloudflare deu ao servidor de pagamentos "
                     "(ex.: https://pagamentos.minhaconta.workers.dev).")
    if not re.fullmatch(r"[0-9]{4,20}", p["conta"]):
        erros.append("'site.pagamentos.conta' deve ter só o número da conta do Mercado Pago, que o servidor mostra.")
    if not chaves_pix.nome_no_codigo(p["titular"], 25):
        erros.append("'site.pagamentos.titular' precisa do nome que o app do banco mostra para quem doa.")
    if len(selos_pix(site)) > SELOS_MAX or not all(SELO_PIX.fullmatch(selo) for selo in selos_pix(site)):
        erros.append("'site.pagamentos.selos_pix' só pode ter os selos que o painel grava no teste do PIX automático. "
                     "Refaça o teste no painel.")
    if not selos_pix(site):
        avisos.append("O destino do PIX automático não está travado. No painel, em PIX automático, refaça o teste de "
                      "R$ 1,00: depois dele o site só mostra PIX que vá para a chave conferida.")


def conferir_doacao(c, cid, site):
    """Vaquinha aberta precisa de pelo menos um jeito de doar: o PIX automático, a chave PIX ou os dois."""
    comum = any((c.get("pix") or {}).values())
    if comum:
        conferir_pix(c, cid)
    if automatica(c):
        if not servidor(site):
            erros.append(f"Campanha '{cid}': o PIX automático está ligado, mas falta conectar o servidor de pagamentos "
                         "(bloco 'site.pagamentos').")
        if len(cid) > ID_MAX:
            erros.append(f"Campanha '{cid}': o id tem {len(cid)} letras; com o PIX automático, ele pode ter até {ID_MAX}.")
        if c.get("exemplo"):   # exemplo não passa pela trava (veja conferir_pix)
            erros.append(f"Campanha '{cid}' está marcada como exemplo, mas o PIX automático está ligado. "
                         "Se a campanha é real, apague a linha \"exemplo\": true. Se é só exemplo, desligue o PIX automático.")
    elif not comum:
        erros.append(f"Campanha '{cid}': falta dizer como doar. Ligue o PIX automático (bloco 'mercadopago', com \"ligado\": true) "
                     "ou preencha o bloco 'pix' (chave, titular e cidade).")


def conferir_pix(c, cid):
    """Chave com formato e dígitos certos; vai para o site já no formato que os bancos usam."""
    pix = c["pix"]
    for campo in ("chave", "titular", "cidade"):
        if not (pix.get(campo) or "").strip():
            erros.append(f"Campanha '{cid}': falta 'pix.{campo}'.")
    if pix.get("chave"):
        try:
            _, chave, notas = chaves_pix.conferir(pix["chave"])
        except ValueError as erro:
            erros.append(f"Campanha '{cid}', chave PIX: {erro}")
        else:
            pix["chave"] = chave
            if not c.get("exemplo"):
                avisos.extend(f"Campanha '{cid}', chave PIX: {nota}" for nota in notas)
            elif not chave.endswith(DOMINIO_DE_EXEMPLO):
                # Exemplo não passa pela trava. Sem esta regra, bastaria marcar uma campanha como
                # exemplo para publicar uma chave trocada sem ninguém conferir.
                erros.append(f"Campanha '{cid}' está marcada como exemplo, mas a chave PIX é de verdade: {chave}. "
                             f"Se a campanha é real, apague a linha \"exemplo\": true. Se é só exemplo, use a "
                             f"chave sua-chave-pix{DOMINIO_DE_EXEMPLO}.")
    if pix.get("titular") and not chaves_pix.nome_no_codigo(pix["titular"], 25):
        erros.append(f"Campanha '{cid}': 'pix.titular' precisa ter letras.")


def conferir_formatos(site, campanhas):
    """Primeira passada: cada campo tem o tipo certo? Só depois o conteúdo é conferido."""
    for campo in ("whatsapp", "meta_pixel"):   # só números: sem aspas também serve
        if isinstance(site.get(campo), int) and not isinstance(site[campo], bool):
            site[campo] = str(site[campo])
    if conferir_formato(site, FORMATO_SITE, "Bloco 'site'"):
        conferir_formato(site.get("pagamentos") or {}, FORMATO_PAGAMENTOS, "Bloco 'site', pagamentos")
    for n, c in enumerate(campanhas, 1):
        onde = f"Campanha '{c['id']}'" if isinstance(c.get("id"), str) else f"Campanha nº {n}"
        if not conferir_formato(c, FORMATO_CAMPANHA, onde):
            continue
        conferir_formato(c.get("pix") or {}, FORMATO_PIX, f"{onde}, pix")
        conferir_formato(c.get("mercadopago") or {}, FORMATO_MERCADOPAGO, f"{onde}, mercadopago")
        conferir_formato(c.get("anuncio") or {}, FORMATO_ANUNCIO, f"{onde}, anuncio")
        for i, gasto in enumerate(c.get("uso_do_dinheiro") or [], 1):
            conferir_formato(gasto, FORMATO_GASTO, f"{onde}, uso_do_dinheiro nº {i}")


def conferir(dados):
    site = dados.get("site") if isinstance(dados, dict) else None
    if not isinstance(site, dict):
        erros.append("Falta o bloco 'site' em dados/campanhas.json.")
        return
    campanhas = dados.get("campanhas") or []
    if not isinstance(campanhas, list) or not all(isinstance(c, dict) for c in campanhas):
        erros.append("'campanhas' deve ser uma lista [ ] com um bloco { } para cada vaquinha.")
        return
    conferir_formatos(site, campanhas)
    if erros:
        return

    for campo in ("nome", "slogan"):
        if not (site.get(campo) or "").strip():
            erros.append(f"Falta 'site.{campo}' em dados/campanhas.json.")
    minimo = site.get("doacao_minima", MINIMO_PADRAO)
    if not minimo or minimo < 1:
        erros.append("'site.doacao_minima' deve ser um número a partir de 1 (ex.: 20).")
    elif any(v < minimo for v in site.get("valores_sugeridos") or VALORES_PADRAO):
        avisos.append("Alguns 'valores_sugeridos' estão abaixo da doação mínima e não aparecem no site.")
    conferir_enderecos(site, campanhas)
    conferir_pagamentos(site)
    conferir_foto("img/icone.svg", "Ícone do site")
    if site.get("meta_pixel") and not re.fullmatch(r"[0-9]{6,20}", site["meta_pixel"].strip()):
        erros.append("'site.meta_pixel' deve ter só os números do Pixel (Gerenciador de Eventos da Meta).")
    if site.get("meta_pixel") and not (site.get("responsavel") or "").strip():
        avisos.append("O Pixel da Meta está ligado e 'site.responsavel' está vazio. A LGPD (art. 9º) pede o nome de "
                      "quem responde pelos dados. Ele aparece só na página Privacidade.")
    if site.get("meta_verificacao") and not re.fullmatch(r"[A-Za-z0-9_-]{6,80}", site["meta_verificacao"].strip()):
        erros.append("'site.meta_verificacao' deve ter só o código da meta-tag (o que vem dentro de content=\"...\").")
    imagem = site.get("imagem_compartilhar")
    if imagem and not foto_aceita_na_previa(imagem):
        avisos.append("'site.imagem_compartilhar' precisa ser JPG ou PNG: Facebook e WhatsApp não mostram SVG.")
    conferir_foto(imagem, "Imagem de compartilhamento")

    vistos = set()
    for c in campanhas:
        cid = c.get("id") or ""
        if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", cid):
            erros.append(f"id inválido: {cid!r}. Use só letras minúsculas sem acento, números e hífen "
                         "(ex.: telhado-dona-maria).")
            continue
        if cid in vistos:
            erros.append(f"id repetido: {cid!r}.")
        vistos.add(cid)
        for campo in ("titulo", "resumo", "capa", "meta", "arrecadado", "atualizado_em", "criada_em"):
            if c.get(campo) in (None, ""):
                erros.append(f"Campanha '{cid}': falta '{campo}'.")
        if c.get("meta") == 0:
            erros.append(f"Campanha '{cid}': 'meta' deve ser maior que zero.")
        if (c.get("atualizado_em") or "") > hoje().isoformat():
            avisos.append(f"Campanha '{cid}': 'atualizado_em' está no futuro ({c['atualizado_em']}).")
        status = c.get("status", "aberta")
        if status not in ("aberta", "encerrada"):
            erros.append(f"Campanha '{cid}': status deve ser 'aberta' ou 'encerrada'.")
        if status == "aberta":
            conferir_doacao(c, cid, site)
        conferir_foto(c.get("capa"), f"Campanha '{cid}'")
        conferir_anuncio(c, cid)
        if c.get("exemplo"):
            avisos.append(f"Campanha '{cid}' é de exemplo: apague-a antes de divulgar o site.")


def conferir_dependencias():
    """As letras e a biblioteca do QR code continuam iguais às baixadas?"""
    lista = baixar_dependencias.ler_lista().get("arquivos")
    faltam = [f for f in ASSETS_PUBLICOS if not (RAIZ / f).is_file()]
    if not lista or faltam:
        erros.append("Faltam as letras ou a biblioteca do QR code. Rode uma vez: "
                     "python ferramentas/baixar_dependencias.py")
        return
    problemas = baixar_dependencias.conferir_arquivos(lista)
    if problemas:
        erros.extend(problemas)
        erros.append("Se não foi você que mexeu nesses arquivos, passe o antivírus no computador. "
                     "Para trazer os originais de volta: python ferramentas/baixar_dependencias.py")


# ---------------------------------------------------------------- trava: para onde vai o dinheiro

# Nome, onde o dinheiro cai e de quem é a conta, como ficam em dados/chaves-pix-conferidas.json.
DESTINOS = [("PIX", "chave", "titular"), ("PIX automático", "automatico", "automatico_titular")]


def chaves_publicadas(site, campanhas):
    """Para onde vai o dinheiro de cada vaquinha: id -> chave PIX, conta do PIX automático e titulares (só campanhas
    abertas e de verdade)."""
    publicadas = {}
    for c in campanhas:
        if not esta_aberta(c) or c.get("exemplo"):
            continue
        publicadas[c["id"]] = destino = {}
        if tem_chave(c):
            destino.update(chave=c["pix"]["chave"], titular=c["pix"]["titular"].strip())
        if automatica(c):
            p, travado = site["pagamentos"], ", ".join(selos_pix(site))
            destino.update(automatico=f"conta {p['conta']} do Mercado Pago, em {p['servidor']}" + f", só com o selo {travado}" * bool(travado),
                           automatico_titular=p["titular"])
    return publicadas


def destinos(publicada):
    """[(nome, onde, titular)] de um item de chaves_publicadas(), para mostrar e comparar."""
    return [(nome, publicada[onde], publicada.get(quem)) for nome, onde, quem in DESTINOS if publicada.get(onde)]


def conferir_trava(site, campanhas, confirmar):
    """Conta nova ou trocada não vai para o site sem alguém conferir.
    É a defesa contra o golpe mais comum: trocar a chave PIX sem ninguém notar."""
    try:
        conferidas = json.loads(TRAVA_PIX.read_text(encoding="utf-8"))["campanhas"]
        if not isinstance(conferidas, dict) or not all(isinstance(v, dict) for v in conferidas.values()):
            raise ValueError
    except FileNotFoundError:
        conferidas = {}
    except (ValueError, KeyError, TypeError):
        erros.append(f"dados/{TRAVA_PIX.name} está com defeito. Confira as chaves PIX no app do banco e a conta do PIX "
                     "automático com quem recebe, apague esse arquivo e rode: python gerar.py --confirmar-pix")
        return
    publicadas = chaves_publicadas(site, campanhas)
    pendentes = []
    for cid, atual in publicadas.items():
        antes = {nome: (onde, quem) for nome, onde, quem in destinos(conferidas.get(cid) or {})}
        pendentes += [(cid, nome, (onde, quem), antes.get(nome)) for nome, onde, quem in destinos(atual)
                      if antes.get(nome) != (onde, quem)]
    if not pendentes:
        return
    if not confirmar:
        for cid, nome, (onde, quem), antes in pendentes:
            if antes:
                erros.append(f"Campanha '{cid}': a conta MUDOU ({nome}). Era {antes[0]} ({antes[1]}); agora é {onde} ({quem}).")
            else:
                erros.append(f"Campanha '{cid}': conta ainda não conferida ({nome}): {onde} ({quem}).")
        como_testar = []
        if any(nome == "PIX" for _, nome, _, _ in pendentes):
            como_testar.append("faça um PIX de R$ 0,01 para cada chave acima e veja se o app do banco mostra o mesmo nome")
        if any(nome != "PIX" for _, nome, _, _ in pendentes):
            como_testar.append(f"abra {servidor(site)} e confirme com quem recebe se a conta que aparece é a dela")
        erros.append("Se não foi você que mudou, PARE: alguém pode ter mexido no arquivo para desviar as doações. "
                     "Se pediram a troca por mensagem, ligue para a pessoa antes: pode ser um WhatsApp clonado. "
                     f"Se está tudo certo, {'; '.join(como_testar)}. Depois rode: python gerar.py --confirmar-pix")
        return
    for cid, nome, (onde, quem), _ in pendentes:
        conferidas[cid] = {**publicadas[cid], "conferida_em": hoje().isoformat()}
        print(f"Conta marcada como conferida em '{cid}' ({nome}): {onde} ({quem})")
    TRAVA_PIX.write_text(json.dumps({
        "sobre": "Chaves PIX e contas do PIX automático já conferidas. Feito por gerar.py --confirmar-pix: não edite à mão.",
        "campanhas": conferidas,
    }, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- pasta publicar/

def cabecalhos_http(site):
    """Arquivo _headers: a Cloudflare e a Netlify leem e mandam junto com cada página."""
    # preload só com hsts_preload: true, porque entrar na lista dos navegadores é difícil de desfazer.
    hsts = ("max-age=63072000; includeSubDomains; preload" if site.get("hsts_preload") is True
            else "max-age=31536000; includeSubDomains")
    linhas = [
        "# Cabeçalhos de segurança. Feito por gerar.py: não edite à mão.",
        "/*",
        f"  Content-Security-Policy: {politica(site, cabecalho=True, com_servidor='auto' in FORMAS)}",
        f"  Strict-Transport-Security: {hsts}",
        "  X-Content-Type-Options: nosniff",
        "  X-Frame-Options: DENY",
        "  Referrer-Policy: strict-origin-when-cross-origin",
        f"  Permissions-Policy: {PERMISSOES}",
        "  Cross-Origin-Opener-Policy: same-origin",
        "  X-Permitted-Cross-Domain-Policies: none",
        "",
        "# no-transform: a hospedagem não pode mexer no HTML (embaralhar e-mails, pôr scripts dela).",
        *(linha for caminho in ("/", "/index.html", "/privacidade", "/privacidade.html", "/c/*")
          for linha in (caminho, "  Cache-Control: public, max-age=0, must-revalidate, no-transform")),
        "",
        "# Os arquivos de assets/ mudam de endereço (?v=...) quando mudam por dentro.",
        "/assets/*",
        "  Cross-Origin-Resource-Policy: same-origin",
        "  Cache-Control: public, max-age=31536000, immutable",
        "",
        "/img/*",
        "  Cross-Origin-Resource-Policy: same-origin",
        "  Content-Security-Policy: sandbox",
        "",
        "# Só o painel conversa com o GitHub, e o navegador não guarda cópia dele.",
        f"/{PASTA_DO_PAINEL}/*",
        "  ! Content-Security-Policy",
        f"  Content-Security-Policy: {politica(site, cabecalho=True, do_painel=True)}",
        "  Cache-Control: no-store",
        "  X-Robots-Tag: noindex",
    ]
    return "\n".join(linhas) + "\n"


def robots_txt(site):
    linhas = ["User-agent: *", "Allow: /"]
    if endereco_oficial(site):
        linhas += ["", f"Sitemap: {endereco_oficial(site)}sitemap.xml"]
    return "\n".join(linhas) + "\n"


def sitemap_xml(site, campanhas):
    """Ajuda o Google a achar o site verdadeiro antes de uma cópia."""
    base = endereco_oficial(site)
    enderecos = [(base, None)]
    enderecos += [(f"{base}c/{c['id']}/", ler_data(c.get("atualizado_em")))
                  for c in campanhas if not c.get("exemplo")]
    enderecos.append((base + "privacidade.html", None))
    linhas = ['<?xml version="1.0" encoding="UTF-8"?>',
              '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for endereco, data in enderecos:
        mudou = f"<lastmod>{data.isoformat()}</lastmod>" if data else ""
        linhas.append(f"  <url><loc>{e(endereco)}</loc>{mudou}</url>")
    return "\n".join(linhas + ["</urlset>"]) + "\n"


def security_txt(site):
    """Padrão RFC 9116: quem achar uma falha ou uma cópia do site sabe para quem avisar."""
    canais = []
    email = (site.get("email") or "").strip()
    if email:
        canais.append(f"Contact: mailto:{email}")
    canais += [f"Contact: {c['url']}" for c in contatos(site) if c["url"]]
    if not canais:
        return ""
    # Vale uns 11 meses. A data só muda uma vez por mês, para o arquivo não mudar todo dia à toa.
    dia = hoje()
    validade = datetime.date(dia.year + (dia.month > 1), (dia.month - 2) % 12 + 1, 1)
    linhas = ["# Achou uma falha de segurança ou uma cópia deste site? Avise:", *canais,
              f"Expires: {validade.isoformat()}T00:00:00Z", "Preferred-Languages: pt, en"]
    if endereco_oficial(site):
        linhas.append(f"Canonical: {endereco_oficial(site)}.well-known/security.txt")
    return "\n".join(linhas) + "\n"


def doacoes_json(site, campanhas):
    """O servidor de pagamentos lê esta lista antes de fazer cada PIX: para vaquinha que não está nela, ele não faz. O
    mínimo vai em centavos."""
    abertas = {c["id"]: c["titulo"].strip() for c in campanhas if ao_vivo(c)}
    return json.dumps({"minimo": round(valor_minimo(site) * 100), "abertas": abertas}, ensure_ascii=False) + "\n"


def imagens_do_site(site, campanhas):
    """Só as fotos que alguma página mostra. O resto de img/ não vai para o ar."""
    usadas = ["img/icone.svg", site.get("imagem_compartilhar"), *(c.get("capa") for c in campanhas)]
    return sorted({rel.lstrip("/") for rel in usadas if rel})


def trocar_pasta(nova, destino):
    """Põe a pasta nova no lugar da antiga de uma vez, para nunca existir um site pela metade."""
    velha = destino.with_name(destino.name + ".velho")
    if velha.exists():
        shutil.rmtree(velha)
    try:
        if destino.exists():
            destino.rename(velha)
        nova.rename(destino)
    except OSError:
        # Windows: outra janela está usando a pasta. Copia por cima e apaga o que sobrou.
        shutil.copytree(nova, destino, dirs_exist_ok=True)
        for arquivo in sorted(destino.rglob("*"), reverse=True):
            if not (nova / arquivo.relative_to(destino)).exists():
                arquivo.rmdir() if arquivo.is_dir() else arquivo.unlink()
        shutil.rmtree(nova, ignore_errors=True)
    shutil.rmtree(velha, ignore_errors=True)


def montar_publicar(site, campanhas):
    """Refaz publicar/ do zero. Devolve quantos arquivos ela tem."""
    nova = PASTA_PUBLICAR.with_name(PASTA_PUBLICAR.name + ".novo")
    if nova.exists():
        shutil.rmtree(nova)
    gravados = []

    def gravar(rel, conteudo):
        destino = nova / rel
        destino.parent.mkdir(parents=True, exist_ok=True)
        # Bytes, e não texto: o arquivo sai igual no Windows e no Linux (o monitor compara byte a byte).
        destino.write_bytes(conteudo.encode("utf-8") if isinstance(conteudo, str) else conteudo)
        gravados.append(rel)

    for rel in ASSETS_PUBLICOS:
        gravar(rel, (RAIZ / rel).read_bytes())
    for rel in imagens_do_site(site, campanhas):
        if rel in IMAGENS:
            gravar(rel, IMAGENS[rel])

    def imagem_do_link(chave, rel):
        arquivo = imagem_do_anuncio(chave, "link")
        if arquivo:
            gravar(rel, limpar_imagens.limpar(arquivo.read_bytes(), arquivo.name)[0])
        return bool(arquivo)

    imagem_do_link("_site", "compartilhar.jpg")
    for c in campanhas:
        tem_imagem = imagem_do_link(c["id"], f"c/{c['id']}/compartilhar.jpg")
        gravar(f"c/{c['id']}/index.html", pagina_campanha(c, site, imagem_link=tem_imagem))
    gravar("index.html", pagina_inicial(site, campanhas))
    gravar("privacidade.html", pagina_privacidade(site))
    gravar("404.html", pagina_404(site))
    gravar(f"{PASTA_DO_PAINEL}/index.html", pagina_painel(site))
    gravar("doacoes.json", doacoes_json(site, campanhas))
    gravar("_headers", cabecalhos_http(site))
    gravar("robots.txt", robots_txt(site))
    if endereco_oficial(site):
        gravar("sitemap.xml", sitemap_xml(site, campanhas))
    if security_txt(site):
        gravar(".well-known/security.txt", security_txt(site))
    trocar_pasta(nova, PASTA_PUBLICAR)
    return len(gravados)


# ---------------------------------------------------------------- principal

def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")  # emoji no título não pode derrubar o gerador
    opcoes = ("--sem-imagens", "--so-previa", "--refazer-imagens", "--confirmar-pix")
    estranhas = [a for a in argv if a not in opcoes]
    if estranhas:
        print(f"Opção desconhecida: {' '.join(estranhas)}. Use {', '.join(opcoes[:-1])} ou {opcoes[-1]}.")
        return 2

    try:
        dados = json.loads(DADOS.read_text(encoding="utf-8"))
    except json.JSONDecodeError as erro:
        print(f"ERRO: dados/campanhas.json tem um erro de digitação na linha {erro.lineno}, "
              f"coluna {erro.colno}: {erro.msg}")
        return 1

    conferir(dados)
    conferir_dependencias()
    if not erros:
        conferir_trava(dados["site"], dados.get("campanhas") or [], "--confirmar-pix" in argv)
    if erros:
        print("Nada foi gerado. Corrija primeiro:")
        for m in erros:
            print("  - " + m)
        return 1

    for chave, arquivo in (("css", "assets/estilo.css"), ("js", "assets/site.js"),
                           ("painel_css", "assets/painel.css"), ("painel_js", "assets/painel.js"),
                           ("anuncio", "assets/anuncio.css"), ("fontes", "assets/fontes/fontes.css"),
                           ("qr", QR_JS)):
        VERSAO[chave] = hashlib.md5((RAIZ / arquivo).read_bytes()).hexdigest()[:8]

    site = dados["site"]
    campanhas = dados.get("campanhas") or []
    FORMAS.clear()
    FORMAS.update(formas_do_site(site, campanhas))

    refeitas = preparar_anuncios(site, campanhas, sem_imagens="--sem-imagens" in argv,
                                 refazer="--refazer-imagens" in argv, so_previa="--so-previa" in argv)
    quantos = montar_publicar(site, campanhas)
    (PASTA_ANUNCIOS / "index.html").write_text(pagina_kit(site, campanhas), encoding="utf-8")

    print(f"Pronto: o site está em publicar/ ({len(campanhas)} campanha(s), {quantos} arquivos). "
          "Só essa pasta vai para o ar.")
    for cid, publicada in chaves_publicadas(site, campanhas).items():
        for nome, onde, quem in destinos(publicada):
            print(f"  {nome} de '{cid}': {onde} ({quem})")
    canais = [c["url"] for c in contatos(site) if c["url"]] + [site["email"]] * bool(site.get("email"))
    if canais:
        print(f"  Contatos no site: {', '.join(canais)}")
    if LIMPEZA:
        print(f"Dados escondidos tirados de {len(LIMPEZA)} foto(s):")
        for rel, tirados in sorted(LIMPEZA.items()):
            print(f"  {rel}: {', '.join(tirados)}")
    refeitas_txt = f" ({refeitas} imagem(ns) refeita(s))" if refeitas else ""
    print(f"Kit de anúncios: anuncios/index.html{refeitas_txt}.")
    for m in avisos:
        print("  Aviso: " + m)
    return 0


if __name__ == "__main__":
    sys.exit(main())
