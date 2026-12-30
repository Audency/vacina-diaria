"""Confere no Crossref se o DOI existe, se é deste artigo e se houve retratação."""
import difflib
import html
import re
import urllib.parse
from dataclasses import dataclass

from .rede import NaoEncontrado, baixar_json


@dataclass
class Conferencia:
    valido: bool
    motivo: str = ""
    retratado: bool = False
    preocupacao: bool = False
    preprint: bool = False


def _limpar(titulo):
    titulo = re.sub(r"<[^>]+>", "", html.unescape(titulo)).lower()
    titulo = re.sub(r"^\s*(retracted|withdrawn)( article)?\s*:\s*", "", titulo)
    return re.sub(r"\W+", " ", titulo).strip()


def conferir(doi, titulo):
    if not re.fullmatch(r"10\.\d{4,9}/\S+", doi or ""):
        return Conferencia(False, "formato de DOI inválido")
    try:
        dados = baixar_json("https://api.crossref.org/works/" + urllib.parse.quote(doi, safe=""))
    except NaoEncontrado:
        return Conferencia(False, "DOI não existe no Crossref")
    obra = dados["message"]
    oficial = (obra.get("title") or [""])[0]
    a, b = _limpar(titulo), _limpar(oficial)
    parecido = difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()
    contido = min(len(a), len(b)) > 25 and (a in b or b in a)
    if parecido < 0.8 and not contido:
        return Conferencia(False, "o DOI pertence a outro título")
    avisos = {str(u.get("type", "")).lower() for u in obra.get("updated-by") or []}
    return Conferencia(
        True,
        retratado=bool(avisos & {"retraction", "withdrawal", "removal", "partial_retraction"})
        or bool(re.match(r"\s*(retracted|withdrawn)\b", oficial, re.I)),
        preocupacao="expression_of_concern" in avisos,
        preprint=obra.get("type") == "posted-content",
    )
