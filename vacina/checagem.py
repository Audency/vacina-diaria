"""Confere o texto da IA contra o texto original: números e trecho citado."""
import re
from decimal import Decimal

PALAVRAS = {w: Decimal(i) for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve".split())}
NUMERO = re.compile(r"\d+(?:[.,]\d+)*")
IC = re.compile(r"\b(?:IC|intervalos? de (?:confiança|credibilidade))\s*(?:de\s*)?\(?95\s?%\)?", re.I)
IC_FONTE = re.compile(r"\bCIs?\b|\bCrI\b|confidence interval|credible interval|"
                      r"uncertainty interval", re.I)
CAMPOS = ("pergunta", "desenho", "populacao", "resultado", "principal_vies", "muda_na_pratica")


def _preparar(texto):
    texto = texto.replace("·", ".").replace("\u2219", ".")
    # "43 548" com espaço fino vira "43548"
    return re.sub(r"(?<=\d)[\u2009\u202f\u00a0](?=\d{3}(?!\d))", "", texto)


def numeros_da_fonte(texto):
    """Números no padrão inglês: vírgula separa milhar, ponto separa decimal."""
    texto = _preparar(texto)
    achados = set()
    for n in NUMERO.findall(texto):
        if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", n):
            achados.add(Decimal(n.replace(",", "")))
        else:
            for parte in n.split(","):
                if parte.count(".") <= 1:
                    achados.add(Decimal(parte))
    achados |= {v for p, v in PALAVRAS.items() if re.search(rf"\b{p}\b", texto, re.I)}
    return achados


def numeros_estranhos(texto, permitidos):
    """Números do texto em português que não existem na fonte."""
    estranhos = []
    for n in NUMERO.findall(_preparar(IC.sub("IC", texto))):
        if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?|\d+(,\d+)?", n):
            leituras = [n.replace(".", "").replace(",", ".")]
        elif re.fullmatch(r"\d+\.\d+", n):
            leituras = [n]  # a IA escreveu o decimal com ponto
        else:
            leituras = [p for p in re.split(r"[.,]", n) if p]
        if not all(Decimal(l) in permitidos for l in leituras):
            estranhos.append(n)
    return estranhos


def _plano(texto):
    return re.sub(r"\s+", " ", texto).strip().lower()


def conferir_resumo(resumo, fonte):
    """Devolve (resumo seguro, avisos). Campo reprovado não é mostrado."""
    permitidos = numeros_da_fonte(fonte)
    seguro, avisos = {}, []
    for campo in CAMPOS:
        texto = resumo[campo].strip()
        estranhos = numeros_estranhos(texto, permitidos)
        if IC.search(texto) and not IC_FONTE.search(fonte):
            if not re.search(r"não (?:foi |é )?(?:informad|relatad|apresentad)", texto, re.I):
                estranhos.append("IC 95%")
        if estranhos:
            avisos.append(f"Campo “{campo}” retirado: {', '.join(estranhos)} "
                          "não aparece no texto lido.")
            texto = "Não informado: a checagem automática reprovou este trecho. Veja o original."
        seguro[campo] = texto
    trecho = resumo.get("trecho_original", "").strip()
    if len(trecho) >= 20 and _plano(trecho) in _plano(fonte):
        seguro["trecho_original"] = trecho
    else:
        seguro["trecho_original"] = ""
        avisos.append("A IA não citou um trecho literal válido; confira o resultado no original.")
    return seguro, avisos
