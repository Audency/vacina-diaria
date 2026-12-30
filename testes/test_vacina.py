"""Testes sem internet: as respostas dos sites e do Gmail são simuladas."""
import os
import smtplib
import tempfile
import unittest
from datetime import date
from unittest import mock

from vacina import checagem, correio, crossref, extrato, ia, noticias, principal, publicacao, pubmed
from vacina.historico import Historico
from vacina.noticias import Noticia
from vacina.rede import ErroRede, NaoEncontrado

QUARTA, DOMINGO = date(2026, 12, 30), date(2027, 1, 3)


def artigo(**k):
    base = dict(pmid="1", doi="10.1234/abc", titulo="Vaccine effectiveness against dengue in adults",
                autores=["Silva A"], revista="Revista", ano="2026", resumo="VE was 80% (95% CI 70-88).")
    base.update(k)
    return pubmed.Artigo(**base)


def obra(**k):
    base = {"title": ["Vaccine effectiveness against dengue in adults"], "type": "journal-article"}
    base.update(k)
    return {"message": base}


class Base(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.caminho = os.path.join(pasta.name, "historico.json")
        self.historico = Historico(self.caminho)

    def trocar(self, alvo, nome, **k):
        p = mock.patch.object(alvo, nome, **k)
        self.addCleanup(p.stop)
        return p.start()


class DoiFalso(Base):
    def test_doi_inexistente(self):
        self.trocar(crossref, "baixar_json", side_effect=NaoEncontrado("x"))
        avisos = []
        self.assertFalse(principal.aprovar(artigo(), self.historico, avisos))
        self.assertIn("não existe", avisos[0])

    def test_formato_invalido_nem_consulta(self):
        rede = self.trocar(crossref, "baixar_json")
        self.assertFalse(crossref.conferir("doi-inventado", "x").valido)
        rede.assert_not_called()

    def test_doi_de_outro_artigo(self):
        self.trocar(crossref, "baixar_json", return_value=obra(title=["Obesity and mortality risk"]))
        self.assertFalse(crossref.conferir("10.1234/abc", artigo().titulo).valido)

    def test_crossref_fora_do_ar_nao_aprova(self):
        self.trocar(crossref, "baixar_json", side_effect=ErroRede("x"))
        self.assertFalse(principal.aprovar(artigo(), self.historico, []))

    def test_retratado_e_descartado_com_aviso(self):
        self.trocar(crossref, "baixar_json", return_value=obra(**{"updated-by": [{"type": "retraction"}]}))
        avisos = []
        self.assertFalse(principal.aprovar(artigo(), self.historico, avisos))
        self.assertIn("retratação", avisos[0])

    def test_preprint_e_marcado(self):
        self.trocar(crossref, "baixar_json", return_value=obra(type="posted-content"))
        a = artigo()
        self.assertTrue(principal.aprovar(a, self.historico, []))
        self.assertTrue(a.preprint)


class ArtigoRepetido(Base):
    def test_repetido_por_pmid_doi_ou_titulo(self):
        self.historico.registrar("2026-12-29", artigo())
        lido = Historico(self.caminho)
        self.assertTrue(lido.repetido(artigo(doi="10.9/x", titulo="Outro")))
        self.assertTrue(lido.repetido(artigo(pmid="2", doi="10.1234/ABC", titulo="Outro")))
        self.assertTrue(lido.repetido(artigo(pmid="2", doi="10.9/x")))
        self.assertFalse(lido.repetido(artigo(pmid="2", doi="10.9/x", titulo="Outro")))

    def test_sem_artigo_novo_usa_classico_nao_enviado(self):
        self.historico.registrar("2026-12-29", artigo(pmid="23499601", doi="10.1/z", titulo="Z"))
        self.trocar(pubmed, "buscar_ids", return_value=[])
        pedidos = []

        def obter(ids):
            pedidos.append(ids)
            return [artigo(pmid=i) for i in ids]
        self.trocar(pubmed, "obter", side_effect=obter)
        self.trocar(crossref, "baixar_json", return_value=obra())
        escolhido = principal.escolher_artigo(self.historico, [])
        self.assertTrue(escolhido.classico)
        self.assertNotIn("23499601", pedidos[-1])


class Envio(Base):
    def setUp(self):
        super().setUp()
        self.edicao = {"data": QUARTA, "artigo": artigo(), "resumo": None, "leitura": "Lido: só o resumo",
                       "noticias": [], "avisos": [], "conceito": principal._json("conceitos.json")[0]}
        self.trocar(principal, "preparar", return_value=self.edicao)
        self.trocar(correio.time, "sleep")
        p = mock.patch.dict(os.environ, {"GMAIL_USUARIO": "a@example.com", "GMAIL_SENHA_APP": "x",
                                         "EMAIL_DESTINO": "b@example.com"})
        p.start()
        self.addCleanup(p.stop)
        self.smtp = self.trocar(correio.smtplib, "SMTP_SSL")
        self.servidor = self.smtp.return_value.__enter__.return_value

    def test_falha_nao_registra_e_devolve_erro(self):
        self.smtp.side_effect = OSError("sem rede")
        self.assertEqual(principal.executar(QUARTA, self.historico), 1)
        self.assertEqual(self.smtp.call_count, 3)
        self.assertFalse(os.path.exists(self.caminho))

    def test_falha_passageira_tenta_de_novo(self):
        self.servidor.send_message.side_effect = [smtplib.SMTPServerDisconnected(), None]
        self.assertEqual(principal.executar(QUARTA, self.historico), 0)
        self.assertEqual(len(Historico(self.caminho).envios), 1)

    def test_senha_errada_nao_insiste(self):
        self.servidor.login.side_effect = smtplib.SMTPAuthenticationError(535, b"")
        self.assertEqual(principal.executar(QUARTA, self.historico), 1)
        self.assertEqual(self.smtp.call_count, 1)

    def test_nao_envia_duas_vezes_no_mesmo_dia(self):
        principal.executar(QUARTA, self.historico)
        principal.executar(QUARTA, self.historico)
        self.assertEqual(self.servidor.send_message.call_count, 1)

    def test_testar_acesso_entra_mas_nao_envia(self):
        os.environ["GMAIL_SENHA_APP"] = "ab\u00a0cd ef\n"
        correio.testar_acesso()
        self.servidor.login.assert_called_once_with("a@example.com", "abcdef")
        self.servidor.send_message.assert_not_called()

    def test_variavel_faltando(self):
        del os.environ["GMAIL_SENHA_APP"]
        with self.assertRaises(correio.ErroEnvio):
            correio.enviar("a", "b", "c")


class NumerosDaIA(unittest.TestCase):
    FONTE = "Among 43,548 people, VE was 95.0% (95% CI, 90.3 to 97.6) after two doses."

    def resumo(self, **k):
        r = {c: "Texto." for c in checagem.CAMPOS}
        r["trecho_original"] = "VE was 95.0% (95% CI, 90.3 to 97.6)"
        r.update(k)
        return checagem.conferir_resumo(r, self.FONTE)

    def test_numeros_corretos_em_portugues(self):
        texto = "Em 43.548 pessoas, EV de 95% (IC 95% 90,3 a 97,6) após 2 doses."
        seguro, avisos = self.resumo(resultado=texto)
        self.assertEqual((seguro["resultado"], avisos), (texto, []))

    def test_numero_inventado_e_retirado(self):
        seguro, avisos = self.resumo(resultado="EV de 87,2% (IC 95% 90,3 a 97,6).")
        self.assertNotIn("87,2", seguro["resultado"])
        self.assertIn("87,2", avisos[0])

    def test_trecho_inventado_e_retirado(self):
        self.assertEqual(self.resumo(trecho_original="The vaccine was perfect for all.")[0]["trecho_original"], "")

    def test_ic_inexistente_na_fonte(self):
        r = {c: "Texto." for c in checagem.CAMPOS}
        r.update(resultado="EV de 80% (IC 95% 80 a 80)", trecho_original="")
        self.assertNotIn("80", checagem.conferir_resumo(r, "VE was 80%.")[0]["resultado"])


class Edicao(Base):
    def test_ia_falhou_mas_edicao_sai(self):
        self.trocar(pubmed, "texto_completo", return_value="")
        self.trocar(ia, "resumir", side_effect=ia.ErroIA("x"))
        avisos = []
        resumo, leitura = principal.ler_e_resumir(artigo(), avisos)
        self.assertIsNone(resumo)
        self.assertNotIn("Lido", leitura)
        self.assertTrue(avisos)

    def test_html_escapado_e_preprint_visivel(self):
        e = {"data": QUARTA, "artigo": artigo(titulo="<script>x</script>", preprint=True), "resumo": None,
             "leitura": "Lido: só o resumo", "noticias": [], "avisos": [],
             "conceito": principal._json("conceitos.json")[0]}
        _, html, texto = correio.montar(e)
        self.assertNotIn("<script>", html)
        self.assertIn("PREPRINT", html)
        self.assertIn("só o resumo", texto)

    def test_domingo_tem_cinco_perguntas_e_avisa_retratacao(self):
        self.historico.registrar("2026-12-30", artigo(), conceito="sccs")
        self.trocar(crossref, "baixar_json", return_value=obra(**{"updated-by": [{"type": "retraction"}]}))
        e = principal.preparar(DOMINGO, self.historico)
        self.assertEqual(len(e["perguntas"]), 5)
        self.assertEqual(e["perguntas"][0]["id"], "sccs")
        self.assertIn("RETRATADO", e["avisos"][0])
        self.assertIn("revisão da semana", correio.montar(e)[0])

    def test_noticias_filtra_antiga_repetida_e_fora_do_tema(self):
        def n(titulo, link, dia=QUARTA, fonte="OMS"):
            return Noticia(fonte, titulo, "https://" + link, dia)
        itens = [n("Vacina A", "a"), n("Vacina velha", "b", date(2020, 1, 1)), n("Futebol", "c"),
                 n("Vacina repetida", "d"), n("Vacina B", "e"), n("Dengue", "f", fonte="OPAS")]
        avisos = []

        def quebrada(hoje):
            raise ErroRede("x")
        saida = noticias.escolher(QUARTA, {"https://d"}, avisos, {"X": lambda h: itens, "Y": quebrada})
        self.assertEqual({x.fonte for x in saida}, {"OMS", "OPAS"})
        self.assertLessEqual({x.link for x in saida}, {"https://a", "https://e", "https://f"})
        self.assertEqual(len(avisos), 1)


class SemIA(Base):
    def test_trechos_sao_literais_e_ic_ausente_e_dito(self):
        a = artigo(resumo="OBJECTIVE: To estimate VE.\nMETHODS: A cohort of 500 adults.\n"
                   "RESULTS: VE was 80% (95% CI 70-88). Fever was rare.\nCONCLUSIONS: It worked.")
        campos = extrato.extrair(a)
        for _, texto, literal in campos:
            if literal:
                self.assertIn(texto, a.resumo)
        d = {n: t for n, t, _ in campos}
        self.assertEqual(d["Resultado com IC 95%"], "VE was 80% (95% CI 70-88).")
        sem = {n: t for n, t, _ in extrato.extrair(artigo(resumo="RESULTS: VE was 80%."))}
        self.assertEqual(sem["IC 95%"], "Não encontrado no resumo.")

    def test_frase_nao_e_cortada_em_abreviacao(self):
        self.assertEqual(extrato.frases("Risk was 1 of 9 vs. 4 of 9. Next one."),
                         ["Risk was 1 of 9 vs. 4 of 9.", "Next one."])

    def test_secoes_no_meio_do_paragrafo(self):
        a = artigo(resumo="Objectives: Flu is bad. We estimated VE. Methods: We enrolled 90 adults. "
                          "Results: VE was 40% (95% CI: 17-58%). Conclusions: Vaccinate.")
        d = {n: t for n, t, _ in extrato.extrair(a)}
        self.assertEqual(d["Pergunta"], "We estimated VE.")
        self.assertEqual(d["População"], "We enrolled 90 adults.")
        self.assertEqual(d["Conclusão dos autores"], "Vaccinate.")

    def test_chave_sozinha_nao_liga_a_ia_paga(self):
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "x", "USAR_IA": ""}):
            self.assertFalse(principal.ia_ligada())
        self.trocar(principal, "escolher_artigo", return_value=artigo())
        self.trocar(noticias, "escolher", return_value=[])
        chamada = self.trocar(ia, "resumir")
        self.assertTrue(principal.preparar(QUARTA, self.historico)["extrato"])
        chamada.assert_not_called()


class ArquivoDoApp(Base):
    def edicao(self, **k):
        return {"data": QUARTA, "artigo": artigo(), "leitura": "Lido", "noticias": [], "avisos": [],
                "extrato": extrato.extrair(artigo()), "conceito": {"id": "x"}, **k}

    def test_nao_duplica_o_dia_e_nao_publica_o_resumo_inteiro(self):
        a = artigo(resumo="VE was 80% (95% CI 70-88). SEGREDO do resumo.")
        for _ in range(2):
            publicacao.publicar(self.edicao(artigo=a, extrato=extrato.extrair(a)), self.caminho)
        texto = open(self.caminho, encoding="utf-8").read()
        self.assertEqual(texto.count('"tipo": "dia"'), 1)
        self.assertIn("80%", texto)
        self.assertNotIn("SEGREDO", texto)

    def test_retratacao_posterior_marca_o_artigo_antigo(self):
        publicacao.publicar(self.edicao(), self.caminho)
        publicacao.publicar({"data": DOMINGO, "avisos": [], "semana": [], "perguntas": [],
                             "retratados": ["1"]}, self.caminho)
        self.assertIn('"retratado": true', open(self.caminho, encoding="utf-8").read())


class PaginasOficiais(unittest.TestCase):
    def test_ministerio_da_saude(self):
        pagina = ('<h2 class="titulo"><a href="https://g/1">Vacina &amp; saúde</a></h2><p></p>'
                  '<span class="data">\n 30/12/2026 </span>') * 2
        itens = noticias._saude_itens(pagina)
        self.assertEqual(len(itens), 2)
        self.assertEqual((itens[0].titulo, itens[0].data), ("Vacina & saúde", QUARTA))

    def test_anvisa(self):
        pagina = (r'{"@id":"https:\u002F\u002Fg\u002F1","@type":"News Item","Title":"x",'
                  r'"effective":"2026-12-30T10:00:00+00:00","head_title":null,"title":"Vacina \"nova\""}')
        n = noticias._anvisa_itens(pagina)[0]
        self.assertEqual((n.link, n.titulo, n.data), ("https://g/1", 'Vacina "nova"', QUARTA))


class LeituraDoPubMed(unittest.TestCase):
    def test_usa_o_doi_do_artigo_e_nao_o_da_referencia(self):
        xml = """<S><PubmedArticle><MedlineCitation><PMID>7</PMID><Article><Journal><Title>R</Title>
        <JournalIssue><PubDate><Year>2026</Year></PubDate></JournalIssue></Journal>
        <ArticleTitle>Um <i>titulo</i></ArticleTitle></Article><CommentsCorrectionsList>
        <CommentsCorrections RefType="RetractionIn"/></CommentsCorrectionsList></MedlineCitation>
        <PubmedData><ArticleIdList><ArticleId IdType="doi">10.1/certo</ArticleId></ArticleIdList>
        <ReferenceList><Reference><ArticleIdList><ArticleId IdType="doi">10.1/errado</ArticleId>
        </ArticleIdList></Reference></ReferenceList></PubmedData></PubmedArticle></S>"""
        a = pubmed.ler_artigos(xml)[0]
        self.assertEqual((a.doi, a.titulo, a.retratado), ("10.1/certo", "Um titulo", True))


if __name__ == "__main__":
    unittest.main()
