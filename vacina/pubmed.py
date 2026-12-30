"""Busca de artigos na API oficial do PubMed (E-utilities)."""
import re
import time
import urllib.parse
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import List

from .rede import ErroRede, baixar, baixar_json

BASE = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
PAUSA = 0.4  # o NCBI pede no máximo 3 consultas por segundo
LIMITE_TEXTO = 150_000  # caracteres

BUSCA = """
(vaccin*[tiab] OR immuniz*[tiab] OR immunis*[tiab]) AND hasabstract AND (
  "vaccine effectiveness"[tiab] OR "vaccine safety"[tiab] OR "test-negative"[tiab]
  OR "self-controlled"[tiab] OR "target trial"[tiab] OR pharmacovigilance[tiab]
  OR "adverse events following immunization"[tiab]
  OR "adverse events following immunisation"[tiab]
  OR ((dengue[tiab] OR influenza[tiab] OR chikungunya[tiab] OR covid-19[tiab])
      AND (effectiveness[tiab] OR efficacy[tiab] OR safety[tiab])
      AND (cohort[tiab] OR "case-control"[tiab] OR trial[tiab])))
"""

PREFIXOS_PREPRINT = ("10.1101/", "10.21203/", "10.2139/", "10.20944/", "10.64898/")
TIPOS_EXCLUIDOS = {
    "Comment", "Editorial", "Letter", "News", "Case Reports", "Published Erratum",
    "Retraction Notice", "Retraction of Publication", "Clinical Trial Protocol",
}
DESENHOS = {
    "test-negative": 4, "self-controlled": 4, "target trial": 4, "case-control": 2,
    "cohort": 2, "randomized": 2, "randomised": 2, "meta-analysis": 2,
    "pharmacovigilance": 2, "surveillance": 1,
}
TEMAS = {
    "vaccine effectiveness": 3, "vaccine safety": 3, "adverse events following": 3,
    "dengue": 2, "chikungunya": 2, "influenza": 1, "covid-19": 1,
}
FORA_DO_FOCO = ("hesitancy", "willingness", "acceptance", "attitudes", "mice", "murine",
                "veterinary", "cattle", "swine", "in vitro")
NOTA_MINIMA = 6


@dataclass
class Artigo:
    pmid: str
    doi: str
    titulo: str
    autores: List[str]
    revista: str
    ano: str
    resumo: str
    tipos: List[str] = field(default_factory=list)
    pmcid: str = ""
    retratado: bool = False
    preocupacao: bool = False
    preprint: bool = False
    classico: bool = False

    @property
    def link(self):
        return f"https://pubmed.ncbi.nlm.nih.gov/{self.pmid}/"


def _url(servico, **parametros):
    parametros["tool"] = "vacina_diaria"
    return BASE + servico + ".fcgi?" + urllib.parse.urlencode(parametros)


def _texto(no):
    return re.sub(r"\s+", " ", "".join(no.itertext())).strip() if no is not None else ""


def _xml(conteudo):
    try:
        return ET.fromstring(conteudo)
    except ET.ParseError as erro:
        raise ErroRede("PubMed devolveu um XML inválido") from erro


def buscar_ids(termo=BUSCA, dias=None, maximo=60):
    parametros = {"db": "pubmed", "term": " ".join(termo.split()), "retmode": "json",
                  "retmax": maximo}
    if dias:
        parametros.update(datetype="edat", reldate=dias)
    dados = baixar_json(_url("esearch", **parametros))
    time.sleep(PAUSA)
    try:
        return dados["esearchresult"]["idlist"]
    except KeyError as erro:
        raise ErroRede("PubMed devolveu uma busca sem resultado legível") from erro


def ler_artigos(xml):
    artigos = []
    for no in _xml(xml).findall("PubmedArticle"):
        citacao = no.find("MedlineCitation")
        artigo = citacao.find("Article")
        # Só os identificadores do próprio artigo; o XML também traz os das referências.
        ids = {i.get("IdType"): (i.text or "").strip()
               for i in no.findall("PubmedData/ArticleIdList/ArticleId")}
        doi = ids.get("doi", "")
        if not doi:
            for local in artigo.findall("ELocationID[@EIdType='doi']"):
                doi = (local.text or "").strip()
        autores = []
        for autor in artigo.findall("AuthorList/Author"):
            nome = " ".join(filter(None, (autor.findtext("LastName"), autor.findtext("Initials"))))
            nome = nome or autor.findtext("CollectiveName") or ""
            if nome:
                autores.append(nome)
        partes = []
        for parte in artigo.findall("Abstract/AbstractText"):
            rotulo = parte.get("Label")
            partes.append((rotulo + ": " if rotulo else "") + _texto(parte))
        tipos = [_texto(t) for t in artigo.findall("PublicationTypeList/PublicationType")]
        relacoes = {c.get("RefType") for c in
                    citacao.findall("CommentsCorrectionsList/CommentsCorrections")}
        titulo = _texto(artigo.find("ArticleTitle"))
        data = artigo.find("Journal/JournalIssue/PubDate")
        ano = re.search(r"\d{4}", _texto(data))
        artigos.append(Artigo(
            pmid=citacao.findtext("PMID"), doi=doi, titulo=titulo, autores=autores,
            revista=artigo.findtext("Journal/Title") or "", ano=ano.group() if ano else "",
            resumo="\n".join(partes), tipos=tipos, pmcid=ids.get("pmc", ""),
            retratado="Retracted Publication" in tipos or "RetractionIn" in relacoes,
            preocupacao="ExpressionOfConcernIn" in relacoes,
            preprint="Preprint" in tipos or doi.lower().startswith(PREFIXOS_PREPRINT),
        ))
    return artigos


def obter(pmids):
    if not pmids:
        return []
    xml = baixar(_url("efetch", db="pubmed", id=",".join(pmids), retmode="xml"))
    time.sleep(PAUSA)
    return ler_artigos(xml)


def nota(artigo):
    """Pontua o interesse do artigo. Regra simples e visível, sem IA."""
    titulo = artigo.titulo.lower()
    if (set(artigo.tipos) & TIPOS_EXCLUIDOS or "protocol" in titulo
            or not artigo.resumo or not artigo.doi):
        return -1
    tudo = titulo + " " + artigo.resumo.lower()
    total = 0
    for pesos in (DESENHOS, TEMAS):
        total += sum(p for termo, p in pesos.items() if termo in tudo)
        total += sum(p for termo, p in pesos.items() if termo in titulo)
    if re.search(r"\bCI\b|confidence interval|credible interval", artigo.resumo):
        total += 3
    if "brazil" in tudo or "latin america" in tudo:
        total += 2
    total -= 6 * any(termo in titulo for termo in FORA_DO_FOCO)
    total -= 3 * artigo.preprint
    return total


def texto_completo(artigo):
    """Texto completo aberto no PMC, ou "" se não houver."""
    if not artigo.pmcid:
        return ""
    raiz = _xml(baixar(_url("efetch", db="pmc", id=artigo.pmcid.replace("PMC", ""),
                            retmode="xml")))
    time.sleep(PAUSA)
    corpo = raiz.find(".//article/body")
    if corpo is None:
        return ""
    texto = re.sub(r"\s+", " ", " ".join(corpo.itertext())).strip()
    # Longo demais: melhor usar só o resumo e dizer isso do que cortar em silêncio.
    return texto if 3000 < len(texto) <= LIMITE_TEXTO else ""
