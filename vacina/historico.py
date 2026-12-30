"""Memória do que já foi enviado, para não repetir."""
import json
import os
import re


def _titulo(texto):
    return re.sub(r"\W+", " ", texto.lower()).strip()


class Historico:
    def __init__(self, caminho):
        self.caminho = caminho
        self.envios = []
        if os.path.exists(caminho):
            with open(caminho, encoding="utf-8") as arquivo:
                self.envios = json.load(arquivo)

    def enviado_em(self, dia):
        return any(e["data"] == dia for e in self.envios)

    def artigos(self):
        return [e["artigo"] for e in self.envios if e.get("artigo")]

    def repetido(self, artigo):
        """Compara PMID, DOI e título (o título pega o preprint que virou artigo)."""
        for antigo in self.artigos():
            if (antigo["pmid"] == artigo.pmid
                    or (artigo.doi and antigo["doi"].lower() == artigo.doi.lower())
                    or _titulo(antigo["titulo"]) == _titulo(artigo.titulo)):
                return True
        return False

    def noticias(self):
        return {n for e in self.envios for n in e.get("noticias", [])}

    def registrar(self, dia, artigo=None, noticias=(), conceito=None):
        envio = {"data": dia, "noticias": [n.link for n in noticias], "conceito": conceito}
        if artigo:
            envio["artigo"] = {"pmid": artigo.pmid, "doi": artigo.doi, "titulo": artigo.titulo}
        self.envios.append(envio)
        # Grava em arquivo temporário e troca: uma queda no meio não corrompe o histórico.
        temporario = self.caminho + ".tmp"
        with open(temporario, "w", encoding="utf-8") as arquivo:
            json.dump(self.envios, arquivo, ensure_ascii=False, indent=2)
        os.replace(temporario, self.caminho)
