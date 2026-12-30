"""Prepara e envia a edição do dia.

    python3 -m vacina.principal --previa   gera previa.html, sem enviar
    python3 -m vacina.principal            envia de verdade
"""
import argparse
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone

from . import correio, crossref, extrato, ia, noticias, publicacao, pubmed
from .checagem import conferir_resumo
from .historico import Historico
from .rede import ErroRede, NaoEncontrado

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAO_PAULO = timezone(timedelta(hours=-3))  # sem horário de verão desde 2019


def carregar_env(caminho):
    """Lê o .env local, se existir. Não substitui o que já está no ambiente."""
    if os.path.exists(caminho):
        with open(caminho, encoding="utf-8") as arquivo:
            for linha in arquivo:
                chave, igual, valor = linha.strip().partition("=")
                if igual and valor and not chave.startswith("#"):
                    os.environ.setdefault(chave.strip(), valor.strip().strip("\"'"))


def _json(nome):
    with open(os.path.join(RAIZ, "dados", nome), encoding="utf-8") as arquivo:
        return json.load(arquivo)


def aprovar(artigo, historico, avisos):
    """Todas as barreiras que um artigo precisa passar."""
    if historico.repetido(artigo):
        return False
    if artigo.retratado:
        avisos.append(f"Artigo descartado por retratação (PubMed): PMID {artigo.pmid}.")
        return False
    try:
        c = crossref.conferir(artigo.doi, artigo.titulo)
    except (ErroRede, KeyError) as erro:
        avisos.append(f"PMID {artigo.pmid} descartado: Crossref indisponível "
                      f"({type(erro).__name__}).")
        return False
    if not c.valido:
        avisos.append(f"PMID {artigo.pmid} descartado: {c.motivo}.")
        return False
    if c.retratado:
        avisos.append(f"Artigo descartado por retratação (Crossref): PMID {artigo.pmid}.")
        return False
    artigo.preprint = artigo.preprint or c.preprint
    artigo.preocupacao = artigo.preocupacao or c.preocupacao
    return True


def escolher_artigo(historico, avisos):
    try:
        recentes = pubmed.obter(pubmed.buscar_ids(dias=14))
        bons = [a for a in recentes if pubmed.nota(a) >= pubmed.NOTA_MINIMA]
        for artigo in sorted(bons, key=pubmed.nota, reverse=True)[:10]:
            if aprovar(artigo, historico, avisos):
                return artigo
        usados = {a["pmid"] for a in historico.artigos()}
        livres = [c["pmid"] for c in _json("classicos.json") if c["pmid"] not in usados]
        for artigo in pubmed.obter(livres):
            artigo.classico = True
            if aprovar(artigo, historico, avisos):
                return artigo
    except (ErroRede, NaoEncontrado) as erro:
        avisos.append(f"PubMed indisponível hoje ({type(erro).__name__}).")
    return None


def ia_ligada():
    """A IA é paga: só liga com pedido explícito, mesmo que exista uma chave."""
    return os.environ.get("USAR_IA", "").lower() == "sim"


def ler_e_resumir(artigo, avisos):
    texto, leitura = artigo.resumo, "Lido: só o resumo (abstract)"
    try:
        completo = pubmed.texto_completo(artigo)
        if completo:
            texto, leitura = artigo.resumo + "\n\n" + completo, "Lido: texto completo (PMC)"
    except (ErroRede, NaoEncontrado):
        avisos.append("Texto completo indisponível; usei só o resumo.")
    if not texto.strip():
        avisos.append("O PubMed não traz resumo deste artigo e não há texto completo aberto.")
        return None, "Nenhum texto disponível para leitura"
    try:
        bruto = ia.resumir(artigo, texto, leitura)
    except ia.ErroIA as erro:
        avisos.append(f"Resumo da IA não foi gerado: {erro}.")
        return None, "Artigo não resumido nesta edição"
    resumo, novos = conferir_resumo(bruto, artigo.titulo + "\n" + texto)
    avisos += novos
    return resumo, leitura


def revisao_semanal(hoje, historico, conceitos, avisos):
    inicio = (hoje - timedelta(days=6)).isoformat()
    semana = [e for e in historico.envios if inicio <= e["data"] <= hoje.isoformat()]
    vistos = [e["conceito"] for e in semana if e.get("conceito")]
    ordem = ([c for c in conceitos if c["id"] in vistos]
             + [c for c in conceitos if c["id"] not in vistos])
    retratados = []
    # Um artigo já enviado pode ser retratado depois.
    for a in historico.artigos()[-60:]:
        try:
            if crossref.conferir(a["doi"], a["titulo"]).retratado:
                retratados.append(a["pmid"])
                avisos.append(f"RETRATADO depois do envio: {a['titulo']} (PMID {a['pmid']}).")
        except (ErroRede, KeyError):
            avisos.append(f"Não consegui reconferir o PMID {a['pmid']}.")
    return {"data": hoje, "avisos": avisos, "perguntas": ordem[:5], "retratados": retratados,
            "semana": [e["artigo"] for e in semana if e.get("artigo")]}


def preparar(hoje, historico, usar_ia=False):
    avisos, conceitos = [], _json("conceitos.json")
    if hoje.weekday() == 6:
        return revisao_semanal(hoje, historico, conceitos, avisos)
    usados = sum(1 for e in historico.envios if e.get("conceito"))
    artigo = escolher_artigo(historico, avisos)
    edicao = {"data": hoje, "artigo": artigo, "avisos": avisos,
              "conceito": conceitos[usados % len(conceitos)],
              "noticias": noticias.escolher(hoje, historico.noticias(), avisos)}
    if artigo and usar_ia:
        edicao["resumo"], edicao["leitura"] = ler_e_resumir(artigo, avisos)
    if artigo and not edicao.get("resumo"):
        if artigo.resumo:
            edicao["extrato"] = extrato.extrair(artigo)
            edicao["leitura"] = "Lido: só o resumo (abstract)"
        else:
            edicao["leitura"] = "O PubMed não traz resumo deste artigo; leia pelo link"
    return edicao


def executar(hoje, historico, forcar=False, enviar=correio.enviar, arquivo_site=None):
    """Só registra no histórico depois que o envio dá certo."""
    if historico.enviado_em(hoje.isoformat()) and not forcar:
        print("A edição de hoje já foi enviada.")
        return 0
    edicao = preparar(hoje, historico, ia_ligada())
    try:
        enviar(*correio.montar(edicao))
    except correio.ErroEnvio as erro:
        print(f"ERRO no envio: {erro}", file=sys.stderr)
        return 1
    historico.registrar(hoje.isoformat(), edicao.get("artigo"), edicao.get("noticias", ()),
                        edicao["conceito"]["id"] if edicao.get("conceito") else None)
    if arquivo_site:
        publicacao.publicar(edicao, arquivo_site)
    print("Edição enviada.")
    return 0


def main():
    opcoes = argparse.ArgumentParser(description="Vacina Diária")
    opcoes.add_argument("--previa", action="store_true", help="gera previa.html, sem enviar")
    opcoes.add_argument("--testar-gmail", action="store_true",
                        help="testa a senha do Gmail, sem enviar")
    opcoes.add_argument("--forcar", action="store_true", help="envia mesmo se já enviou hoje")
    opcoes.add_argument("--data", type=date.fromisoformat, help="simula outra data (só na prévia)")
    args = opcoes.parse_args()
    if args.data and not args.previa:
        opcoes.error("--data só funciona junto com --previa")
    carregar_env(os.path.join(RAIZ, ".env"))
    if args.testar_gmail:
        try:
            correio.testar_acesso()
        except correio.ErroEnvio as erro:
            print(f"ERRO: {erro}", file=sys.stderr)
            return 1
        print("O Gmail aceitou a senha. Nada foi enviado.")
        return 0
    hoje = args.data or datetime.now(SAO_PAULO).date()
    historico = Historico(os.path.join(RAIZ, "dados", "historico.json"))
    if args.previa:
        assunto, html, texto = correio.montar(preparar(hoje, historico))
        with open(os.path.join(RAIZ, "previa.html"), "w", encoding="utf-8") as arquivo:
            arquivo.write(html)
        print(assunto + "\n" + texto)
        return 0
    return executar(hoje, historico, args.forcar,
                    arquivo_site=os.path.join(RAIZ, "site", "dados", "edicoes.json"))


if __name__ == "__main__":
    sys.exit(main())
