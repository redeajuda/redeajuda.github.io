# -*- coding: utf-8 -*-
"""
Confere e arruma chaves PIX no formato que o Banco Central usa (DICT).

    tipo, chave, avisos = chaves_pix.conferir("123.456.789-09")

Levanta ValueError com uma explicação em português quando a chave não serve.
Uma chave errada no site manda o dinheiro para outra pessoa ou faz o PIX falhar,
por isso aqui nada é "adivinhado": na dúvida, o gerador para e pergunta.
"""
import re

TIPOS = ("CPF", "CNPJ", "telefone", "e-mail", "chave aleatória")
_EMAIL = re.compile(
    r"[a-z0-9.!#$&'*+/=?^_`{|}~-]+@[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    r"(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+")
_ALEATORIA = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_DDD = re.compile(r"[1-9][1-9]")


def cpf_valido(cpf):
    if not re.fullmatch(r"\d{11}", cpf) or cpf == cpf[0] * 11:
        return False
    for n in (9, 10):
        soma = sum(int(cpf[i]) * (n + 1 - i) for i in range(n))
        if (soma * 10) % 11 % 10 != int(cpf[n]):
            return False
    return True


def cnpj_valido(cnpj):
    """CNPJ só de números ou o alfanumérico (a partir de julho de 2026): 12 letras ou
    números e 2 dígitos verificadores. Cada caractere vale o código ASCII menos 48."""
    if not re.fullmatch(r"[0-9A-Z]{12}\d{2}", cnpj) or cnpj == cnpj[0] * 14:
        return False
    valores = [ord(ch) - 48 for ch in cnpj]
    for n in (12, 13):
        pesos = [(i % 8) + 2 for i in range(n)][::-1]   # 2 a 9, da direita para a esquerda
        resto = sum(v * p for v, p in zip(valores[:n], pesos)) % 11
        if (0 if resto < 2 else 11 - resto) != valores[n]:
            return False
    return True


def _telefone(digitos):
    """digitos: só números, começando por 55. Devolve a chave +55... ou None."""
    if not digitos.startswith("55"):
        return None
    resto = digitos[2:]
    if not _DDD.fullmatch(resto[:2]):
        return None
    numero = resto[2:]
    if len(numero) == 9 and numero.startswith("9"):
        return "+" + digitos
    if len(numero) == 8 and numero[0] in "2345":
        return "+" + digitos
    return None


def parece_celular(digitos):
    return len(digitos) == 11 and bool(_DDD.fullmatch(digitos[:2])) and digitos[2] == "9"


def conferir(bruta):
    """Devolve (tipo, chave_arrumada, avisos)."""
    if not isinstance(bruta, str) or not bruta.strip():
        raise ValueError("a chave PIX está vazia.")
    chave = bruta.strip()
    avisos = []
    if re.search(r"\s", chave) and "@" in chave:
        raise ValueError("a chave de e-mail tem espaço no meio.")
    if not re.sub(r"\s", "", chave).isascii():
        raise ValueError(f"'{chave}' tem letras ou números que não existem em chave PIX.")

    if "@" in chave:
        email = chave.lower()
        if len(email) > 77:
            raise ValueError("chave de e-mail com mais de 77 letras não existe no PIX.")
        if not _EMAIL.fullmatch(email):
            raise ValueError(f"'{chave}' não parece um e-mail válido.")
        if email != chave:
            avisos.append("o e-mail foi escrito em minúsculas, como o PIX guarda.")
        return "e-mail", email, avisos

    if _ALEATORIA.fullmatch(chave.lower()):
        return "chave aleatória", chave.lower(), avisos

    if chave.startswith("+"):
        digitos = re.sub(r"[\s().-]", "", chave[1:])
        if not digitos.isdigit():
            raise ValueError(f"'{chave}' não parece um telefone.")
        tel = _telefone(digitos)
        if not tel:
            raise ValueError(f"'{chave}' não é um telefone do Brasil válido: use +55, o DDD e o número "
                             "(ex.: +5511912345678).")
        avisos.append("a chave é um telefone e aparece para todo mundo no site. Para mais "
                      "privacidade, prefira uma chave aleatória.")
        return "telefone", tel, avisos

    sem_pontos = re.sub(r"[\s./()-]", "", chave).upper()
    if re.fullmatch(r"\d{11}", sem_pontos):
        if cpf_valido(sem_pontos):
            if parece_celular(sem_pontos):
                avisos.append(f"'{chave}' foi lida como CPF, mas também parece um celular. Se for "
                              f"celular, escreva +55{sem_pontos}.")
            avisos.append("a chave é um CPF e aparece para todo mundo no site. Para mais privacidade, "
                          "prefira uma chave aleatória ou de e-mail.")
            return "CPF", sem_pontos, avisos
        if parece_celular(sem_pontos):
            raise ValueError(f"'{chave}' parece um celular. Chave de telefone começa com +55: "
                             f"escreva +55{sem_pontos}.")
        raise ValueError(f"'{chave}' não é um CPF válido (os dígitos verificadores não batem).")
    if re.fullmatch(r"[0-9A-Z]{12}\d{2}", sem_pontos):
        if cnpj_valido(sem_pontos):
            return "CNPJ", sem_pontos, avisos
        raise ValueError(f"'{chave}' não é um CNPJ válido (os dígitos verificadores não batem).")
    so_digitos = re.sub(r"\D", "", chave)
    if so_digitos == sem_pontos and len(so_digitos) in (12, 13):
        tel = _telefone(so_digitos)
        if tel:
            raise ValueError(f"'{chave}' parece um telefone. Escreva com o + na frente: {tel}.")
    if len(so_digitos) == 10 and so_digitos == sem_pontos:
        raise ValueError(f"'{chave}' parece um telefone. Chave de telefone começa com +55 e o DDD.")
    raise ValueError(f"'{chave}' não é CPF, CNPJ, telefone (+55...), e-mail nem chave aleatória.")


def nome_no_codigo(texto, maximo):
    """O que vai no código PIX (sem acento, maiúsculas, só letras, números e espaço).
    Igual à função limpar() do site.js."""
    import unicodedata
    sem_acento = "".join(ch for ch in unicodedata.normalize("NFD", str(texto or ""))
                         if not unicodedata.combining(ch))
    limpo = re.sub(r"\s+", " ", re.sub(r"[^A-Za-z0-9 ]", "", sem_acento)).strip()
    return limpo.upper()[:maximo]
