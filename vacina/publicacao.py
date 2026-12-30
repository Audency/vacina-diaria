"""Grava a edição para o app. O arquivo é PÚBLICO: nada de e-mail nem texto integral."""
import json
import os

from . import extrato


def _resultado(edicao):
    """Só uma citação curta; o resumo completo o app busca direto no PubMed."""
    for nome, texto, literal in edicao.get("extrato") or []:
        if nome == "Resultado com IC 95%" and literal:
            frase = extrato.frases(texto)[0]
            return frase if len(frase) <= 500 else ""
    return ""


def converter(edicao):
    saida = {"data": edicao["data"].isoformat(), "avisos": edicao["avisos"]}
    if edicao.get("semana") is not None:
        saida.update(tipo="semana", semana=[a["pmid"] for a in edicao["semana"]],
                     perguntas=edicao["perguntas"])
        return saida
    saida.update(tipo="dia", conceito=edicao["conceito"], artigo=None, noticias=[
        {"titulo": n.titulo, "link": n.link, "fonte": n.fonte, "data": n.data.isoformat()}
        for n in edicao["noticias"]])
    a = edicao.get("artigo")
    if a:
        desenho = extrato.desenho(a) or ("", "")
        saida["artigo"] = {
            "pmid": a.pmid, "doi": a.doi, "titulo": a.titulo, "autores": a.autores[:6],
            "mais_autores": len(a.autores) > 6, "revista": a.revista, "ano": a.ano,
            "pmcid": a.pmcid, "preprint": a.preprint, "preocupacao": a.preocupacao,
            "classico": a.classico, "retratado": False, "leitura": edicao["leitura"],
            "desenho": desenho[0], "vies": desenho[1], "resultado": _resultado(edicao)}
    return saida


def publicar(edicao, caminho):
    edicoes = []
    if os.path.exists(caminho):
        with open(caminho, encoding="utf-8") as arquivo:
            edicoes = json.load(arquivo)
    nova = converter(edicao)
    edicoes = [e for e in edicoes if e["data"] != nova["data"]] + [nova]
    for e in edicoes:
        if e.get("artigo") and e["artigo"]["pmid"] in edicao.get("retratados", ()):
            e["artigo"]["retratado"] = True
    edicoes.sort(key=lambda e: e["data"], reverse=True)
    with open(caminho + ".tmp", "w", encoding="utf-8") as arquivo:
        json.dump(edicoes, arquivo, ensure_ascii=False, indent=1)
    os.replace(caminho + ".tmp", caminho)
