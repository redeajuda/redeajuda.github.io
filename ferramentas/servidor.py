#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Mostra o site no seu computador igual a como ele fica no ar.

  python ferramentas/servidor.py               abre em http://localhost:8768
  python ferramentas/servidor.py --porta 9000  em outra porta
  python ferramentas/servidor.py --pasta X     em vez de publicar/

Imita a Cloudflare: manda os cabeçalhos de segurança do arquivo _headers, mostra a
página 404.html, tira o "index.html" e o ".html" do endereço e não lista pastas.
Só responde a este computador (127.0.0.1). Para parar: Ctrl+C.
"""
import argparse
import http.server
import pathlib
import re
import sys
import urllib.parse

RAIZ = pathlib.Path(__file__).resolve().parent.parent
# No Windows o tipo dos arquivos vem do Registro, que às vezes diz que .js é texto comum.
TIPOS = {
    ".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8", ".txt": "text/plain; charset=utf-8",
    ".xml": "application/xml", ".json": "application/json", ".svg": "image/svg+xml", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".png": "image/png", ".webp": "image/webp", ".gif": "image/gif", ".woff2": "font/woff2",
}


def ler_cabecalhos(texto):
    """Lê o formato _headers. Devolve [(expressão do caminho, [(ação, nome, valor)])]."""
    regras = []
    for linha in texto.splitlines():
        limpa = linha.strip()
        if not limpa or limpa.startswith("#"):
            continue
        if not linha[0].isspace():
            partes = re.split(r"(\*|:[A-Za-z]\w*)", limpa)
            expressao = "".join(".*" if p == "*" else "[^/]+" if re.fullmatch(r":[A-Za-z]\w*", p)
                                else re.escape(p) for p in partes)
            regras.append((re.compile(expressao), []))
        elif regras:
            if limpa.startswith("!"):
                regras[-1][1].append(("tirar", limpa[1:].strip(), ""))
            else:
                nome, _, valor = limpa.partition(":")
                regras[-1][1].append(("por", nome.strip(), valor.strip()))
    return regras


def cabecalhos_para(regras, caminho):
    """Cabeçalhos de um endereço. Repetido em duas regras vira uma lista com vírgula, como na Cloudflare."""
    achados = {}
    for expressao, acoes in regras:
        if not expressao.fullmatch(caminho):
            continue
        novos = {}
        for acao, nome, valor in acoes:
            chave = nome.lower()
            if acao == "tirar":
                achados.pop(chave, None)
            else:
                novos[chave] = (nome, valor)
        for chave, (nome, valor) in novos.items():
            achados[chave] = (nome, f"{achados[chave][1]}, {valor}" if chave in achados else valor)
    return list(achados.values())


class Pagina(http.server.BaseHTTPRequestHandler):
    pasta = RAIZ / "publicar"
    calado = False
    protocol_version = "HTTP/1.1"  # a mesma conexão serve vários arquivos
    timeout = 30
    server_version = "vaquinhas-local"
    sys_version = ""

    def do_GET(self):
        self.responder(True)

    def do_HEAD(self):
        self.responder(False)

    def responder(self, com_corpo):
        bruto, _, consulta = self.path.partition("?")
        caminho = urllib.parse.unquote(bruto)
        partes = [p for p in caminho.split("/") if p]
        if any(p in (".", "..") or "\\" in p or ":" in p or "\0" in p for p in partes) or caminho == "/_headers":
            return self.enviar(404, None, caminho, com_corpo)

        def ir_para(novo):
            novo = urllib.parse.quote(novo) + (f"?{consulta}" if consulta else "")
            return self.enviar(307, None, caminho, com_corpo, [("Location", novo)])

        if caminho.endswith("/index.html"):
            return ir_para(caminho[:-len("index.html")])
        arquivo = self.pasta.joinpath(*partes)
        if arquivo.is_dir():
            if not (arquivo / "index.html").is_file():
                return self.enviar(404, None, caminho, com_corpo)
            if not caminho.endswith("/"):
                return ir_para(caminho + "/")
            return self.enviar(200, arquivo / "index.html", caminho, com_corpo)
        if caminho.endswith(".html") and arquivo.is_file():
            return ir_para(caminho[:-len(".html")])
        if not arquivo.suffix and arquivo.with_name(arquivo.name + ".html").is_file():
            arquivo = arquivo.with_name(arquivo.name + ".html")
        if arquivo.is_file() and not caminho.endswith("/"):
            return self.enviar(200, arquivo, caminho, com_corpo)
        return self.enviar(404, None, caminho, com_corpo)

    def ler(self, arquivo):
        return arquivo.read_bytes()

    def enviar(self, codigo, arquivo, caminho, com_corpo, extras=()):
        if codigo == 404 and (self.pasta / "404.html").is_file():
            arquivo = self.pasta / "404.html"
        corpo = self.ler(arquivo) if arquivo else b""
        try:
            regras = ler_cabecalhos((self.pasta / "_headers").read_text(encoding="utf-8"))
        except OSError:
            regras = []
        cabecalhos = {"cache-control": ("Cache-Control", "public, max-age=0, must-revalidate")}
        if arquivo:
            cabecalhos["content-type"] = ("Content-Type", TIPOS.get(arquivo.suffix.lower(), "application/octet-stream"))
        for nome, valor in [*cabecalhos_para(regras, caminho), *extras]:
            cabecalhos[nome.lower()] = (nome, valor)
        self.send_response(codigo)
        for nome, valor in cabecalhos.values():
            self.send_header(nome, valor)
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        if com_corpo:
            self.wfile.write(corpo)

    def log_message(self, formato, *args):
        if not self.calado:
            sys.stderr.write(f"{self.log_date_time_string()} {formato % args}\n")


class Servidor(http.server.ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128  # o padrão (5) recusa conexões quando a página pede tudo de uma vez

    def handle_error(self, pedido, endereco):
        # O navegador fecha conexões no meio quando a pessoa troca de página: não é erro.
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            super().handle_error(pedido, endereco)


def fazer_servidor(pasta, porta, calado=False):
    classe = type("PaginaDaPasta", (Pagina,), {"pasta": pathlib.Path(pasta).resolve(), "calado": calado})
    return Servidor(("127.0.0.1", porta), classe)


def main():
    ler = argparse.ArgumentParser(description="Mostra a pasta publicar/ como ela fica no ar.")
    ler.add_argument("--porta", type=int, default=8768)
    ler.add_argument("--pasta", default=str(RAIZ / "publicar"))
    op = ler.parse_args()
    if not (pathlib.Path(op.pasta) / "index.html").is_file():
        print(f"Não achei {op.pasta}/index.html. Rode antes: python gerar.py")
        return 1
    try:
        servidor = fazer_servidor(op.pasta, op.porta)
    except OSError as erro:
        print(f"Não deu para usar a porta {op.porta} ({erro.strerror}). Tente --porta 8800.")
        return 1
    print(f"Site em http://localhost:{op.porta}/  (Ctrl+C para parar)", flush=True)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
