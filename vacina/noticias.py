"""Notícias oficiais. Usa só título, data e link, sem copiar o conteúdo dos sites."""
import html
import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from email.utils import parsedate_to_datetime

from .rede import ErroRede, NaoEncontrado, baixar, baixar_json

MESES = ("janeiro fevereiro marco abril maio junho julho agosto setembro outubro "
         "novembro dezembro").split()
TEMAS = re.compile(r"vacin|vaccin|vacun|imuniz|inmuniz|immuni[sz]|esavi|farmacovigil|"
                   r"pharmacovigil|dengue|influenza|\bgripe\b|chikungunya|covid", re.I)
PRIORIDADE = re.compile(r"vacin|vaccin|vacun|imuniz|inmuniz|immuni[sz]|esavi|"
                        r"farmacovigil|pharmacovigil", re.I)


@dataclass
class Noticia:
    fonte: str
    titulo: str
    link: str
    data: date


def _rss(xml):
    try:
        raiz = ET.fromstring(xml)
    except ET.ParseError as erro:
        raise ErroRede("feed inválido") from erro
    for item in raiz.iter():
        if item.tag.rpartition("}")[2] == "item":
            yield {f.tag.rpartition("}")[2]: (f.text or "").strip() for f in item}


def oms(hoje):
    # O RSS antigo da OMS ainda responde, mas parou em 2020. Esta é a API do próprio site.
    dados = baixar_json("https://www.who.int/api/news/newsitems?sf_culture=en&$top=30"
                        "&$orderby=PublicationDateAndTime%20desc"
                        "&$select=Title,ItemDefaultUrl,PublicationDateAndTime")
    return [Noticia("OMS", n["Title"].strip(), "https://www.who.int/news/item" + n["ItemDefaultUrl"],
                    date.fromisoformat(n["PublicationDateAndTime"][:10])) for n in dados["value"]]


def opas(hoje):
    return [Noticia("OPAS", i["title"], i["link"], parsedate_to_datetime(i["pubDate"]).date())
            for i in _rss(baixar("https://www.paho.org/en/rss.xml"))]


def _saude_itens(pagina):
    achados = re.finditer(
        r'<h2 class="titulo">\s*<a href="([^"]+)"[^>]*>(.*?)</a>'
        r'(?:(?!<h2 class="titulo">).)*?<span class="data">\s*(\d\d)/(\d\d)/(\d{4})',
        pagina, re.S)
    return [Noticia("Ministério da Saúde", html.unescape(re.sub(r"<[^>]+>", "", t)).strip(),
                    html.unescape(l), date(int(a), int(m), int(d)))
            for l, t, d, m, a in (x.groups() for x in achados)]


def saude(hoje):
    # O RSS do Ministério omite notícias recentes; a página do mês traz as mais novas primeiro.
    saida = []
    for dia in {hoje.replace(day=1), (hoje - timedelta(days=7)).replace(day=1)}:
        url = (f"https://www.gov.br/saude/pt-br/assuntos/noticias/{dia.year}/"
               f"{MESES[dia.month - 1]}")
        try:
            saida += _saude_itens(baixar(url).decode("utf-8", "replace"))
        except NaoEncontrado:
            continue  # a pasta do mês ainda não foi criada
    return saida


def _anvisa_itens(pagina):
    achados = re.finditer(
        r'"@id":("[^"]+"),"@type":"News Item".{0,3000}?"effective":"(\d{4}-\d\d-\d\d)'
        r'.{0,3000}?"title":("(?:[^"\\]|\\.)*")', pagina, re.S)
    return [Noticia("Anvisa", json.loads(t).strip(), json.loads(l), date.fromisoformat(d))
            for l, d, t in (a.groups() for a in achados)]


def anvisa(hoje):
    # Sem RSS nos endereços testados: lê os destaques das duas páginas públicas de notícias.
    return [n for url in ("https://www.gov.br/anvisa/pt-br",
                          "https://www.gov.br/anvisa/pt-br/comunicacao/noticias")
            for n in _anvisa_itens(baixar(url).decode("utf-8", "replace"))]


FONTES = {"OMS": oms, "OPAS": opas, "Ministério da Saúde": saude, "Anvisa": anvisa}


def escolher(hoje, ja_enviadas, avisos, fontes=None, dias=7, maximo=2):
    """Até 2 notícias recentes, de fontes diferentes. Fonte com defeito vira aviso."""
    candidatas = {}
    for nome, ler in (fontes or FONTES).items():
        try:
            itens = ler(hoje)
        except (ErroRede, NaoEncontrado, KeyError, ValueError, TypeError) as erro:
            avisos.append(f"{nome}: fonte indisponível hoje ({type(erro).__name__}).")
            continue
        if not itens or max(n.data for n in itens) < hoje - timedelta(days=30):
            avisos.append(f"{nome}: nenhuma notícia recente; a fonte pode ter mudado.")
        for n in itens:
            if (hoje - timedelta(days=dias) <= n.data <= hoje + timedelta(days=1)
                    and TEMAS.search(n.titulo) and n.link.startswith("https://")
                    and n.link not in ja_enviadas):
                candidatas[n.link] = n
    ordem = sorted(candidatas.values(),
                   key=lambda n: (bool(PRIORIDADE.search(n.titulo)), n.data), reverse=True)
    escolhidas = []
    for n in ordem:
        if n.fonte not in {e.fonte for e in escolhidas}:
            escolhidas.append(n)
    escolhidas += [n for n in ordem if n not in escolhidas]
    return escolhidas[:maximo]
