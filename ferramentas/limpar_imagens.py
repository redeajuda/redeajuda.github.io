# -*- coding: utf-8 -*-
"""
Tira das imagens os dados escondidos antes de elas irem para o ar.

Foto de celular carrega o local exato (GPS) onde foi tirada, o modelo do aparelho,
a data e a hora, e às vezes uma miniatura ou até um vídeo curto grudado no fim do
arquivo. Numa vaquinha isso pode revelar onde mora a pessoa ajudada.

    limpos, tirados, avisos = limpar_imagens.limpar(dados, "img/capa.jpg")

- JPEG: sai Exif, XMP, IPTC/Photoshop, comentários, miniaturas e o que vier depois
  do fim da imagem. Fica só a orientação (para a foto não aparecer deitada) e o
  perfil de cor.
- PNG: saem os blocos de texto, Exif e data.  WebP: saem Exif e XMP.
- GIF: saem comentários e extensões de programas.
- SVG: não é alterado, mas é recusado se tiver script, eventos, links externos
  ou outras coisas que um desenho não precisa ter.
Levanta ImagemRecusada quando o arquivo não serve.
"""
import pathlib
import re
import struct
import xml.etree.ElementTree as ET


class ImagemRecusada(ValueError):
    pass


EXTENSOES = {
    "jpeg": (".jpg", ".jpeg"),
    "png": (".png",),
    "webp": (".webp",),
    "gif": (".gif",),
    "svg": (".svg",),
}


def tipo_real(dados):
    """O tipo pelo conteúdo do arquivo, não pelo nome."""
    if dados[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if dados[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if dados[:4] == b"RIFF" and dados[8:12] == b"WEBP":
        return "webp"
    if dados[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if dados[4:12] in (b"ftypavif", b"ftypheic", b"ftypheix", b"ftypmif1", b"ftypavis"):
        return "heif"
    inicio = dados[:4096].lstrip(b"\xef\xbb\xbf \t\r\n")
    if inicio.startswith(b"<") and b"<svg" in inicio.lower():
        return "svg"
    return ""


def limpar(dados, nome):
    tipo = tipo_real(dados)
    ext = pathlib.PurePosixPath(nome).suffix.lower()
    if tipo == "heif":
        raise ImagemRecusada("é HEIC ou AVIF, que nem todo celular abre. Salve como JPG.")
    if not tipo:
        raise ImagemRecusada("o formato não foi reconhecido. Use JPG, PNG, WebP, GIF ou SVG.")
    if ext not in EXTENSOES[tipo]:
        raise ImagemRecusada(f"o conteúdo é {tipo.upper()}, mas o nome termina em '{ext or '(nada)'}'. "
                             "Renomeie com a extensão certa.")
    return {"jpeg": limpar_jpeg, "png": limpar_png, "webp": limpar_webp,
            "gif": limpar_gif, "svg": conferir_svg}[tipo](dados)


# ---------------------------------------------------------------- orientação (Exif)

def ler_orientacao(tiff):
    """Lê a tag 0x0112 (Orientation) de um bloco TIFF/Exif. Devolve 1 a 8 ou None."""
    try:
        if tiff[:2] == b"II":
            fmt = "<"
        elif tiff[:2] == b"MM":
            fmt = ">"
        else:
            return None
        if struct.unpack(fmt + "H", tiff[2:4])[0] != 42:
            return None
        ifd = struct.unpack(fmt + "I", tiff[4:8])[0]
        quantos = struct.unpack(fmt + "H", tiff[ifd:ifd + 2])[0]
        for k in range(min(quantos, 512)):
            pos = ifd + 2 + 12 * k
            tag, tipo = struct.unpack(fmt + "HH", tiff[pos:pos + 4])
            if tag == 0x0112 and tipo == 3:
                valor = struct.unpack(fmt + "H", tiff[pos + 8:pos + 10])[0]
                return valor if 1 <= valor <= 8 else None
    except (struct.error, IndexError):
        return None
    return None


def exif_so_orientacao(valor):
    """Segmento APP1 mínimo, só com a orientação."""
    tiff = (b"MM\x00\x2a" + struct.pack(">I", 8) + struct.pack(">H", 1)
            + struct.pack(">HHI", 0x0112, 3, 1) + struct.pack(">HH", valor, 0) + struct.pack(">I", 0))
    corpo = b"Exif\x00\x00" + tiff
    return b"\xff\xe1" + struct.pack(">H", len(corpo) + 2) + corpo


# ---------------------------------------------------------------- JPEG

def limpar_jpeg(dados):
    n = len(dados)
    saida = bytearray(b"\xff\xd8")
    tirados, avisos = [], []
    orientacao = None
    i = 2
    fim_ok = False

    def tirou(o_que):
        if o_que not in tirados:
            tirados.append(o_que)

    while i < n:
        if dados[i] != 0xFF:
            raise ImagemRecusada("o JPEG está corrompido.")
        while i < n and dados[i] == 0xFF:   # bytes de preenchimento
            i += 1
        if i >= n:
            break
        marcador = dados[i]
        i += 1
        if marcador == 0xD9:                # fim da imagem
            saida += b"\xff\xd9"
            fim_ok = True
            if i < n:
                tirou(f"{n - i} bytes grudados depois do fim da foto")
            break
        if 0xD0 <= marcador <= 0xD7 or marcador == 0x01:
            saida += bytes((0xFF, marcador))
            continue
        if i + 2 > n:
            raise ImagemRecusada("o JPEG está corrompido.")
        tamanho = struct.unpack(">H", dados[i:i + 2])[0]
        if tamanho < 2 or i + tamanho > n:
            raise ImagemRecusada("o JPEG está corrompido.")
        corpo = dados[i + 2:i + tamanho]
        manter = True
        if marcador == 0xE1:                                # APP1: Exif ou XMP
            manter = False
            if corpo.startswith(b"Exif\x00\x00"):
                orientacao = ler_orientacao(corpo[6:]) or orientacao
                tirou("Exif (local do GPS, celular, data e hora)")
            elif b"ns.adobe.com/xap" in corpo[:64]:
                tirou("XMP")
            else:
                tirou("bloco APP1")
        elif marcador == 0xE0:                              # APP0: só o JFIF
            manter = corpo.startswith(b"JFIF\x00")
            if not manter:
                tirou("miniatura (JFXX)")
        elif marcador == 0xE2:                              # APP2: só o perfil de cor
            manter = corpo.startswith(b"ICC_PROFILE\x00")
            if not manter:
                tirou("imagens extras (MPF)" if corpo.startswith(b"MPF\x00") else "bloco APP2")
        elif marcador == 0xEE:                              # APP14 Adobe: cores
            manter = corpo.startswith(b"Adobe")
        elif 0xE0 <= marcador <= 0xEF:
            manter = False
            tirou("IPTC/Photoshop" if marcador == 0xED else f"bloco APP{marcador - 0xE0}")
        elif marcador == 0xFE:
            manter = False
            tirou("comentário")
        if manter and marcador == 0xE0 and len(corpo) > 14:
            # O JFIF pode trazer uma miniatura embutida: fica só o cabeçalho, sem ela.
            corpo = corpo[:12] + b"\x00\x00"
            saida += b"\xff\xe0" + struct.pack(">H", len(corpo) + 2) + corpo
            tirou("miniatura (JFIF)")
        elif manter:
            saida += bytes((0xFF, marcador)) + dados[i:i + tamanho]
        i += tamanho
        if marcador == 0xDA:   # início da imagem comprimida: copia até o próximo marcador
            inicio = i
            while i < n:
                if dados[i] == 0xFF and i + 1 < n:
                    seguinte = dados[i + 1]
                    if seguinte == 0x00 or 0xD0 <= seguinte <= 0xD7:
                        i += 2
                        continue
                    if seguinte == 0xFF:
                        i += 1
                        continue
                    break
                i += 1
            saida += dados[inicio:i]
    if not fim_ok:
        saida += b"\xff\xd9"
        avisos.append("o JPEG não tinha o marcador de fim; ele foi completado.")
    if orientacao and orientacao != 1:
        saida[2:2] = exif_so_orientacao(orientacao)
    return bytes(saida), tirados, avisos


# ---------------------------------------------------------------- PNG

MANTER_PNG = {b"tRNS", b"gAMA", b"cHRM", b"sRGB", b"iCCP", b"sBIT", b"bKGD", b"pHYs",
              b"cICP", b"mDCV", b"cLLI", b"acTL", b"fcTL", b"fdAT"}
CRITICOS_PNG = {b"IHDR", b"PLTE", b"IDAT", b"IEND"}


def limpar_png(dados):
    n = len(dados)
    saida = bytearray(dados[:8])
    tirados, avisos = [], []
    i = 8
    fim_ok = False
    while i + 12 <= n:
        tamanho = struct.unpack(">I", dados[i:i + 4])[0]
        tipo = dados[i + 4:i + 8]
        fim = i + 12 + tamanho
        if fim > n:
            raise ImagemRecusada("o PNG está corrompido.")
        if tipo in CRITICOS_PNG or tipo in MANTER_PNG:
            saida += dados[i:fim]
        elif 65 <= tipo[0] <= 90:
            raise ImagemRecusada(f"o PNG tem um bloco desconhecido ({tipo.decode('latin-1')}).")
        else:
            nome = tipo.decode("latin-1")
            if tipo == b"eXIf":
                o = ler_orientacao(dados[i + 8:fim - 4])
                if o and o != 1:
                    avisos.append("a imagem tinha uma orientação no Exif; confira se ela não ficou girada.")
                nome = "Exif"
            elif tipo in (b"tEXt", b"zTXt", b"iTXt"):
                nome = "texto escondido (tEXt/zTXt/iTXt)"
            elif tipo == b"tIME":
                nome = "data de modificação"
            if nome not in tirados:
                tirados.append(nome)
        i = fim
        if tipo == b"IEND":
            fim_ok = True
            if i < n:
                tirados.append(f"{n - i} bytes grudados depois do fim")
            break
    if not fim_ok:
        raise ImagemRecusada("o PNG está incompleto.")
    return bytes(saida), tirados, avisos


# ---------------------------------------------------------------- WebP

def limpar_webp(dados):
    if len(dados) < 20:
        raise ImagemRecusada("o WebP está corrompido.")
    fim_riff = min(8 + struct.unpack("<I", dados[4:8])[0], len(dados))
    pedacos, tirados, avisos = [], [], []
    i = 12
    while i + 8 <= fim_riff:
        tipo = dados[i:i + 4]
        tamanho = struct.unpack("<I", dados[i + 4:i + 8])[0]
        fim = i + 8 + tamanho + (tamanho & 1)
        if i + 8 + tamanho > fim_riff:
            raise ImagemRecusada("o WebP está corrompido.")
        if tipo == b"EXIF":
            o = ler_orientacao(dados[i + 8:i + 8 + tamanho])
            if o and o != 1:
                avisos.append("a imagem tinha uma orientação no Exif; confira se ela não ficou girada.")
            tirados.append("Exif")
        elif tipo == b"XMP ":
            tirados.append("XMP")
        else:
            pedacos.append(bytearray(dados[i:min(fim, fim_riff)]))
        i = fim
    if len(dados) > fim_riff:
        tirados.append(f"{len(dados) - fim_riff} bytes grudados depois do fim")
    for p in pedacos:
        if p[:4] == b"VP8X" and len(p) > 8:
            p[8] &= ~(0x08 | 0x04) & 0xFF      # desliga as marcas de Exif e XMP
    corpo = b"WEBP" + b"".join(bytes(p) for p in pedacos)
    return b"RIFF" + struct.pack("<I", len(corpo)) + corpo, tirados, avisos


# ---------------------------------------------------------------- GIF

def _sub_blocos(dados, j):
    n = len(dados)
    while True:
        if j >= n:
            raise ImagemRecusada("o GIF está corrompido.")
        t = dados[j]
        j += 1 + t
        if t == 0:
            return j


def limpar_gif(dados):
    n = len(dados)
    if n < 13:
        raise ImagemRecusada("o GIF está corrompido.")
    flags = dados[10]
    i = 13 + (3 * 2 ** ((flags & 7) + 1) if flags & 0x80 else 0)
    saida = bytearray(dados[:i])
    tirados = []
    while i < n:
        b = dados[i]
        if b == 0x3B:
            saida.append(0x3B)
            if i + 1 < n:
                tirados.append(f"{n - i - 1} bytes grudados depois do fim")
            return bytes(saida), tirados, []
        if b == 0x21 and i + 2 < n:
            rotulo = dados[i + 1]
            j = _sub_blocos(dados, i + 2)
            programa = dados[i + 3:i + 14] if rotulo == 0xFF else b""
            if rotulo in (0xF9, 0x01) or programa in (b"NETSCAPE2.0", b"ANIMEXTS1.0"):
                saida += dados[i:j]
            else:
                tirados.append("comentário" if rotulo == 0xFE else "extensão de programa")
            i = j
        elif b == 0x2C and i + 10 <= n:
            f = dados[i + 9]
            j = i + 10 + (3 * 2 ** ((f & 7) + 1) if f & 0x80 else 0) + 1
            j = _sub_blocos(dados, j)
            saida += dados[i:j]
            i = j
        else:
            raise ImagemRecusada("o GIF está corrompido.")
    saida.append(0x3B)
    return bytes(saida), tirados, ["o GIF não tinha o marcador de fim; ele foi completado."]


# ---------------------------------------------------------------- SVG

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
# Só o que um desenho precisa. Fica de fora: script, foreignObject, image, a, feImage, iframe...
ELEMENTOS_SVG = {
    "svg", "g", "defs", "symbol", "use", "title", "desc", "metadata", "style",
    "path", "rect", "circle", "ellipse", "line", "polyline", "polygon",
    "text", "tspan", "textPath", "linearGradient", "radialGradient", "stop",
    "clipPath", "mask", "pattern", "marker", "filter",
    "feBlend", "feColorMatrix", "feComponentTransfer", "feComposite", "feConvolveMatrix",
    "feDiffuseLighting", "feDisplacementMap", "feDistantLight", "feDropShadow", "feFlood",
    "feFuncA", "feFuncB", "feFuncG", "feFuncR", "feGaussianBlur", "feMerge", "feMergeNode",
    "feMorphology", "feOffset", "fePointLight", "feSpecularLighting", "feSpotLight",
    "feTile", "feTurbulence", "animate", "animateTransform", "animateMotion",
}
PROIBIDOS_NS = {"http://www.w3.org/1999/xhtml", "http://www.w3.org/1998/Math/MathML"}
PERIGOSO = re.compile(r"javascript:|vbscript:|data:|@import|expression\(|-moz-binding|behavior:", re.I)
URL_CSS = re.compile(r"url\(\s*['\"]?\s*([^)'\"\s]*)", re.I)


def _separar(nome):
    if nome.startswith("{"):
        ns, _, local = nome[1:].partition("}")
        return ns, local
    return "", nome


def _valor_seguro(valor):
    compacto = re.sub(r"[\s\x00-\x1f]", "", valor)
    if PERIGOSO.search(compacto):
        return False
    return all(alvo.startswith("#") or alvo == "" for alvo in URL_CSS.findall(valor))


def conferir_svg(dados):
    try:
        texto = dados.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ImagemRecusada("o SVG não está em UTF-8.")
    if re.search(r"<!ENTITY", texto, re.I) or re.search(r"<!DOCTYPE[^>]*\[", texto, re.I):
        raise ImagemRecusada("o SVG declara entidades (<!ENTITY>), o que um desenho não precisa.")
    if re.search(r"<\?xml-stylesheet", texto, re.I):
        raise ImagemRecusada("o SVG puxa uma folha de estilo de fora.")
    try:
        raiz = ET.fromstring(texto)
    except ET.ParseError as erro:
        raise ImagemRecusada(f"o SVG está mal formado ({erro}).")
    if _separar(raiz.tag) != (SVG_NS, "svg"):
        raise ImagemRecusada("o arquivo não começa com <svg> no padrão do SVG.")
    conhecidos = {"", SVG_NS, XLINK_NS, "http://www.w3.org/XML/1998/namespace"}
    de_programa = False
    for el in raiz.iter():
        if not isinstance(el.tag, str):
            continue
        ns, local = _separar(el.tag)
        if ns in PROIBIDOS_NS:
            raise ImagemRecusada(f"o SVG tem HTML dentro (<{local}>).")
        if ns == SVG_NS and local not in ELEMENTOS_SVG:
            raise ImagemRecusada(f"o SVG tem <{local}>, que pode rodar código ou puxar arquivos de fora.")
        if ns not in conhecidos or local == "metadata":
            de_programa = True
        for nome, valor in el.attrib.items():
            ans, alocal = _separar(nome)
            if ans not in conhecidos:
                de_programa = True
            if alocal.lower().startswith("on"):
                raise ImagemRecusada(f"o SVG tem o evento {alocal}=, que roda código.")
            if alocal == "href" and ans in ("", XLINK_NS) and not valor.strip().startswith("#"):
                raise ImagemRecusada("o SVG aponta para um arquivo ou endereço de fora.")
            if alocal == "attributeName" and valor.strip().lower() in ("href", "xlink:href"):
                raise ImagemRecusada("o SVG tem uma animação que troca links.")
            if not _valor_seguro(valor):
                raise ImagemRecusada(f"o SVG tem um valor perigoso em {alocal}=.")
        if local == "style" and el.text and not _valor_seguro(el.text):
            raise ImagemRecusada("o SVG tem um estilo que puxa coisas de fora.")
    avisos = []
    if de_programa:
        avisos.append("o SVG guarda dados do programa de desenho (às vezes o nome do arquivo no seu "
                      "computador). Exporte como “SVG simples” ou “SVG otimizado”.")
    return dados, [], avisos
