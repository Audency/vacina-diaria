"""Acesso à internet, com novas tentativas e identificação honesta do programa."""
import json
import time
import urllib.error
import urllib.request

AGENTE = "VacinaDiaria/1.0 (uso pessoal, nao comercial)"


class ErroRede(Exception):
    """O site não respondeu direito. Não quer dizer que o conteúdo não existe."""


class NaoEncontrado(Exception):
    """O site respondeu que o endereço não existe (erro 404)."""


def baixar(url, tentativas=3, espera=2):
    for n in range(1, tentativas + 1):
        try:
            pedido = urllib.request.Request(url, headers={"User-Agent": AGENTE})
            with urllib.request.urlopen(pedido, timeout=30) as resposta:
                return resposta.read()
        except urllib.error.HTTPError as erro:
            if erro.code == 404:
                raise NaoEncontrado(url) from erro
            if erro.code < 500 and erro.code != 429:
                raise ErroRede(f"{url}: HTTP {erro.code}") from erro
            falha = erro
        except (OSError, TimeoutError) as erro:
            falha = erro
        if n < tentativas:
            time.sleep(espera * n)
    raise ErroRede(f"{url}: {falha}") from falha


def baixar_json(url):
    try:
        return json.loads(baixar(url))
    except ValueError as erro:
        raise ErroRede(f"{url}: resposta não é JSON") from erro
