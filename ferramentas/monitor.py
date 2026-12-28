#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Vigia do site: confere se o que está no ar é exatamente o que você publicou.

  python ferramentas/monitor.py               confere o endereço que está em dados/campanhas.json
  python ferramentas/monitor.py --parecidos   procura também domínios parecidos com o seu
  python ferramentas/monitor.py --janela      abre uma janela se achar algo grave (para rodar agendado)
  python ferramentas/monitor.py --provar-pix  pede também um PIX de R$ 1,00, sem pagar, e vê para quem ele iria
  python ferramentas/monitor.py --url http://localhost:8768    confere a prévia no seu computador

No endereço gratuito do GitHub o cliente publica sozinho, pelo painel. Rode antes, para ter aqui a versão dele:
python ferramentas/publicar_github.py --trazer. Lá, o próprio GitHub também faz esta conferência, quatro vezes por dia.

O que ele olha:
  - cada arquivo do site, byte a byte, contra a pasta publicar/;
  - a chave PIX e o servidor do PIX automático de cada campanha, contra dados/chaves-pix-conferidas.json;
  - se o servidor do PIX automático responde e se recebe mesmo na conta do Mercado Pago que foi conferida;
  - se quem chega pelo aplicativo do Facebook recebe a mesma página que os outros;
  - cabeçalhos de segurança, certificado, https, security.txt e DNS (no endereço gratuito do
    GitHub, os cabeçalhos e o DNS são dele: não há o que conferir).

Termina com 0 (nada grave), 1 (algo grave) ou 2 (não deu para conferir).
O último resultado fica em dados/monitor-ultimo.txt: agendado, ele roda sem abrir nada na tela.
Ele só lê páginas públicas, menos no --provar-pix. As consultas de DNS vão para cloudflare-dns.com ou dns.google.
"""
import argparse
import binascii
import concurrent.futures
import datetime
import hashlib
import html.parser
import http.client
import json
import os
import pathlib
import re
import secrets
import socket
import ssl
import subprocess
import sys
import time
import urllib.parse
import warnings

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from ferramentas import servidor  # noqa: E402  (lê o arquivo _headers do mesmo jeito)

PUBLICAR = RAIZ / "publicar"
DADOS = RAIZ / "dados" / "campanhas.json"
TRAVA_PIX = RAIZ / "dados" / "chaves-pix-conferidas.json"
ESTADO = RAIZ / "dados" / "monitor-estado.json"
ULTIMO = RAIZ / "dados" / "monitor-ultimo.txt"
SINCRONIZADO = RAIZ / "dados" / "sincronizado.json"
LIMITE = 30 * 1024 * 1024

# Um golpista pode mostrar a página certa para quase todos e a falsa só para quem vem do anúncio.
VISITANTES = {
    "computador": {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                      "Chrome/143.0.0.0 Safari/537.36"},
    "facebook": {
        "User-Agent": "Mozilla/5.0 (Linux; Android 14; SM-A145M; wv) AppleWebKit/537.36 (KHTML, like Gecko) "
                      "Version/4.0 Chrome/143.0.0.0 Mobile Safari/537.36 [FB_IAB/FB4A;FBAV/540.0.0.0.0;]",
        "Referer": "https://l.facebook.com/"},
}
# Recursos da Cloudflare que mexem no HTML: marca que deixam na página -> nome e onde desligar.
INTROMETIDOS = {
    b"cloudflareinsights.com": "Web Analytics (Web Analytics > Manage site > Disable)",
    b"/cdn-cgi/l/email-protection": "Email Address Obfuscation (Security > Settings)",
    b"email-decode.min.js": "Email Address Obfuscation (Security > Settings)",
    b"rocket-loader": "Rocket Loader (Speed > Settings > Content Optimization)",
    b"/cdn-cgi/challenge-platform/": "detecção de robôs por JavaScript (Security > Settings)",
}
# Endereço gratuito do GitHub: o DNS, o certificado e o https são dele, não há o que ajustar.
GITHUB = ".github.io"
# Nestes endereços gratuitos qualquer nome responde no DNS: só abrindo a página se sabe se o site existe.
GRATUITOS = (GITHUB, ".vercel.app", ".netlify.app")


class SemResposta(Exception):
    pass


class Relatorio:
    def __init__(self):
        self.linhas = []

    def certo(self, texto):
        self.linhas.append(("ok", texto))

    def atencao(self, texto):
        self.linhas.append(("atenção", texto))

    def alerta(self, texto):
        self.linhas.append(("ALERTA", texto))

    def de(self, nivel):
        return [t for n, t in self.linhas if n == nivel]


# ---------------------------------------------------------------- pedidos

class Resposta:
    def __init__(self, status, cabecalhos, corpo, url):
        self.status, self.cabecalhos, self.corpo, self.url = status, cabecalhos, corpo, url

    def cabecalho(self, nome):
        return ", ".join(self.cabecalhos.get(nome.lower(), []))


def conectar_https(host, porta=443):
    """Conexão com certificado conferido.

    O Windows só baixa o certificado de uma autoridade quando um programa dele precisa, e o Python não
    pede: um site em ordem pareceria inválido. Nesse caso o curl do Windows abre o endereço uma vez, o
    sistema busca (ou não) a autoridade, e a conferência é refeita aqui do mesmo jeito.
    """
    for tentativa in (1, 2):
        s = socket.create_connection((host, porta), timeout=15)
        try:
            return ssl.create_default_context().wrap_socket(s, server_hostname=host)
        except ssl.SSLCertVerificationError as erro:
            s.close()
            if tentativa == 2 or erro.verify_code != 20 or sys.platform != "win32":
                raise
            curl = pathlib.Path(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "curl.exe")
            try:
                subprocess.run([str(curl), "-s", "-o", "NUL", "--max-time", "20", "--ssl-revoke-best-effort",
                                f"https://{host}:{porta}/"], check=False, timeout=30,
                               creationflags=subprocess.CREATE_NO_WINDOW)
            except (OSError, subprocess.SubprocessError):
                raise erro from None
        except OSError:
            s.close()
            raise


def _pedir(url, visitante, saltos, extras, corpo):
    p = urllib.parse.urlsplit(url)
    if p.scheme == "https":
        con = http.client.HTTPSConnection(p.hostname, p.port, timeout=15)
        con.sock = conectar_https(p.hostname, p.port or 443)
    else:
        con = http.client.HTTPConnection(p.hostname, p.port, timeout=15)
    try:
        con.request("GET" if corpo is None else "POST", (p.path or "/") + (f"?{p.query}" if p.query else ""), corpo,
                    headers={"Accept-Encoding": "identity", **VISITANTES[visitante], **(extras or {})})
        r = con.getresponse()
        recebido = r.read(LIMITE)
        cabecalhos = {}
        for nome, valor in r.getheaders():
            cabecalhos.setdefault(nome.lower(), []).append(valor)
    finally:
        con.close()
    destino = urllib.parse.urljoin(url, (cabecalhos.get("location") or [""])[0])
    if r.status in (301, 302, 303, 307, 308) and saltos and corpo is None and urllib.parse.urlsplit(destino)[:2] == p[:2]:
        return _pedir(destino, visitante, saltos - 1, extras, None)
    return Resposta(r.status, cabecalhos, recebido, url)


def pedir(url, visitante="computador", saltos=3, extras=None, tentativas=3, corpo=None):
    """GET que só segue redirecionamento dentro do mesmo site. Com corpo, vira um POST."""
    for n in range(tentativas):
        try:
            return _pedir(url, visitante, saltos, extras, corpo)
        except (OSError, http.client.HTTPException) as erro:
            ultimo = erro
            if isinstance(erro, ssl.SSLCertVerificationError):
                break
            time.sleep(n)
    raise SemResposta(f"{type(ultimo).__name__}: {ultimo}")


def consultar_dns(nome, tipo):
    """Pergunta ao DNS por https. Devolve (respostas, assinado por DNSSEC, dono da zona)."""
    ultimo = None
    for servico in ("https://cloudflare-dns.com/dns-query", "https://dns.google/resolve"):
        try:
            r = pedir(f"{servico}?name={urllib.parse.quote(nome)}&type={tipo}", tentativas=2,
                      extras={"Accept": "application/dns-json"})
            d = json.loads(r.corpo)
        except (SemResposta, ValueError) as erro:
            ultimo = erro
            continue
        numero = {"A": 1, "NS": 2, "SOA": 6, "MX": 15, "TXT": 16, "CAA": 257}[tipo]
        dados = [a["data"].strip() for a in d.get("Answer", []) if a["type"] == numero]
        zona = next((a["name"].rstrip(".") for parte in ("Answer", "Authority") for a in d.get(parte, [])
                     if a["type"] == 6), "")
        return dados, bool(d.get("AD")), zona
    raise SemResposta(f"DNS: {ultimo}")


# ---------------------------------------------------------------- arquivos

def endereco_do_arquivo(rel):
    if rel == "404.html":
        return f"/pagina-que-nao-existe-{secrets.token_hex(4)}"
    return "/" + (rel[:-len("index.html")] if rel == "index.html" or rel.endswith("/index.html") else rel)


def sem_intrometidos(corpo):
    """Tira os scripts que a própria Cloudflare acrescenta, para comparar o resto."""
    return re.sub(rb"<script\b[^>]*>.*?</script>\s*",
                  lambda m: b"" if any(marca in m.group() for marca in INTROMETIDOS) else m.group(),
                  corpo, flags=re.S)


def no_endereco_do_github(base):
    return (urllib.parse.urlsplit(base).hostname or "").endswith(GITHUB)


def arquivos_daqui():
    return {p.relative_to(PUBLICAR).as_posix(): p.read_bytes()
            for p in sorted(PUBLICAR.rglob("*")) if p.is_file() and p.name != "_headers"}


def outra_versao_no_ar(base):
    """O cliente publicou depois da última vez que os dados dele foram trazidos para este computador?"""
    if not no_endereco_do_github(base) or not SINCRONIZADO.is_file():
        return False
    from ferramentas import no_github
    try:
        daqui = json.loads(SINCRONIZADO.read_text(encoding="utf-8"))["versao"]
        host = urllib.parse.urlsplit(base).hostname
        no_ar, _ = no_github.versao_no_ar(no_github.Api(f"{host[:-len(GITHUB)]}/{host}"))
    except (ValueError, KeyError, TypeError, no_github.Parar):
        return False
    return bool(no_ar) and no_ar != daqui


def conferir_arquivos(base, locais, rel):
    """Compara cada arquivo no ar com o de publicar/. Devolve as respostas das páginas."""
    def buscar(item):
        nome, visitante = item
        try:
            return item, pedir(base + endereco_do_arquivo(nome), visitante)
        except SemResposta as erro:
            return item, erro

    pedir(base + "/")   # se o site estiver fora do ar, para aqui
    feito_no_github = no_endereco_do_github(base)
    # Páginas e códigos são pedidos duas vezes: como computador e como o aplicativo do Facebook.
    pedidos = [(nome, "computador") for nome in locais]
    pedidos += [(nome, "facebook") for nome in locais if nome.endswith((".html", ".js"))]
    with concurrent.futures.ThreadPoolExecutor(8) as varios:
        respostas = dict(varios.map(buscar, pedidos))

    def situacao(nome, r):
        """Compara uma resposta com o arquivo de publicar/. Devolve (situação, detalhe)."""
        if isinstance(r, SemResposta):
            return "mudo", f"não respondeu: {r}"
        if r.status != (404 if nome == "404.html" else 200):
            para = r.cabecalho("location")
            return "falta", f"manda para {para}" if para else f"resposta {r.status}"
        # A imagem da prévia do link é feita na hora, e cada navegador a grava um pouco diferente.
        if r.corpo == locais[nome] or (nome.endswith("compartilhar.jpg") and feito_no_github
                                       and r.corpo.startswith(b"\xff\xd8\xff")):
            return "igual", ""
        culpados = "; ".join(sorted({n for marca, n in INTROMETIDOS.items()
                                     if marca in r.corpo and marca not in locais[nome]}))
        if culpados and sem_intrometidos(r.corpo).split() == locais[nome].split():
            return "cloudflare", culpados
        return "diferente", f"a Cloudflare mexeu nela: desligue {culpados}" if culpados else ""

    achados = {"igual": [], "diferente": [], "falta": [], "cloudflare": [], "mudo": []}
    for nome in locais:
        como, detalhe = situacao(nome, respostas[nome, "computador"])
        so_facebook = ""
        if como == "igual" and (nome, "facebook") in respostas:
            como, detalhe = situacao(nome, respostas[nome, "facebook"])
            so_facebook = "só para quem vem do Facebook" if como != "igual" else ""
        notas = "; ".join(filter(None, (so_facebook, detalhe)))
        achados[como].append("/" + nome + (f" ({notas})" if notas else ""))
    if len(achados["igual"]) == len(locais):
        rel.certo(f"Os {len(locais)} arquivos no ar são idênticos aos de publicar/, também para quem vem do Facebook.")
    if achados["cloudflare"]:
        rel.atencao(f"A Cloudflare acrescenta código em {', '.join(achados['cloudflare'])}. Desligue o que está entre parênteses.")
    if achados["mudo"]:
        rel.atencao(f"Sem resposta: {', '.join(achados['mudo'])}. Rode de novo daqui a pouco.")
    pulados = [f for f in achados["falta"] if f.startswith("/.well-known/")]
    if pulados:
        rel.atencao(f"Não está no ar: {', '.join(pulados)}. A hospedagem pode ter pulado a pasta .well-known.")
    faltam = [f for f in achados["falta"] if f not in pulados]
    if achados["diferente"] or faltam:
        partes = [f"diferentes de publicar/: {', '.join(achados['diferente'])}"] if achados["diferente"] else []
        partes += [f"não abriram como deviam: {', '.join(faltam)}"] if faltam else []
        rel.alerta(f"Arquivos no ar {'; '.join(partes)}. Se você gerou o site de novo e ainda não publicou, "
                   "publique e rode o monitor outra vez. Se não foi isso, alguém pode ter mexido no site: "
                   "siga \"SE ALGO DER ERRADO\" no SEGURANCA.txt.")
    return {chave: r for chave, r in respostas.items() if isinstance(r, Resposta) and chave[0].endswith(".html")}


# ---------------------------------------------------------------- PIX

LINK_DE_PAGAMENTO = re.compile(r"infinitepay|mpago|mercadopago|pagseguro|pagbank|picpay|paypal", re.I)
# Como a conta do PIX automático fica escrita em dados/chaves-pix-conferidas.json (chaves_publicadas, no gerar.py).
CONTA_AUTOMATICA = re.compile(r"conta (\d+) do Mercado Pago, em (https://[^\s,]+)(?:, só com o selo ([0-9a-f, ]+))?")


class LeitorPix(html.parser.HTMLParser):
    """Tira da página tudo o que diz para onde vai o dinheiro."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.chaves, self.titulares, self.exemplo, self._lendo = set(), set(), False, False
        self.automatica, self.servidores, self.links = False, set(), set()

    def handle_starttag(self, tag, atributos):
        a = dict(atributos)
        classes = (a.get("class") or "").split()
        if a.get("data-chave") is not None:
            self.chaves.add(a["data-chave"].strip())
            self.titulares.add((a.get("data-titular") or "").strip())
        self.automatica = self.automatica or "data-automatico" in a
        if tag == "meta" and a.get("name") == "servidor-de-pagamentos":
            self.servidores.add((a.get("content") or "").strip())
        # O site não tem link de pagamento: o PIX é feito na própria página. Se aparecer um, alguém pôs.
        if LINK_DE_PAGAMENTO.search(a.get("href") or ""):
            self.links.add(a["href"].strip())
        self.exemplo = self.exemplo or "faixa-exemplo" in classes
        self._lendo = tag == "code" and (a.get("id") == "chave-pix" or "chave-solta" in classes)

    def handle_data(self, texto):
        if self._lendo and texto.strip():
            self.chaves.add(texto.strip())
            self._lendo = False


def separar_campos(texto):
    """Os campos de um código PIX, ou de um pedaço dele: número -> valor. None se algum estiver quebrado ou repetido."""
    campos, i = {}, 0
    while i < len(texto):
        numero, tamanho = texto[i:i + 2], texto[i + 2:i + 4]
        if not re.fullmatch(r"[0-9]{4}", numero + tamanho) or numero in campos or len(texto) < i + 4 + int(tamanho):
            return None
        campos[numero] = texto[i + 4:i + 4 + int(tamanho)]
        i += 4 + int(tamanho)
    return campos


def selo_do_codigo(codigo):
    """A impressão digital da chave PIX que recebe o dinheiro de um código, ou "" se houver qualquer outro destino dentro
    dele. É a mesma conta do seloDoCodigo, no assets/site.js, que explica o porquê de cada recusa."""
    bruto = str(codigo or "").strip().encode("utf-8", "replace")
    if not re.fullmatch(rb"000201.+6304[0-9A-Fa-f]{4}", bruto) or f"{binascii.crc_hqx(bruto[:-4], 0xFFFF):04X}" != bruto[-4:].decode().upper():
        return ""
    leituras = [lida for lida in map(separar_campos, (bruto.decode("latin-1"), bruto.decode("utf-8", "replace"))) if lida]
    chaves = set()
    for campos in leituras:
        contas = [separar_campos(v) or {} for n, v in campos.items() if not (n < "02" or "51" < n < "64")]
        so_a_chave = len(contas) == 1 and contas[0].get("00", "").lower() == "br.gov.bcb.pix" and max(contas[0]) <= "02"
        chaves.add(contas[0].get("01", "").strip().lower() if so_a_chave else "")
    if len(chaves) != 1 or chaves == {""}:
        return ""
    return hashlib.sha256(f"chave PIX {chaves.pop()}".encode("utf-8")).hexdigest()[:32]


def conferir_pix(paginas, rel):
    """Confere para onde vai o dinheiro em cada página. Devolve as contas do PIX automático: servidor -> (número, titular,
    selos das chaves PIX em que o destino está travado)."""
    try:
        conferidas = json.loads(TRAVA_PIX.read_text(encoding="utf-8"))["campanhas"]
    except (OSError, ValueError, KeyError, TypeError):
        conferidas = {}
    if not isinstance(conferidas, dict):
        conferidas = {}
    certas, erradas, exemplos, avisados, automaticas = set(), set(), set(), set(), {}
    for (nome, visitante), r in sorted(paginas.items()):     # "computador" vem antes de "facebook"
        leitor = LeitorPix()
        leitor.feed(r.corpo.decode("utf-8", "replace"))
        partes = nome.split("/")
        cid = partes[1] if len(partes) == 3 and partes[0] == "c" else ""
        if leitor.exemplo:
            exemplos.add(cid)
            continue
        esperado = conferidas.get(cid) if isinstance(conferidas.get(cid), dict) else {}
        onde = f"/{nome}" + (", só para quem vem do Facebook" if visitante == "facebook" else "")
        automatico = CONTA_AUTOMATICA.fullmatch(esperado.get("automatico") or "")
        titular = esperado.get("automatico_titular")
        if leitor.automatica and automatico:
            automaticas[automatico.group(2)] = automatico.group(1), titular, re.findall(r"[0-9a-f]+", automatico.group(3) or "")
        for forma, contas, donos, conta_certa, dono_certo in (
                ("PIX", leitor.chaves, leitor.titulares, esperado.get("chave"), esperado.get("titular")),
                ("PIX AUTOMÁTICO", leitor.servidores if leitor.automatica else (), {titular or "sem conferência"},
                 automatico and automatico.group(2), titular),
                ("LINK DE PAGAMENTO", leitor.links, {"o site não usa link"}, None, None)):
            no_ar = f"{', '.join(sorted(contas))} ({', '.join(sorted(donos))})"
            if not contas or (nome, no_ar) in avisados:
                continue
            if contas == {conta_certa} and donos == {dono_certo}:
                certas.add(cid)
                continue
            if conta_certa:
                rel.alerta(f"CONTA TROCADA ({forma}) em {onde}: no ar está {no_ar}; o certo é {conta_certa} ({dono_certo}). "
                           "TIRE O SITE DO AR AGORA e siga \"SE ALGO DER ERRADO\" no SEGURANCA.txt.")
            else:
                rel.alerta(f"CONTA SEM CONFERÊNCIA ({forma}) em {onde}: {no_ar}. Não está em dados/{TRAVA_PIX.name}.")
            avisados.add((nome, no_ar))
            erradas.add(cid)
    certas -= erradas
    if certas:
        rel.certo(f"Destino do dinheiro certo em {len(certas)} campanha(s): {', '.join(sorted(certas))}.")
    if exemplos:
        rel.atencao(f"Campanha de exemplo no ar: {', '.join(sorted(exemplos))}. Apague antes de divulgar.")
    return automaticas


def conferir_servidor(endereco, conta, titular, selos, rel):
    """O servidor do PIX automático responde, e recebe mesmo na conta que o site mostra?"""
    try:
        r = pedir(endereco + "/conta")
        if r.status in (429, 500, 502, 503, 504):
            raise SemResposta(f"resposta {r.status}")
        s = json.loads(r.corpo)
        if not isinstance(s, dict) or s.get("servidor") != "pagamentos-das-vaquinhas":
            raise ValueError
    except SemResposta as erro:
        rel.alerta(f"O servidor de pagamentos não respondeu ({erro}). Enquanto ele não volta, só recebem as campanhas com chave PIX de "
                   f"reserva. Abra {endereco} e veja a conta da Cloudflare.")
        return
    except ValueError:
        rel.alerta(f"O endereço do servidor de pagamentos respondeu outra coisa: {endereco}. Se o servidor não foi apagado de "
                   "propósito, siga \"SE ALGO DER ERRADO\" no SEGURANCA.txt.")
        return
    if s.get("conta") and s["conta"] != conta:
        rel.alerta(f"CONTA TROCADA (PIX AUTOMÁTICO): o servidor está recebendo na conta nº {s['conta']}, de {s.get('nome') or 'nome não informado'}; "
                   f"a certa é a nº {conta}, de {titular}. Se não foi o dono que trocou, PARE AS DOAÇÕES e siga \"SE ALGO DER ERRADO\" no SEGURANCA.txt.")
    elif not s.get("pronto"):
        rel.alerta(f"O PIX automático está parado: abra {endereco} para ver o que falta arrumar.")
    elif not s.get("conta"):
        rel.atencao("O servidor de pagamentos responde, mas ainda não disse em qual conta do Mercado Pago recebe.")
    else:
        rel.certo(f"PIX automático recebendo na conta certa: nº {conta}, de {titular}.")
    if selos and s.get("chave") and s["chave"] not in selos:
        rel.alerta(f"O último PIX automático ia para outra chave PIX (selo {str(s['chave'])[:8]}), e não para a que foi conferida "
                   f"({', '.join(selo[:8] for selo in selos)}). O site não mostra esse PIX: por enquanto, só recebem as campanhas com chave de "
                   "reserva. Se o dono mudou as chaves PIX dele no Mercado Pago, é só refazer o teste de R$ 1,00 no painel. Se não "
                   "mudou, alguém pode ter entrado na conta da Cloudflare: siga \"SE ALGO DER ERRADO\" no SEGURANCA.txt.")
    if s.get("aviso") != "ok":
        rel.atencao(f"Os avisos do Mercado Pago não estão chegando ao servidor. As doações entram mesmo assim, só que mais devagar. Veja em {endereco}.")


def provar_pix(endereco, base, selos, rel):
    """Pede um PIX de R$ 1,00, igual ao do teste do painel, e vê para qual chave ele iria. Ninguém paga, e ele vence sozinho.
    Um servidor invadido pode mentir quando perguntam a conta; o código do PIX é o que ele entrega para quem doa."""
    pedido = {"vaquinha": "_teste", "valor": 100, "email": f"vigia@{urllib.parse.urlsplit(base).hostname}"}
    try:
        r = pedir(endereco + "/doar", tentativas=1, corpo=json.dumps(pedido).encode("ascii"), extras={"Origin": base, "Content-Type": "text/plain"})
        resposta = json.loads(r.corpo)
        codigo, motivo = resposta.get("codigo"), resposta.get("erro") or f"resposta {r.status}"
    except (SemResposta, ValueError, AttributeError) as erro:
        codigo, motivo = "", str(erro)
    selo = selo_do_codigo(codigo)
    if not codigo:
        rel.atencao(f"O servidor não fez o PIX de prova ({motivo}). Se isso se repetir, faça uma doação de teste pelo site.")
    elif not selos:
        rel.atencao("O destino do PIX automático não está travado: no painel, em PIX automático, refaça o teste de R$ 1,00."
                    if selo else "O PIX automático não diz a chave de quem recebe. Neste formato, o destino não pode ser travado.")
    elif selo in selos:
        rel.certo(f"PIX de prova: o dinheiro iria para a chave conferida (selo {selo[:8]}).")
    else:
        rel.alerta(f"DESTINO TROCADO: o PIX que o servidor fez agora iria para outra chave (selo {selo[:8] or 'ilegível'}), e não para a "
                   f"conferida ({', '.join(s[:8] for s in selos)}). O site não mostra esse PIX para ninguém, mas o PIX automático está parado. Se "
                   "o dono mudou as chaves PIX dele no Mercado Pago, é só refazer o teste de R$ 1,00 no painel. Se não mudou, siga "
                   "\"SE ALGO DER ERRADO\" no SEGURANCA.txt.")


# ---------------------------------------------------------------- cabeçalhos, https e security.txt

def hsts_basta(no_ar, esperado):
    def segundos(texto):
        m = re.search(r"max-age=\"?(\d+)", texto, re.I)
        return int(m.group(1)) if m else 0
    return segundos(no_ar) >= segundos(esperado) and "includesubdomains" in no_ar.lower()


def avisar_cookies(cookies, rel):
    if cookies:
        rel.atencao(f"O servidor está criando cookies ({', '.join(sorted(cookies))}), e a página de privacidade diz que não há.")


def conferir_no_github(inicio, rel):
    """O GitHub Pages não lê o arquivo _headers: a proteção que vale é a que vai dentro das páginas."""
    if b'<meta http-equiv="Content-Security-Policy"' not in inicio.corpo:
        rel.alerta("A página inicial está sem a regra contra código estranho (CSP). Rode python gerar.py e publique de novo.")
    elif not inicio.cabecalho("strict-transport-security"):
        rel.atencao("O GitHub não está obrigando o https. No repositório: Settings > Pages > Enforce HTTPS.")
    else:
        rel.certo("Hospedado no GitHub: a regra contra código estranho (CSP) vai dentro das páginas, e o https é obrigatório.")
    avisar_cookies({c.split("=")[0] for c in inicio.cabecalhos.get("set-cookie", [])}, rel)


def conferir_cabecalhos(base, rel):
    inicio = pedir(base + "/")
    if inicio.cabecalho("server").lower() == "github.com":
        conferir_no_github(inicio, rel)
        return
    regras = servidor.ler_cabecalhos((PUBLICAR / "_headers").read_text(encoding="utf-8"))
    campanha = next((f"/c/{p.parent.name}/" for p in sorted(PUBLICAR.glob("c/*/index.html"))), None)
    caminhos = ["/", campanha, "/assets/site.js", "/img/icone.svg", endereco_do_arquivo("404.html")]
    problemas, cookies = {}, set()
    for caminho in filter(None, caminhos):
        r = inicio if caminho == "/" else pedir(base + caminho)
        rotulo = "página 404" if "nao-existe" in caminho else caminho
        for nome, valor in servidor.cabecalhos_para(regras, caminho):
            no_ar = r.cabecalho(nome)
            if nome == "Cache-Control" or no_ar == valor:
                continue
            if nome == "Strict-Transport-Security" and hsts_basta(no_ar, valor):
                continue
            problemas.setdefault((nome, "falta" if not no_ar else "está diferente"), []).append(rotulo)
        cookies.update(c.split("=")[0] for c in r.cabecalhos.get("set-cookie", []))
    for (nome, como), onde in problemas.items():
        aviso = f"Cabeçalho {nome} {como} em: {', '.join(onde)}."
        if nome == "Content-Security-Policy" and "/" in onde:
            rel.alerta(aviso + " Sem ele o site perde a proteção contra código estranho. A hospedagem leu o arquivo _headers?")
        else:
            rel.atencao(aviso)
    if not problemas:
        rel.certo("Cabeçalhos de segurança certos nas páginas, nos códigos, nas fotos e na página 404.")
    avisar_cookies(cookies, rel)


def conferir_security_txt(rel):
    arquivo = PUBLICAR / ".well-known" / "security.txt"
    if not arquivo.is_file():
        return
    m = re.search(r"^Expires: (\d{4}-\d\d-\d\d)", arquivo.read_text(encoding="utf-8"), re.M)
    dias = (datetime.date.fromisoformat(m.group(1)) - datetime.date.today()).days if m else -1
    if dias < 30:
        rel.atencao("O security.txt está vencido ou perto de vencer: rode python gerar.py e publique de novo.")


def conferir_https(host, rel):
    try:
        with conectar_https(host) as t:
            validade, versao = ssl.cert_time_to_seconds(t.getpeercert()["notAfter"]), t.version()
    except ssl.SSLCertVerificationError as erro:
        rel.alerta(f"Certificado inválido em {host}: {erro.verify_message}. Os visitantes veem um aviso de perigo.")
        return
    dias = int((validade - time.time()) / 86400)
    (rel.certo if dias >= 14 else rel.alerta)(f"Certificado de {host} vale por mais {dias} dia(s) ({versao}).")

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        antigo = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        antigo.check_hostname, antigo.verify_mode = False, ssl.CERT_NONE
        antigo.set_ciphers("ALL:@SECLEVEL=0")
        antigo.minimum_version, antigo.maximum_version = ssl.TLSVersion.TLSv1, ssl.TLSVersion.TLSv1_1
        try:
            with socket.create_connection((host, 443), timeout=15) as s, antigo.wrap_socket(s) as t:
                rel.atencao(f"{host} ainda aceita {t.version()}, que é antigo. Na Cloudflare: SSL/TLS > Edge "
                            "Certificates > Minimum TLS Version > 1.2.")
        except OSError:
            pass


def conferir_redirecionamentos(host, rel):
    outro = host[4:] if host.startswith("www.") else "www." + host
    origens = [(f"http://{host}/", True)]
    if not host.endswith(GITHUB):   # www.nome.github.io não existe
        origens.append((f"https://{outro}/", False))
    for origem, obrigatorio in origens:
        try:
            r = pedir(origem, saltos=0, tentativas=2)
        except SemResposta:
            if not obrigatorio:
                rel.atencao(f"{origem} não abre. Crie um redirecionamento para https://{host}/, porque muita gente digita assim.")
            continue
        destino = urllib.parse.urlsplit(urllib.parse.urljoin(origem, r.cabecalho("location")))
        if r.status in (301, 302, 307, 308) and destino.scheme == "https" and destino.hostname in (host, outro):
            rel.certo(f"{origem} leva para https://{destino.hostname}/.")
        elif r.cabecalho("location") and destino.hostname not in (host, outro):
            rel.alerta(f"{origem} manda os visitantes para outro site: {destino.hostname}.")
        else:
            rel.atencao(f"{origem} não redireciona para https://{host}/ (resposta {r.status}). Na Cloudflare: "
                        "SSL/TLS > Edge Certificates > Always Use HTTPS, ou uma regra de redirecionamento.")


# ---------------------------------------------------------------- DNS e domínios parecidos

def ler_estado():
    try:
        estado = json.loads(ESTADO.read_text(encoding="utf-8"))
        return estado if isinstance(estado, dict) else {}
    except (OSError, ValueError):
        return {}


def guardar_estado(estado):
    ESTADO.write_text(json.dumps(estado, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def conferir_dns(host, rel, estado):
    _, _, zona = consultar_dns(host, "SOA")
    if not zona or not (host == zona or host.endswith("." + zona)):
        rel.atencao(f"Não achei a zona de DNS de {host}.")
        return
    servidores = sorted(x.rstrip(".").lower() for x in consultar_dns(zona, "NS")[0])
    antes = estado.get("servidores_dns")
    if antes and servidores and antes != servidores:
        rel.alerta(f"Os servidores de DNS de {zona} MUDARAM: eram {', '.join(antes)}; agora são {', '.join(servidores)}. "
                   f"Se não foi você, entre já no Registro.br. Se foi, apague dados/{ESTADO.name} e rode de novo.")
    elif servidores:
        estado["servidores_dns"] = servidores
        rel.certo(f"Servidores de DNS de {zona}: {', '.join(servidores)}.")

    if consultar_dns(zona, "SOA")[1]:
        rel.certo("DNSSEC ligado.")
    else:
        rel.atencao("DNSSEC desligado: ligue na Cloudflare (DNS > Settings) e ponha o registro DS no Registro.br.")
    if consultar_dns(zona, "CAA")[0]:
        rel.certo("Registro CAA presente: só as autoridades escolhidas emitem certificado.")
    else:
        rel.atencao("Sem registro CAA: qualquer autoridade pode emitir certificado para o domínio.")

    mx = consultar_dns(zona, "MX")[0]
    spf = [t.strip('"') for t in consultar_dns(zona, "TXT")[0] if t.strip('"').lower().startswith("v=spf1")]
    dmarc = [t.strip('"') for t in consultar_dns("_dmarc." + zona, "TXT")[0] if t.strip('"').lower().startswith("v=dmarc1")]
    usa_email = any(m.split()[-1] != "." for m in mx)
    falta = []
    if not spf or (not usa_email and not spf[0].rstrip().endswith("-all")):
        falta.append("SPF" + ("" if usa_email else ' ("v=spf1 -all")'))
    if not dmarc or not re.search(r"\bp\s*=\s*(reject|quarantine)", dmarc[0], re.I):
        falta.append('DMARC ("v=DMARC1; p=reject")')
    if not mx:
        falta.append('MX vazio ("0 .")')
    if falta:
        rel.atencao(f"Falta proteger o e-mail do domínio contra falsificação: {', '.join(falta)}.")
    else:
        rel.certo("E-mail do domínio protegido contra falsificação (MX, SPF e DMARC).")


def dominios_parecidos(zona):
    """Jeitos comuns de imitar um domínio: outra terminação, hífen, letra trocada, palavra a mais."""
    nome, _, fim = zona.partition(".")
    nomes = {nome, nome.replace("-", ""), nome + "s", nome.rstrip("s")}
    nomes |= {nome[:i] + "-" + nome[i:] for i in range(3, len(nome) - 2) if "-" not in nome[i - 1:i + 1]}
    for certo, falso in (("o", "0"), ("i", "1"), ("l", "1"), ("e", "3"), ("a", "4"), ("m", "rn"), ("i", "l"), ("ss", "s")):
        nomes.add(nome.replace(certo, falso, 1))
    nomes |= {nome[:i] + nome[i + 1] + nome[i] + nome[i + 2:] for i in range(len(nome) - 1)}
    nomes |= {nome[:i] + nome[i + 1:] for i in range(len(nome))} if len(nome) > 6 else set()
    com_palavra = {f"{p}{h}{nome}" for p in ("doe", "doar", "ajude", "vaquinha") for h in ("", "-")}
    com_palavra |= {f"{nome}{h}{p}" for p in ("oficial", "doacao", "doacoes", "pix", "brasil", "online") for h in ("", "-")}
    fins = (fim, "com.br", "com", "org.br", "org", "net", "online", "site", "top", "shop", "store", "xyz", "info", "live", "click", "app",
            "pages.dev", *(g[1:] for g in GRATUITOS))
    lista = {f"{nome}.{f}" for f in fins} | {f"{nome.replace('-', '')}.{f}" for f in fins}
    lista |= {f"{n}.{f}" for n in nomes for f in (fim, "com")} | {f"{n}.{f}" for n in com_palavra for f in ("com.br", "com", "online")}
    return sorted(d for d in lista - {zona} if re.fullmatch(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9-]+)+", d))


def procurar_parecidos(host, rel, estado):
    zona = host if host.endswith(GITHUB) else consultar_dns(host, "SOA")[2] or host
    lista = dominios_parecidos(zona)

    def existe(d):
        try:
            if d.endswith(GRATUITOS):
                status = pedir(f"https://{d}/", tentativas=2).status
                return d, None if status in (429, 503) else status != 404
            return d, bool(consultar_dns(d, "A")[0])
        except SemResposta:
            return d, None
    with concurrent.futures.ThreadPoolExecutor(8) as varios:
        achados = dict(varios.map(existe, lista))
    vivos = {d for d, sim in achados.items() if sim}
    sem_resposta = sum(sim is None for sim in achados.values())
    conhecidos = set(estado.get("parecidos") or [])
    novos = sorted(vivos - conhecidos)
    como_ver = "Abra com cuidado (sem digitar nada) e veja se algum copia o seu site."
    if novos and "parecidos" in estado:
        rel.alerta(f"Surgiram domínios parecidos com {zona}: {', '.join(novos)}. {como_ver}")
    elif novos:
        rel.atencao(f"Domínios parecidos com {zona} que já existem: {', '.join(novos)}. {como_ver} "
                    "Da próxima vez o monitor só avisa dos novos.")
    else:
        rel.certo(f"Nenhum domínio parecido novo ({len(lista)} nomes testados).")
    if sem_resposta:
        rel.atencao(f"{sem_resposta} nome(s) parecidos ficaram sem resposta do DNS.")
    estado["parecidos"] = sorted(conhecidos | vivos)


# ---------------------------------------------------------------- principal

def abrir_janela(texto):
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, texto, "Vigia da vaquinha", 0x30 | 0x1000 | 0x40000)
    else:
        subprocess.run(["notify-send", "-u", "critical", "Vigia da vaquinha", texto], check=False)


def conferir_tudo(base, rel, parecidos=False, provar=False):
    paginas = conferir_arquivos(base, arquivos_daqui(), rel)
    for servidor_do_pix, (conta, titular, selos) in conferir_pix(paginas, rel).items():
        conferir_servidor(servidor_do_pix, conta, titular, selos, rel)
        if provar:
            provar_pix(servidor_do_pix, base, selos, rel)

    def tentar(o_que, conferir, *dados):
        """Uma demora da rede numa conferência não pode derrubar as outras nem virar alerta."""
        try:
            conferir(*dados)
        except (SemResposta, OSError) as erro:
            rel.atencao(f"Não deu para conferir {o_que} agora ({erro}). Rode de novo daqui a pouco.")

    tentar("os cabeçalhos", conferir_cabecalhos, base, rel)
    conferir_security_txt(rel)
    host = urllib.parse.urlsplit(base).hostname
    if not base.startswith("https://"):
        return
    tentar("o certificado", conferir_https, host, rel)
    tentar("os redirecionamentos", conferir_redirecionamentos, host, rel)
    estado = ler_estado()
    antes = json.dumps(estado)
    if not host.endswith(GITHUB):
        tentar("o DNS", conferir_dns, host, rel, estado)
    if parecidos:
        tentar("os domínios parecidos", procurar_parecidos, host, rel, estado)
    if json.dumps(estado) != antes:
        guardar_estado(estado)


def main(argv=None):
    ler = argparse.ArgumentParser(description="Confere se o site no ar é exatamente o que você publicou.")
    ler.add_argument("--url", help="confere outro endereço (ex.: http://localhost:8768)")
    ler.add_argument("--parecidos", action="store_true", help="procura domínios parecidos com o seu")
    ler.add_argument("--janela", action="store_true", help="abre uma janela se achar algo grave")
    ler.add_argument("--provar-pix", action="store_true", help="pede um PIX de R$ 1,00, sem pagar, e vê para quem ele iria")
    op = ler.parse_args(argv)
    # Agendado com pythonw não existe tela para escrever; e um emoji no texto não pode derrubar o monitor.
    if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")

    def terminar(codigo, texto, janela=""):
        texto = f"{datetime.datetime.now():%d/%m/%Y %H:%M}  {texto}"
        if sys.stdout is not None:
            print(texto, flush=True)
        if ULTIMO.parent.is_dir():
            ULTIMO.write_text(texto + "\n", encoding="utf-8")
        if janela and op.janela:
            abrir_janela(janela)
        return codigo

    if not (PUBLICAR / "index.html").is_file():
        texto = "Não achei a pasta publicar/. Rode antes: python gerar.py"
        return terminar(2, texto, texto)
    base = op.url or json.loads(DADOS.read_text(encoding="utf-8"))["site"].get("url") or ""
    base = base.strip().rstrip("/")
    if not re.fullmatch(r"https?://[A-Za-z0-9.-]+(:\d+)?", base):
        texto = "Preencha 'site.url' em dados/campanhas.json (ou use --url https://...)."
        return terminar(2, texto, texto)

    if outra_versao_no_ar(base):
        return terminar(2, f"{base} está com outra versão: o cliente publicou depois da última vez que você trouxe os dados, "
                           "ou há mudança esperando a confirmação dele. Rode antes: python ferramentas/publicar_github.py --trazer")
    rel = Relatorio()
    try:
        conferir_tudo(base, rel, op.parecidos, op.provar_pix)
    except SemResposta as erro:
        try:
            consultar_dns("example.com", "A")
        except SemResposta:
            return terminar(2, "Sem internet neste computador: não deu para conferir.")
        rel.alerta(f"{base} não responde ({erro}).")
    alertas = rel.de("ALERTA")
    linhas = [base, *(f"  [{nivel}] {texto}" for nivel in ("ALERTA", "atenção", "ok") for texto in rel.de(nivel)),
              f"{len(alertas)} alerta(s), {len(rel.de('atenção'))} ponto(s) de atenção, {len(rel.de('ok'))} certo(s)."]
    return terminar(1 if alertas else 0, "\n".join(linhas), "\n\n".join([base, *alertas]) if alertas else "")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as erro:   # agendado, um defeito aqui passaria em silêncio
        if "--janela" in sys.argv:
            abrir_janela(f"O monitor parou com um defeito e NÃO conferiu o site.\n\n{type(erro).__name__}: {erro}")
        raise
