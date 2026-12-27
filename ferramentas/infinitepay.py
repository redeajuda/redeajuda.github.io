# -*- coding: utf-8 -*-
"""
Confere a InfiniteTag, o nome que diz à InfinitePay em qual conta o dinheiro cai.

    infinitepay.conferir("$minha-loja")     ->  "minha-loja"

Levanta ValueError com uma explicação em português quando não serve. Aqui só dá para conferir o formato: se a tag é
da pessoa certa, quem confere é o dono da conta (veja a trava, no gerar.py).
A mesma regra está no assets/painel.js.
"""
import re

# O endereço em que o site cria o pagamento (assets/site.js) e o painel testa a conta (assets/painel.js).
API = "https://api.checkout.infinitepay.io"
_TAG = re.compile(r"\$?([a-z0-9_][a-z0-9._-]{1,59})", re.I | re.A)


def conferir(bruta):
    """Devolve a tag sem o $ da frente, com as letras do jeito que a pessoa escreveu."""
    achada = _TAG.fullmatch(bruta.strip() if isinstance(bruta, str) else "")
    if not achada:
        raise ValueError(f"'{bruta}' não é uma InfiniteTag. É o nome da conta na InfinitePay, que começa com $ e não tem "
                         "espaço nem acento (ex.: $minha-loja).")
    return achada.group(1)
