#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
A parte do site que roda no GitHub. Quem chama é o .github/workflows/publicar.yml; aqui não é preciso rodar à mão.

  python3 ferramentas/no_github.py montar    a cada mudança: confere, gera o site e diz se ela só pode ir ao ar
                                             depois de confirmada na conta do GitHub
  python3 ferramentas/no_github.py vigiar    quatro vezes por dia: gera de novo a versão publicada e compara com o ar

A comparação é sempre com a versão que está no ar, e não com a mudança anterior: quem tiver a chave do painel não
consegue esconder uma troca de PIX atrás de várias mudanças pequenas.
"""
import contextlib
import datetime
import html
import json
import os
import pathlib
import re
import secrets
import subprocess
import sys
import tempfile
import time
import unicodedata

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import gerar  # noqa: E402
from ferramentas import monitor  # noqa: E402

DADOS = "dados/campanhas.json"
# O painel só muda DADOS e as fotos das vaquinhas. Todo o resto é programa, e o publicar.yml recusa programa que não
# saiu de publicar_github.py. Esta mesma regra está nele e no assets/painel.js.
FOTO_DE_VAQUINHA = re.compile(r"img/[A-Za-z0-9._-]+/[A-Za-z0-9._/-]+\.(?i:jpe?g|png|webp)")
AMBIENTE = "aprovacao"
ENDERECO_DA_API = "https://api.github.com"
VERSAO_DA_API = "2026-03-10"
CACHE_DO_SITE = 30 * 60     # segundos: depois de publicar, o ar ainda pode mostrar a página antiga por alguns minutos
ESPERA_DA_VIGIA = 5 * 60    # segundos entre a primeira conferência que não deu certo e a segunda

# Contato, link ou conversa de pagamento no meio do texto: é por aí que um golpista mandaria doar em outro lugar.
# É lido depois de sem_disfarce(), que só deixa letras minúsculas e sem acento. A mesma regra está no assets/painel.js.
SENSIVEL = re.compile(
    r"(?![a-z0-9])[^\W_]"               # letra ou número de outro alfabeto, que imita os nossos
    r"|https?:|www\.|@|\barroba\b|\bponto com\b|[a-z0-9]_[a-z0-9]"
    r"|[a-z0-9-]+\.(com|net|org|br|me|ly|la|li|link|site|online|app|shop|store|xyz|info|top|io|co|bio|page|dev)\b"
    r"|\d(?:[^a-z0-9]{0,3}\d){8}"       # nove números ou mais: telefone, CPF, conta
    r"|(?:\b(?:zero|uma?|dois|duas|tres|quatro|cinco|seis|meia|sete|oito|nove)\b\W{0,3}){5}"
    r"|\bconta\b\D{0,15}\d{3}"
    r"|[0-9a-f]{8}-[0-9a-f]{4}-"        # chave aleatória
    r"|\$[a-z]|\b(infinite\W{0,3}(?:pay|tag)|mercado\W{0,3}pago|pag\W{0,3}(?:seguro|bank)|pic\W{0,3}pay|mpago)\b"
    r"|\b(pix|chave|whats\w*|wpp|zap\w*|telegram|insta|instagram|facebook|direct|agencia)\b")

ROTULOS = {
    "nome": "nome", "chamada": "frase grande", "slogan": "frase de baixo", "instagram": "Instagram",
    "whatsapp": "WhatsApp", "facebook": "Facebook", "email": "e-mail", "responsavel": "responsável",
    "url": "endereço", "repositorio": "repositório", "doacao_minima": "doação mínima",
    "valores_sugeridos": "botões de valor", "meta_pixel": "Pixel da Meta", "meta_verificacao": "verificação da Meta",
    "imagem_compartilhar": "imagem de compartilhamento", "hsts_preload": "hsts_preload",
}


class Parar(Exception):
    """Motivo para não publicar, escrito para quem cuida do site."""


# ---------------------------------------------------------------- GitHub e git

class Api:
    """Perguntas ao GitHub sobre um repositório. Só lê."""

    def __init__(self, repositorio, chave="", base=""):
        self.base = f"{(base or os.environ.get('GITHUB_API_URL') or ENDERECO_DA_API).rstrip('/')}/repos/{repositorio}"
        self.cabecalhos = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": VERSAO_DA_API,
                           "User-Agent": "site-de-vaquinhas"}
        if chave:
            self.cabecalhos["Authorization"] = f"Bearer {chave}"

    def ler(self, caminho):
        """Devolve o JSON da resposta, ou None se a coisa não existe."""
        for espera in (2, 5, 0):
            try:
                r = monitor.pedir(self.base + caminho, extras=self.cabecalhos)
            except monitor.SemResposta as erro:
                motivo = str(erro)
            else:
                if r.status == 200:
                    return json.loads(r.corpo)
                if r.status == 404:
                    return None
                motivo = f"resposta {r.status}"
                if r.status < 500:
                    break
            time.sleep(espera)
        raise Parar(f"O GitHub não respondeu como devia em {caminho.split('?')[0]} ({motivo}). Tente de novo daqui a pouco.")


def git(*comando, pasta=RAIZ):
    r = subprocess.run(["git", *comando], cwd=pasta, capture_output=True, encoding="utf-8", errors="replace")
    if r.returncode:
        raise Parar(f"O git parou em '{comando[0]}': {(r.stderr or r.stdout).strip()}")
    return r.stdout


def arquivos_de(versao, pasta=RAIZ):
    """caminho -> impressão digital, de tudo o que existe numa versão."""
    linhas = [linha.split("\t", 1) for linha in git("ls-tree", "-r", "-z", versao, pasta=pasta).split("\0") if linha]
    return {caminho: dados.split()[2] for dados, caminho in linhas}


def versao_no_ar(api):
    """(commit, quando foi publicado) da versão que está no ar. O commit vem vazio se o site nunca foi publicado."""
    lista = api.ler("/deployments?environment=github-pages&per_page=30") or []
    for publicacao in sorted(lista, key=lambda p: p["id"], reverse=True):
        passos = api.ler(f"/deployments/{publicacao['id']}/statuses?per_page=1") or []
        if passos and passos[0]["state"] == "success":
            return publicacao["sha"], passos[0].get("created_at") or ""
    return "", ""


# ---------------------------------------------------------------- o que precisa de confirmação

def curto(valor, limite=120):
    """Texto numa linha só, sem caracteres invisíveis nem de inverter a leitura."""
    if isinstance(valor, (list, tuple)):
        valor = ", ".join(str(v) for v in valor)
    limpo = "".join(ch if ch.isprintable() else "" if unicodedata.category(ch) == "Cf" else " "
                    for ch in unicodedata.normalize("NFC", str(valor or "")))
    limpo = " ".join(limpo.replace("“", "'").replace("”", "'").split())
    return limpo if len(limpo) <= limite else limpo[:limite - 1] + "…"


def sem_disfarce(texto):
    """Para procurar palavras e números: sem acento, sem caracteres invisíveis e sem letras 'enfeitadas'."""
    partes = unicodedata.normalize("NFKD", texto)
    return "".join(ch for ch in partes if unicodedata.category(ch) not in ("Mn", "Cf")).lower()


def trechos_sensiveis(c):
    """As frases da vaquinha que falam de contato, link ou pagamento."""
    pix, automatico, anuncio = c.get("pix") or {}, c.get("mercadopago") or {}, c.get("anuncio") or {}
    textos = [c.get(k) for k in ("titulo", "resumo", "beneficiario", "categoria", "capa_descricao")]
    textos += [*(c.get("historia") or []), *(g.get("item") for g in c.get("uso_do_dinheiro") or []),
               pix.get("relacao"), automatico.get("relacao"), anuncio.get("frase")]
    # Onde a frase ou o parágrafo seguinte começa com número não há divisão: um telefone em pedaços continua inteiro.
    juntos = re.sub(r"\n+(?=[^\w\n]{0,3}\d)", " ", "\n".join(str(t) for t in textos if t))
    frases = [curto(f, 10_000) for f in re.sub(r"([.!?…;])\s+(?!\d)", r"\1\n", juntos).split("\n")]
    return [f for f in frases if SENSIVEL.search(sem_disfarce(f))]


def chave_da(c):
    """(chave, titular, cidade) do PIX comum de uma vaquinha. Com o PIX automático ligado, é a reserva."""
    return tuple(curto((c.get("pix") or {}).get(k), 200) for k in ("chave", "titular", "cidade"))


def conta_do(site):
    """(número, titular, servidor, selos) do PIX automático. Vale para todas as vaquinhas que usam. Os selos dizem em quais
    chaves PIX o destino está travado (selos_pix, no gerar.py)."""
    p = site.get("pagamentos") or {}
    selos = p.get("selos_pix") if isinstance(p.get("selos_pix"), list) else ""
    return (*(curto(p.get(k), 200) for k in ("conta", "titular", "servidor")), curto(selos, 200))


def trava_em(selos):
    """Em palavras. O começo do selo é o mesmo que o painel mostra."""
    return ("travado na chave PIX de selo " + ", ".join(selo.strip()[:8] for selo in selos.split(","))) if selos else "sem trava"


def destino(c, site):
    """Para onde vai o dinheiro de uma vaquinha, em palavras. Vazio se ela não recebe."""
    (chave, dono, _), (conta, titular, _, _) = chave_da(c), conta_do(site)
    if not gerar.automatica(c):
        return f"{chave}, de {dono}" if chave else ""
    return f"a conta nº {conta} do Mercado Pago, de {titular}" + (f". De reserva, para {chave}, de {dono}" if chave else "")


def fotos_de(c, arquivos):
    caminhos = [c.get("capa"), (c.get("anuncio") or {}).get("foto")]
    return {arquivos.get(x.lstrip("/"), x) for x in caminhos if x}


def o_que_confirmar(antes, depois, arquivos_antes, arquivos_agora):
    """O que mudou desde a versão no ar e poderia desviar doações ou enganar quem doa: uma frase para cada coisa.

    Valor arrecadado, texto comum, encerrar, abrir de novo e apagar ficam de fora: vão direto para o ar.
    """
    dinheiro, resto = [], []
    if antes is None:
        resto.append("Primeira publicação do site.")
        antes = {"site": {**depois["site"], "pagamentos": None}, "campanhas": []}

    era, agora = conta_do(antes["site"]), conta_do(depois["site"])
    if era[:3] != agora[:3]:
        dinheiro.append((f"Conta do PIX automático: agora é a nº {agora[0]} do Mercado Pago, de {agora[1]}, pelo servidor {agora[2]}. "
                         if any(agora) else "O PIX automático foi tirado do site. ")
                        + (f"Antes era a nº {era[0]}, de {era[1]}, pelo servidor {era[2]}." if any(era)
                           else "Confira se este é o endereço do seu servidor, na Cloudflare."))
    if era[3] != agora[3] and any(agora[:3]):
        dinheiro.append(f"Destino do PIX automático: agora está {trava_em(agora[3])}."
                        + (f" Antes estava {trava_em(era[3])}. Só confirme se foi você que refez o teste de R$ 1,00 no painel e o "
                           "dinheiro dele chegou na sua conta." if any(era[:3]) else " É o selo que o painel mostrou no teste."))

    velhas = {c["id"]: c for c in antes["campanhas"]}
    for c in depois["campanhas"]:
        velha, nome = velhas.get(c["id"]), f"“{curto(c.get('titulo'), 70)}”"
        exemplo = bool(c.get("exemplo"))
        if velha is None or bool(velha.get("exemplo")) != exemplo:
            if exemplo:
                resto.append(f"Vaquinha de exemplo: {nome}.")
            else:
                vai = destino(c, depois["site"])
                dinheiro.append(f"Vaquinha nova, {nome}: o dinheiro vai para {vai}." if vai
                                else f"Vaquinha nova, já encerrada: {nome}.")
            continue
        automatico = gerar.automatica(c)
        if gerar.automatica(velha) != automatico:
            dinheiro.append(f"O PIX automático de {nome} foi {'ligado' if automatico else 'desligado'}. "
                            f"Agora o dinheiro vai para {destino(c, depois['site']) or 'lugar nenhum'}.")
        era, agora = chave_da(velha), chave_da(c)
        if era != agora:
            forma = "O PIX de reserva" if automatico else "O PIX"
            dinheiro.append((f"{forma} de {nome} mudou: agora o dinheiro vai para {agora[0]}, de {agora[1]}. " if agora[0]
                             else f"{forma} de {nome} foi tirado. ")
                            + (f"Antes ia para {era[0]}, de {era[1]}." if era[0] else "Antes não tinha."))
        if fotos_de(c, arquivos_agora) - fotos_de(velha, arquivos_antes):
            resto.append(f"Foto nova em {nome}.")
        conhecidos = {f.lower() for f in trechos_sensiveis(velha)}
        resto += [f"Texto de {nome} com contato ou pagamento: “{curto(f, 200)}”"
                  for f in trechos_sensiveis(c) if f.lower() not in conhecidos]

    site_antes, site = antes["site"], depois["site"]
    for campo in [*site, *(k for k in site_antes if k not in site)]:
        era, agora = site_antes.get(campo), site.get(campo)
        if campo != "pagamentos" and (era or "") != (agora or ""):
            resto.append(f"Dados do site, {ROTULOS.get(campo, curto(campo, 40))}: "
                         + (f"era “{curto(era)}”, " if era else "estava vazio, ")
                         + (f"agora é “{curto(agora)}”." if agora else "agora fica vazio."))
    imagem = str(site.get("imagem_compartilhar") or "").lstrip("/")
    if imagem and arquivos_antes.get(imagem) != arquivos_agora.get(imagem) and arquivos_antes:
        resto.append("Imagem de compartilhamento nova.")
    return dinheiro + resto


# ---------------------------------------------------------------- conferências antes de publicar

def ler_dados(texto):
    try:
        dados = json.loads(texto)
    except ValueError as erro:
        raise Parar(f"Os dados do site estão com defeito ({erro}).") from None
    if (not isinstance(dados, dict) or not isinstance(dados.get("site"), dict)
            or not isinstance(dados.get("campanhas"), list) or not all(isinstance(c, dict) for c in dados["campanhas"])):
        raise Parar("Os dados do site estão com defeito: falta o bloco 'site' ou a lista de vaquinhas.")
    return dados


def problemas_nos_dados(dados, arquivos):
    """O que o gerador deixa passar com um aviso, mas não pode ir ao ar sem ninguém olhando."""
    problemas = []
    exemplos = [c for c in dados["campanhas"] if c.get("exemplo")]
    if exemplos and len(exemplos) < len(dados["campanhas"]):
        problemas.append("Há vaquinhas de exemplo junto com vaquinhas de verdade. Apague as de exemplo.")
    for c in dados["campanhas"]:
        for foto in fotos_de(c, {}):
            if isinstance(foto, str) and foto.lstrip("/") not in arquivos:
                problemas.append(f"A foto de “{curto(c.get('titulo'), 70)}” não chegou. Escolha a foto de novo e publique.")
    return problemas


def conferir_ajustes(api, vai_confirmar):
    """A conta está preparada? São dois ajustes que só o dono faz, uma vez só."""
    faltam = []
    paginas = api.ler("/pages")
    if not paginas or paginas.get("build_type") != "workflow":
        faltam.append("O site ainda não está ligado. No GitHub, abra Settings > Pages e, em Source, escolha GitHub Actions.")
    if vai_confirmar:
        ambiente = api.ler(f"/environments/{AMBIENTE}") or {}
        if not any(r.get("type") == "required_reviewers" and r.get("reviewers") for r in ambiente.get("protection_rules") or []):
            faltam.append(f"Falta ligar a confirmação. No GitHub, abra Settings > Environments, crie o ambiente {AMBIENTE}, "
                          "marque Required reviewers, ponha o seu usuário e toque em Save protection rules.")
    if faltam:
        faltam.append("Depois, publique de novo: no painel, em Tentar de novo, ou na página desta publicação, em Re-run all jobs.")
    return faltam


# ---------------------------------------------------------------- recados para o GitHub e para o painel

def anotar(tipo, titulo, linhas):
    """Recado que aparece na página da publicação e no painel, que lê os títulos Corrigir e Confirmar."""
    texto = "\n".join(linhas).replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    print(f"::{tipo} title={titulo}::{texto}", flush=True)


@contextlib.contextmanager
def sem_comandos():
    """O gerador escreve textos digitados no painel. Aqui dentro o GitHub não lê nada disso como comando."""
    senha = secrets.token_hex(16)
    print(f"::stop-commands::{senha}", flush=True)
    try:
        yield
    finally:
        print(f"::{senha}::", flush=True)


def escrever(variavel, texto):
    """Acrescenta no arquivo que o GitHub indica (GITHUB_OUTPUT ou GITHUB_STEP_SUMMARY)."""
    if os.environ.get(variavel):
        with open(os.environ[variavel], "a", encoding="utf-8") as f:
            f.write(texto + "\n")


def resumo(itens, dados, arquivos_antes, arquivos_agora):
    """A mesma lista na página em que o dono confirma, com as fotos novas."""
    if not itens:
        return "Nada aqui precisa de confirmação: esta mudança vai direto para o ar."
    linhas = ["<h3>Confira antes de confirmar</h3>", "<ul>", *(f"<li>{html.escape(i)}</li>" for i in itens), "</ul>",
              "<p>Tem alguma coisa que você não fez? <strong>Não confirme</strong> e desfaça a mudança pelo painel.</p>"]
    conhecidas = set(arquivos_antes.values())
    base = f"https://raw.githubusercontent.com/{os.environ.get('GITHUB_REPOSITORY', '')}/{os.environ.get('GITHUB_SHA', '')}/"
    for c in dados["campanhas"]:
        capa = str(c.get("capa") or "").lstrip("/")
        if FOTO_DE_VAQUINHA.fullmatch(capa) and arquivos_agora.get(capa) not in conhecidas:
            linhas.append(f'<p>{html.escape(curto(c.get("titulo"), 70))}<br><img src="{html.escape(base + capa)}" width="360" alt=""></p>')
    return "\n".join(linhas)


# ---------------------------------------------------------------- os dois trabalhos

def dia_da_versao(versao, pasta=RAIZ):
    """Segundos da data da mudança, para o site sair igual sempre que for gerado de novo."""
    return str(min(int(git("log", "-1", "--format=%ct", versao, pasta=pasta)), int(time.time())))


def montar(api):
    os.environ["SOURCE_DATE_EPOCH"] = dia_da_versao("HEAD")
    arquivos = arquivos_de("HEAD")
    dados = ler_dados((RAIZ / DADOS).read_text(encoding="utf-8"))
    problemas = problemas_nos_dados(dados, arquivos)
    if not problemas:
        with sem_comandos():
            if gerar.main(["--confirmar-pix", "--so-previa"]):
                problemas = gerar.erros or ["O gerador do site parou."]
    if problemas:
        raise Parar("\n".join(curto(p, 400) for p in problemas))
    (RAIZ / "publicar" / "_headers").unlink(missing_ok=True)    # o GitHub não lê este arquivo

    no_ar, _ = versao_no_ar(api)
    antes, arquivos_antes = None, {}
    if no_ar:
        git("fetch", "--quiet", "--depth=1", "origin", no_ar)
        antes = ler_dados(git("show", f"{no_ar}:{DADOS}"))
        arquivos_antes = arquivos_de(no_ar)
    itens = o_que_confirmar(antes, dados, arquivos_antes, arquivos)
    faltam = conferir_ajustes(api, bool(itens))
    if faltam:
        raise Parar("\n".join(faltam))
    if itens:
        anotar("notice", "Confirmar", itens)
    escrever("GITHUB_OUTPUT", f"aprovar={'sim' if itens else 'nao'}")
    escrever("GITHUB_STEP_SUMMARY", resumo(itens, dados, arquivos_antes, arquivos))
    return 0


def vigiar(api):
    no_ar, quando = versao_no_ar(api)
    if not no_ar:
        print("O site ainda não foi publicado.")
        return 0
    if quando:
        idade = datetime.datetime.now(datetime.timezone.utc) - datetime.datetime.fromisoformat(quando.replace("Z", "+00:00"))
        if idade.total_seconds() < CACHE_DO_SITE:
            print("O site acabou de ser publicado. A conferência fica para a próxima vez.")
            return 0
    git("fetch", "--quiet", "--depth=1", "origin", no_ar)
    with tempfile.TemporaryDirectory(prefix="no-ar-", ignore_cleanup_errors=True) as pasta:
        git("worktree", "add", "--quiet", "--force", "--detach", pasta, no_ar)
        ambiente = {**os.environ, "SOURCE_DATE_EPOCH": dia_da_versao(no_ar)}

        def rodar(*comando):
            return subprocess.run([sys.executable, *comando], cwd=pasta, env=ambiente).returncode

        conferencia = ["ferramentas/monitor.py"]
        # O PIX de prova é só uma vez por dia. O monitor é o da versão publicada, que pode ser de antes dele existir.
        if os.environ.get("PROVAR_PIX") == "true" and "--provar-pix" in pathlib.Path(pasta, *conferencia).read_text(encoding="utf-8"):
            conferencia.append("--provar-pix")
        with sem_comandos():
            codigo = rodar("gerar.py", "--confirmar-pix", "--so-previa")
            if not codigo and rodar(*conferencia):
                # Uma falha de rede não pode virar um e-mail de susto. O que é problema de verdade continua lá.
                print(f"\nAlgo não conferiu. Tentando de novo em {ESPERA_DA_VIGIA // 60} minutos.\n", flush=True)
                time.sleep(ESPERA_DA_VIGIA)
                codigo = rodar(*conferencia)
    if codigo and versao_no_ar(api)[0] != no_ar:
        print("O site mudou durante a conferência. Ela fica para a próxima vez.")
        return 0
    if codigo:
        raise Parar("O site no ar não está igual ao que foi publicado, ou não abriu. Leia o resultado acima e siga "
                    "SE ALGO DER ERRADO, no SEGURANCA.txt.")
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    trabalhos = {"montar": montar, "vigiar": vigiar}
    if len(argv) != 1 or argv[0] not in trabalhos:
        print(__doc__)
        return 2
    try:
        return trabalhos[argv[0]](Api(os.environ["GITHUB_REPOSITORY"], os.environ.get("GITHUB_TOKEN", "")))
    except Parar as motivo:
        anotar("error", "Corrigir", str(motivo).split("\n"))
        return 1
    except Exception as erro:
        anotar("error", "Corrigir", [f"O programa do site encontrou um defeito: {curto(repr(erro), 300)}. Avise quem fez o site."])
        raise


if __name__ == "__main__":
    sys.exit(main())
