"""Monta o e-mail e envia pelo Gmail."""
import os
import smtplib
import ssl
import time
from email.message import EmailMessage
from html import escape
from urllib.parse import quote

NOMES = {"pergunta": "Pergunta", "desenho": "Desenho", "populacao": "População",
         "resultado": "Resultado", "principal_vies": "Principal viés",
         "muda_na_pratica": "O que muda na prática"}


class ErroEnvio(Exception):
    pass


def _autores(lista):
    return ", ".join(lista[:3]) + (" et al." if len(lista) > 3 else "")


def _p(texto, estilo=""):
    return f'<p style="margin:8px 0;{estilo}">{texto}</p>'


def _h(texto):
    return f'<h2 style="font-size:18px;color:#0b5c55;margin:26px 0 8px">{escape(texto)}</h2>'


def _link(url, texto):
    return f'<a href="{escape(url, quote=True)}" style="color:#0b5c55">{escape(texto)}</a>'


def montar(e):
    """Recebe a edição do dia (dicionário) e devolve (assunto, html, texto)."""
    h, t = [], []

    def linha(html, texto):
        h.append(html)
        t.append(texto)

    def secao(titulo):
        linha(_h(titulo), "\n" + titulo.upper())

    assunto = f"Vacina Diária · {e['data']:%d/%m/%Y}"
    if e.get("semana") is not None:
        assunto = f"Vacina Diária · revisão da semana · {e['data']:%d/%m/%Y}"
        secao("Artigos da semana")
        for a in e["semana"]:
            url = f"https://pubmed.ncbi.nlm.nih.gov/{a['pmid']}/"
            linha(_p(_link(url, a["titulo"])), f"- {a['titulo']}\n  {url}")
        if not e["semana"]:
            linha(_p("Nenhum artigo registrado nesta semana."), "Nenhum artigo registrado.")
        secao("5 perguntas para revisar")
        for n, c in enumerate(e["perguntas"], 1):
            linha(_p(f"<b>{n}.</b> {escape(c['pergunta'])}"), f"{n}. {c['pergunta']}")
        secao("Respostas")
        for n, c in enumerate(e["perguntas"], 1):
            linha(_p(f"<b>{n}.</b> {escape(c['resposta'])}"), f"{n}. {c['resposta']}")
    else:
        a = e.get("artigo")
        secao("Artigo clássico" if a and a.classico else "Artigo principal")
        if a:
            selos = [e["leitura"]]
            if a.preprint:
                selos.insert(0, "PREPRINT: ainda sem revisão por pares")
            if a.preocupacao:
                selos.insert(0, "ATENÇÃO: há expressão de preocupação publicada")
            linha(_p(f"<b>{escape(a.titulo)}</b>", "font-size:17px"), a.titulo)
            dados = f"{_autores(a.autores).rstrip('.')}. {a.revista}, {a.ano}."
            linha(_p(escape(dados), "color:#555"), dados)
            for s in selos:
                linha(_p(escape(s), "background:#fff4d6;padding:6px 10px"), f"[{s}]")
            doi = "https://doi.org/" + a.doi
            linha(_p(f"{_link(a.link, 'PubMed ' + a.pmid)} · {_link(doi, 'DOI ' + a.doi)}"),
                  f"PubMed {a.pmid}: {a.link}\nDOI: {doi}")
            if e.get("resumo"):
                for campo, nome in NOMES.items():
                    v = e["resumo"][campo]
                    linha(_p(f"<b>{nome}:</b> {escape(v)}"), f"{nome}: {v}")
                trecho = e["resumo"]["trecho_original"]
                if trecho:
                    linha(_p(f"<b>Trecho original:</b> <i>“{escape(trecho)}”</i>"),
                          f"Trecho original: “{trecho}”")
            elif e.get("extrato"):
                for nome, v, literal in e["extrato"]:
                    corpo = f"<i>“{escape(v)}”</i>" if literal else escape(v)
                    linha(_p(f"<b>{escape(nome)}:</b> {corpo}"),
                          f"{nome}: " + (f"“{v}”" if literal else v))
                ingles = "\n\n".join(v for _, v, literal in e["extrato"] if literal)
                url = "https://translate.google.com/?sl=en&tl=pt&text=" + quote(ingles[:1800])
                linha(_p(_link(url, "Traduzir os trechos no Google Tradutor")), "")
                if a.pmcid:
                    url = f"https://pmc.ncbi.nlm.nih.gov/articles/{a.pmcid}/"
                    linha(_p(_link(url, "Ler o texto completo grátis")), "Texto completo: " + url)
            else:
                aviso = "Resumo da IA indisponível nesta edição. Os dados acima vêm do PubMed."
                linha(_p(aviso), aviso)
        else:
            linha(_p("Nenhum artigo aprovado nas checagens hoje."), "Nenhum artigo aprovado hoje.")
        secao("Notícias oficiais")
        for n in e["noticias"]:
            linha(_p(f"{_link(n.link, n.titulo)} <span style='color:#555'>({escape(n.fonte)}, "
                     f"{n.data:%d/%m})</span>"), f"- {n.titulo} ({n.fonte}, {n.data:%d/%m})\n  {n.link}")
        if not e["noticias"]:
            linha(_p("Nenhuma notícia nova sobre os temas."), "Nenhuma notícia nova.")
        c = e["conceito"]
        secao("Conceito: " + c["titulo"])
        linha(_p(escape(c["texto"])), c["texto"])
        secao("Pergunta de revisão")
        linha(_p(escape(c["pergunta"])), c["pergunta"])
        linha(_p(f"<b>Resposta:</b> {escape(c['resposta'])}", "margin-top:28px;color:#555"),
              f"\n\nResposta: {c['resposta']}")
    if e["avisos"]:
        secao("Avisos das checagens")
        for v in e["avisos"]:
            linha(_p(escape(v), "color:#8a4b00"), "- " + v)
    rodape = "Leia o artigo original antes de decidir. Só dados públicos."
    if e.get("resumo"):
        rodape = ("Resumo feito por IA, com números conferidos contra o texto lido. A checagem "
                  "não garante a interpretação. " + rodape)
    elif e.get("extrato"):
        rodape = "Trechos entre aspas copiados do resumo no PubMed, sem IA. " + rodape
    linha(_p(rodape, "color:#777;font-size:12px;margin-top:30px"), "\n" + rodape)
    pagina = ('<!doctype html><html lang="pt-BR"><meta charset="utf-8">'
              '<body style="font:16px/1.5 Arial,sans-serif;color:#222;max-width:640px;'
              f'margin:auto;padding:16px">{"".join(h)}</body></html>')
    return assunto, pagina, "\n".join(t).strip()


def testar_acesso():
    """Entra no Gmail e sai, sem enviar nada."""
    _com_gmail(lambda servidor: servidor.noop())


def enviar(assunto, html, texto, tentativas=3, espera=10):
    m = EmailMessage()
    m["Subject"] = assunto
    m.set_content(texto)
    m.add_alternative(html, subtype="html")

    def mandar(servidor):
        if "To" not in m:
            m["From"], m["To"] = os.environ["GMAIL_USUARIO"], os.environ["EMAIL_DESTINO"]
        servidor.send_message(m)
    _com_gmail(mandar, tentativas, espera)


def _com_gmail(acao, tentativas=3, espera=10):
    faltam = [v for v in ("GMAIL_USUARIO", "GMAIL_SENHA_APP", "EMAIL_DESTINO")
              if not os.environ.get(v)]
    if faltam:
        raise ErroEnvio("variáveis de ambiente faltando: " + ", ".join(faltam))
    usuario = os.environ["GMAIL_USUARIO"]
    for n in range(1, tentativas + 1):
        try:
            with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30,
                                  context=ssl.create_default_context()) as servidor:
                # O Google mostra a senha com espaços, às vezes especiais; split() tira todos.
                servidor.login(usuario, "".join(os.environ["GMAIL_SENHA_APP"].split()))
                acao(servidor)
            return
        except smtplib.SMTPAuthenticationError as erro:
            # Insistir com senha errada pode bloquear a conta.
            raise ErroEnvio("o Gmail recusou o usuário ou a senha de app") from erro
        except (smtplib.SMTPException, OSError) as erro:
            falha = erro
        if n < tentativas:
            time.sleep(espera * n)
    raise ErroEnvio(f"falhou após {tentativas} tentativas ({type(falha).__name__})") from falha
