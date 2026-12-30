"""Leitura guiada gratuita, sem IA: copia frases literais do resumo do PubMed."""
import re

IC = re.compile(r"\bCIs?\b|\bCrI\b|confidence interval|credible interval", re.I)
OBJETIVO = re.compile(r"\b(aim(s|ed)?|objectives?|sought|purpose|we (evaluated|assessed|estimated|"
                      r"investigated|examined|compared)|this study (evaluated|assessed|estimated|"
                      r"investigated|examined|compared))\b", re.I)
POPULACAO = re.compile(r"\b(participants|adults|children|infants|adolescents|patients|individuals|"
                       r"persons|people|women|recipients|residents|cases|aged|cohort)\b", re.I)
INCLUSAO = re.compile(r"\b(aged|years|enrolled|included|eligible|recruited|randomly assigned)\b", re.I)
MEDIDA = re.compile(r"effectiveness|efficacy|\bVE\b|ratio|\b[aA]?(OR|HR|RR|IRR)\b|risk|incidence")
CONCLUSAO = re.compile(r"\b(conclu|in summary|these (findings|results|data)|our (findings|results|data)|"
                       r"findings (suggest|support|indicate))", re.I)

# A ordem importa: do desenho mais específico para o mais geral.
# (padrão, nome, viés típico)
DESENHOS = [
    (r"meta-analy|systematic review", "Revisão sistemática ou metanálise",
     "viés de publicação e mistura de estudos muito diferentes entre si."),
    (r"test[- ]negative", "Caso-controle teste-negativo",
     "viés de seleção, se a vacinação e a gravidade influenciam quem é testado, e confundimento."),
    (r"self[- ]controlled", "Autocontrolado (cada pessoa é seu próprio controle)",
     "distorção quando o evento muda a chance de se vacinar depois, e efeitos do calendário."),
    (r"target trial", "Emulação de ensaio-alvo",
     "confundimento residual, porque a vacina não foi sorteada, e erro na definição do tempo zero."),
    (r"case[- ]control", "Caso-controle",
     "escolha de controles que não representam a população de onde vieram os casos."),
    (r"randomi[sz]ed|randomly assigned|placebo-controlled|double-blind", "Ensaio clínico randomizado",
     "perdas de seguimento e população diferente da do uso real."),
    (r"\bcohort\b", "Coorte",
     "confundimento, como o do vacinado saudável, e tempo imortal."),
    (r"spontaneous report|\bVAERS\b|vigibase|eudravigilance|disproportionality|passive surveillance",
     "Notificação espontânea (vigilância passiva)",
     "subnotificação e falta de denominador. Gera sinais, não mede risco."),
    (r"vaccine safety datalink|sequential analys|active (safety )?surveillance",
     "Vigilância ativa de segurança",
     "confundimento e alarmes falsos, porque muitos desfechos são testados repetidas vezes."),
    (r"cross-sectional", "Transversal",
     "exposição e desfecho são medidos juntos; não dá para saber o que veio antes."),
]


def frases(texto):
    # Marca o ponto de abreviações para não cortar a frase ali.
    texto = re.sub(r"\b(vs|e\.g|i\.e|approx|No|Dr|al)\.(?=\s)", "\\1\0", texto)
    return [f.replace("\0", ".").strip() for f in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", texto) if f.strip()]


def _secoes(resumo):
    # Alguns resumos trazem "Methods: ..." no meio do parágrafo, sem marcação.
    resumo = re.sub(r"(?:^|(?<=[.!?])\s+|(?<=\n))(Background|Objectives?|Aims?|Purpose|Methods?|"
                    r"Results|Findings|Conclusions?|Interpretation): ",
                    lambda m: "\n" + m.group(1).upper() + ": ", resumo).strip()
    saida = []
    for linha in resumo.split("\n"):
        m = re.match(r"([A-Z][A-Z &/,\-]{2,60}): (.*)", linha, re.S)
        saida.append((m.group(1), m.group(2)) if m else ("", linha))
    return saida


def _da_secao(secoes, padrao):
    return [f for rotulo, texto in secoes if rotulo and re.search(padrao, rotulo) for f in frases(texto)]


def desenho(artigo):
    for texto in (artigo.titulo, artigo.resumo):
        for padrao, nome, vies in DESENHOS:
            if re.search(padrao, texto, re.I):
                return nome, vies
    return None


def extrair(artigo):
    """Lista de (nome, texto, é_literal). O que não foi achado é dito com clareza."""
    secoes = _secoes(artigo.resumo)
    todas = [f for _, texto in secoes for f in frases(texto)]
    resultados = _da_secao(secoes, "RESULT|FINDING")
    metodos = _da_secao(secoes, "METHOD|DESIGN|PARTICIPANT|SETTING|POPULATION")
    fim = _da_secao(secoes, "CONCLUSION|INTERPRETATION|DISCUSSION")

    secao = _da_secao(secoes, "OBJECTIVE|AIM|PURPOSE")
    objetivo = ([f for f in secao if OBJETIVO.search(f)] or secao
                or [f for f in todas if OBJETIVO.search(f)])[:1]
    # Prefere frase com números: costuma trazer tamanho e idade da população.
    pessoas = [f for f in (metodos + resultados or todas) if POPULACAO.search(f) and not IC.search(f)]
    pessoas = sorted(pessoas, key=lambda f: -bool(re.search(r"\d", f))
                     - 2 * bool(INCLUSAO.search(f)))[:1]
    com_ic = [f for f in (resultados or todas) if IC.search(f)]
    com_ic = sorted(com_ic, key=lambda f: not MEDIDA.search(f))[:2]
    conclusao = fim[:2] or [f for f in todas if CONCLUSAO.search(f)][-1:]

    nao = "Não identificado automaticamente no resumo; veja o original."
    achado = desenho(artigo)
    if artigo.classico and not com_ic and not resultados:
        # Artigo de método: não há população nem resultado para procurar.
        return [("Tipo", "Artigo de método, sem resultado numérico no resumo.", False),
                ("Do que trata", " ".join(todas[:3]), True),
                ("Fecho do resumo", " ".join(todas[3:][-1:]) or nao, len(todas) > 3)]
    saida = [
        ("Pergunta", " ".join(objetivo), True) if objetivo
        else ("Pergunta (pelo título)", artigo.titulo, True),
        ("Desenho (identificado por palavras-chave)", achado[0] if achado else nao, False),
        ("População", " ".join(pessoas) or nao, bool(pessoas)),
    ]
    if com_ic:
        saida.append(("Resultado com IC 95%", " ".join(com_ic), True))
    else:
        saida.append(("Resultado", " ".join(resultados[:2]) or nao, bool(resultados)))
        saida.append(("IC 95%", "Não encontrado no resumo.", False))
    saida.append(("Viés para procurar", f"Típico deste desenho, não é avaliação deste estudo: {achado[1]}"
                  if achado else nao, False))
    saida.append(("Conclusão dos autores", " ".join(conclusao) or nao, bool(conclusao)))
    saida.append(("Na prática", "Pense: a população e o desfecho são parecidos com os seus? "
                  "Um estudo isolado raramente muda a conduta.", False))
    return saida
