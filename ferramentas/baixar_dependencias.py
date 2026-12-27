#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Traz para dentro do site as letras (Fraunces e Inter) e a biblioteca do QR code.

Assim o site não carrega nada do Google Fonts nem do jsDelivr: nenhum serviço de
fora fica sabendo quem visita o site, e ninguém de fora consegue trocar esses
arquivos por outros.

Uso, dentro da pasta Site-vaquinhas (no Linux, python3):
  python ferramentas/baixar_dependencias.py             baixa (basta uma vez)
  python ferramentas/baixar_dependencias.py --conferir  só confere se os arquivos
                                                        continuam iguais aos baixados

A lista do que foi baixado, com a origem, o tamanho e a impressão digital (SHA-256)
de cada arquivo, fica em ferramentas/dependencias.json. O gerador confere essa
lista toda vez que roda e para se algum arquivo tiver sido alterado.
"""
import base64
import datetime
import hashlib
import io
import json
import pathlib
import re
import sys
import tarfile
import urllib.request

RAIZ = pathlib.Path(__file__).resolve().parent.parent
PASTA_FONTES = RAIZ / "assets" / "fontes"
LISTA = RAIZ / "ferramentas" / "dependencias.json"

# O Google Fonts escolhe o formato pelo navegador: este pede woff2.
NAVEGADOR = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
             "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
LICENCAS = "https://raw.githubusercontent.com/google/fonts/main/ofl/{}/OFL.txt"
FAMILIAS = [
    # nome dos arquivos, pedido ao Google Fonts (os mesmos pesos que o site usava)
    ("fraunces", "Fraunces:opsz,wght@9..144,600..700"),
    ("inter", "Inter:wght@400..800"),
]
SUBCONJUNTOS = ("latin", "latin-ext")  # português e nomes com acentos de outras línguas
QR_PACOTE, QR_VERSAO = "qrcode-generator", "1.4.4"
LIMITE = 4 * 1024 * 1024  # nenhum desses arquivos chega perto de 4 MB


def baixar(url, aceita=None):
    if not url.startswith("https://"):
        raise SystemExit(f"Endereço recusado (precisa ser https): {url}")
    cabecalhos = {"User-Agent": NAVEGADOR}
    if aceita:
        cabecalhos["Accept"] = aceita
    with urllib.request.urlopen(urllib.request.Request(url, headers=cabecalhos), timeout=60) as resp:
        if not resp.geturl().startswith("https://"):
            raise SystemExit(f"O endereço {url} redirecionou para fora do https.")
        dados = resp.read(LIMITE + 1)
    if len(dados) > LIMITE:
        raise SystemExit(f"Arquivo grande demais em {url}.")
    return dados


def sha256(dados):
    return hashlib.sha256(dados).hexdigest()


def ler_lista():
    try:
        return json.loads(LISTA.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


class Registro:
    """Grava os arquivos e anota de onde veio cada um."""

    def __init__(self, anterior):
        self.anterior = (anterior or {}).get("arquivos", {})
        self.arquivos = {}

    def gravar(self, rel, dados, origem):
        antigo = self.anterior.get(rel)
        if antigo and antigo.get("origem") == origem and antigo.get("sha256") != sha256(dados):
            # O mesmo endereço devolveu outro arquivo. Pode ser atualização legítima
            # (o Google às vezes melhora as letras), mas vale saber.
            print(f"  Atenção: {rel} veio diferente da última vez ({origem}).")
        destino = RAIZ / rel
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_bytes(dados)
        self.arquivos[rel] = {"origem": origem, "bytes": len(dados), "sha256": sha256(dados)}
        print(f"  {rel}  ({len(dados) / 1024:.1f} KB)")


def baixar_fontes(reg):
    blocos_css = []
    for nome, pedido in FAMILIAS:
        url_css = f"https://fonts.googleapis.com/css2?family={pedido}&display=swap"
        css = baixar(url_css, "text/css").decode("utf-8")
        achados = re.findall(r"/\*\s*([a-z-]+)\s*\*/\s*(@font-face\s*\{[^}]*\})", css)
        usados = 0
        for subconjunto, bloco in achados:
            if subconjunto not in SUBCONJUNTOS:
                continue
            achou = re.search(r"url\(['\"]?(https://fonts\.gstatic\.com/[^)'\"\s]+)['\"]?\)\s*format\(['\"]woff2['\"]\)",
                              bloco)
            if not achou:
                raise SystemExit(f"O Google Fonts não mandou woff2 para {nome} ({subconjunto}):\n{bloco}")
            dados = baixar(achou.group(1))
            if dados[:4] != b"wOF2":
                raise SystemExit(f"O arquivo de {nome} ({subconjunto}) não é uma letra woff2.")
            arquivo = f"{nome}-{subconjunto}.woff2"
            reg.gravar(f"assets/fontes/{arquivo}", dados, achou.group(1))
            blocos_css.append(f"/* {nome}, {subconjunto} */\n" + bloco.replace(achou.group(1), arquivo))
            usados += 1
        if usados != len(SUBCONJUNTOS):
            raise SystemExit(f"O Google Fonts não mandou todos os subconjuntos de {nome}.")
        reg.gravar(f"assets/fontes/OFL-{nome}.txt", baixar(LICENCAS.format(nome)), LICENCAS.format(nome))
    topo = ("/* Letras Fraunces e Inter, guardadas no próprio site.\n"
            "   Licença SIL Open Font License 1.1 (OFL-fraunces.txt e OFL-inter.txt).\n"
            "   Feito por ferramentas/baixar_dependencias.py: não edite à mão. */\n")
    reg.gravar("assets/fontes/fontes.css", (topo + "\n".join(blocos_css) + "\n").encode("utf-8"),
               "gerado a partir de fonts.googleapis.com")


def baixar_qrcode(reg):
    info = json.loads(baixar(f"https://registry.npmjs.org/{QR_PACOTE}/{QR_VERSAO}", "application/json"))
    dist = info.get("dist") or {}
    tarball, integridade = dist.get("tarball", ""), dist.get("integrity", "")
    if not tarball.startswith("https://registry.npmjs.org/") or not integridade.startswith("sha512-"):
        raise SystemExit("O registro do npm não informou o pacote com assinatura sha512.")
    pacote = baixar(tarball)
    calculada = "sha512-" + base64.b64encode(hashlib.sha512(pacote).digest()).decode("ascii")
    if calculada != integridade:
        raise SystemExit(f"O pacote {QR_PACOTE} {QR_VERSAO} não bate com a assinatura do npm. Nada foi gravado.")
    print(f"  {QR_PACOTE} {QR_VERSAO}: assinatura sha512 do npm conferida.")
    with tarfile.open(fileobj=io.BytesIO(pacote), mode="r:gz") as tar:
        # Lê só o arquivo que interessa, sem extrair o pacote no disco.
        # A licença (MIT, de Kazuhiko Arase) vem no cabeçalho do próprio qrcode.js.
        dentro = "package/qrcode.js"
        try:
            membro = tar.getmember(dentro)
        except KeyError:
            raise SystemExit(f"O pacote não tem {dentro}.")
        if not membro.isfile():
            raise SystemExit(f"{dentro} não é um arquivo comum.")
        dados = tar.extractfile(membro).read()
        if b"MIT license" not in dados[:1000]:
            raise SystemExit(f"{dentro} não tem o aviso de licença esperado.")
        reg.gravar("assets/qrcode.js", dados, f"{tarball} ({dentro}, {integridade})")


def conferir():
    lista = ler_lista().get("arquivos")
    if not lista:
        print("Ainda não há nada baixado. Rode: python ferramentas/baixar_dependencias.py")
        return 1
    problemas = conferir_arquivos(lista)
    for p in problemas:
        print("  - " + p)
    if not problemas:
        print(f"Tudo certo: {len(lista)} arquivo(s) iguais aos baixados.")
    return 1 if problemas else 0


def conferir_arquivos(lista):
    """Usado também pelo gerador. Devolve a lista de problemas (vazia se tudo bate)."""
    problemas = []
    for rel, dados in sorted(lista.items()):
        arquivo = RAIZ / rel
        if not arquivo.is_file():
            problemas.append(f"{rel} sumiu.")
        elif sha256(arquivo.read_bytes()) != dados.get("sha256"):
            problemas.append(f"{rel} foi alterado depois de baixado.")
    return problemas


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv == ["--conferir"]:
        return conferir()
    if argv:
        print("Uso: python ferramentas/baixar_dependencias.py [--conferir]")
        return 2
    anterior = ler_lista()
    reg = Registro(anterior)
    print("Baixando as letras (Google Fonts)...")
    baixar_fontes(reg)
    print(f"Baixando a biblioteca do QR code ({QR_PACOTE} {QR_VERSAO}, registro do npm)...")
    baixar_qrcode(reg)
    LISTA.write_text(json.dumps({
        "baixado_em": datetime.date.today().isoformat(),
        "arquivos": reg.arquivos,
    }, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    total = sum(a["bytes"] for a in reg.arquivos.values())
    print(f"Pronto: {len(reg.arquivos)} arquivo(s), {total / 1024:.0f} KB. Lista em ferramentas/dependencias.json.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
