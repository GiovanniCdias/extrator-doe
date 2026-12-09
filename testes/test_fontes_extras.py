"""
Testes das fontes CFF/OpenType e dos codigos "(cid:N)".

Usam PDFs sinteticos montados em tempo de teste (testes/pdf_sintetico.py),
sem depender de arquivos em entrada/.

Executar a partir da pasta do projeto:
    python -m unittest discover -s testes -v
"""

import os
import sys
import tempfile
import types
import unittest

import pdfplumber
from openpyxl import load_workbook

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import confirmar
import extrair
import glifos
import identificar
import pdf_sintetico
import revisao
from biblioteca import Biblioteca, referencia_de_desenho
from identificar import CONFIAVEL, NAO_IDENTIFICADO, ResultadoGlifo

FORMATOS = ("truetype", "opentype", "cff")
TEXTO_DO_CID = {1: "A", 2: "B", 3: "E"}


def _biblioteca_confirmada():
    """Biblioteca com os 3 glifos de teste (desenhados na fonte TrueType)."""

    biblioteca = Biblioteca()
    ttf = pdf_sintetico.fonte_truetype()

    for cid, texto in TEXTO_DO_CID.items():
        desenho = glifos.desenhar_glifo(ttf, pdf_sintetico.ORDEM[cid])
        biblioteca.adicionar(
            referencia_de_desenho(texto, "X+Teste", desenho, "mapa_inicial")
        )

    return biblioteca


def _analisar(caminho, biblioteca):
    return identificar.analisar_pdf(
        caminho,
        extrair.MAPAS_POR_FONTE,
        biblioteca=biblioteca,
        fontes_ignoradas=extrair.FONTES_DE_SIMBOLOS,
    )


class _Base(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._pasta = tempfile.TemporaryDirectory()
        cls.pdfs = {}
        for formato in FORMATOS:
            for com_tounicode in (False, True):
                caminho = os.path.join(
                    cls._pasta.name,
                    f"{formato}_{'pua' if com_tounicode else 'cid'}.pdf",
                )
                pdf_sintetico.montar_pdf(caminho, formato, com_tounicode)
                cls.pdfs[(formato, com_tounicode)] = caminho

    @classmethod
    def tearDownClass(cls):
        cls._pasta.cleanup()


# --------------------------------------------------------------------------
# Codigos (cid:N)
# --------------------------------------------------------------------------

class TesteCodigoCid(unittest.TestCase):

    def test_reconhece_somente_o_formato_cid(self):
        self.assertEqual(glifos.cid_do_codigo("(cid:57)"), 57)
        self.assertEqual(glifos.cid_do_codigo("(cid:0)"), 0)
        for nao_cid in ("A", "\ue01b", "(cid:)", "(cid:x)", "(cid:1)(cid:2)", "", None):
            self.assertIsNone(glifos.cid_do_codigo(nao_cid), nao_cid)
            self.assertFalse(glifos.eh_codigo_cid(nao_cid))

    def test_id_do_resultado_para_cid_e_para_pua(self):
        cid = ResultadoGlifo(
            fonte="X+F", codigo="(cid:57)", ocorrencias=1, paginas=[1],
            status=NAO_IDENTIFICADO,
        )
        pua = ResultadoGlifo(
            fonte="X+F", codigo="\ue01b", ocorrencias=1, paginas=[1],
            status=NAO_IDENTIFICADO,
        )
        self.assertEqual(cid.codigo_unicode, "CID:57")
        self.assertEqual(cid.id, "X+F|CID:57")
        # O formato antigo (planilhas de revisao ja geradas) nao muda.
        self.assertEqual(pua.codigo_unicode, "U+E01B")
        self.assertEqual(pua.id, "X+F|U+E01B")


# --------------------------------------------------------------------------
# Leitura das fontes
# --------------------------------------------------------------------------

class TesteLeituraDeFontes(_Base):

    def test_cada_formato_e_lido_e_o_glifo_localizado(self):
        for formato in FORMATOS:
            with self.subTest(formato=formato):
                with pdfplumber.open(self.pdfs[(formato, False)]) as pdf:
                    fontes, conflitos = glifos.carregar_fontes_embutidas(pdf)

                self.assertEqual(conflitos, set())
                self.assertEqual(list(fontes), ["AAAAAA+Teste"])
                fonte = fontes["AAAAAA+Teste"]
                self.assertEqual(fonte.formato, formato)

                nome, falha = glifos.localizar_glifo(fonte, "(cid:1)")
                self.assertIsNone(falha)
                self.assertEqual(nome, "A")

                desenho = glifos.desenhar_glifo(fonte.ttf, nome)
                self.assertFalse(desenho.vazio)

    def test_codigo_pua_continua_funcionando_com_tounicode(self):
        for formato in FORMATOS:
            with self.subTest(formato=formato):
                with pdfplumber.open(self.pdfs[(formato, True)]) as pdf:
                    fontes, _ = glifos.carregar_fontes_embutidas(pdf)

                nome, falha = glifos.localizar_glifo(
                    fontes["AAAAAA+Teste"], "\ue0a2"
                )
                self.assertIsNone(falha)
                self.assertEqual(nome, "B")

    def test_cid_fora_da_fonte_e_falha_controlada(self):
        with pdfplumber.open(self.pdfs[("cff", False)]) as pdf:
            fontes, _ = glifos.carregar_fontes_embutidas(pdf)

        nome, falha = glifos.localizar_glifo(
            fontes["AAAAAA+Teste"], "(cid:999)"
        )
        self.assertIsNone(nome)
        self.assertIn("fora do intervalo", falha)

    def test_cff_com_charset_cid_converte_cid_em_glifo(self):
        # CFF "CID-keyed": o charset diz qual CID cada glifo representa.
        topo = types.SimpleNamespace(
            ROS=("Adobe", "Identity", 0),
            charset=[".notdef", "cid00005", "cid00009"],
        )
        self.assertEqual(
            glifos._mapa_cid_gid_cff(topo), {0: 0, 5: 1, 9: 2}
        )

        fonte = glifos.FonteEmbutida(
            nome="X+F", ttf=None, sha1="", cid_para_gid_cff={0: 0, 5: 1, 9: 2},
        )
        self.assertEqual(fonte.gid_do_cid(9), 2)
        self.assertIsNone(fonte.gid_do_cid(7))  # CID inexistente

    def test_cff_sem_charset_cid_usa_o_cid_como_indice(self):
        topo = types.SimpleNamespace(charset=[".notdef", "A", "B"])
        self.assertIsNone(glifos._mapa_cid_gid_cff(topo))


# --------------------------------------------------------------------------
# Analise e extracao
# --------------------------------------------------------------------------

class TesteAnaliseDosPdfsSinteticos(_Base):

    def test_premissa_pdfminer_devolve_cid_sem_tounicode(self):
        for formato in FORMATOS:
            with self.subTest(formato=formato):
                with pdfplumber.open(self.pdfs[(formato, False)]) as pdf:
                    textos = {c["text"] for c in pdf.pages[0].chars}
                self.assertEqual(textos, {"(cid:1)", "(cid:2)", "(cid:3)"})

    def test_sem_biblioteca_nada_e_aplicado_e_o_texto_original_fica(self):
        for formato in FORMATOS:
            for com_tounicode in (False, True):
                with self.subTest(formato=formato, pua=com_tounicode):
                    caminho = self.pdfs[(formato, com_tounicode)]
                    analise = _analisar(caminho, Biblioteca())

                    self.assertEqual(len(analise.resultados), 3)
                    self.assertEqual(analise.confiaveis, [])
                    self.assertEqual(analise.mapas_automaticos, {})
                    for r in analise.resultados:
                        self.assertEqual(r.status, NAO_IDENTIFICADO)
                        self.assertTrue(r.assinatura)  # o glifo foi desenhado

                    tabelas = extrair.extrair_tabelas_brutas(caminho, analise)
                    self.assertEqual(len(tabelas), 1)
                    self.assertFalse(tabelas[0].texto_confiavel)
                    esperado = "(cid:1)(cid:2)" if not com_tounicode else "\ue0a1\ue0a2"
                    self.assertEqual(tabelas[0].linhas[0][0], esperado)

    def test_desenho_identico_corrige_cid_e_pua_em_todos_os_formatos(self):
        biblioteca = _biblioteca_confirmada()

        for formato in FORMATOS:
            for com_tounicode in (False, True):
                with self.subTest(formato=formato, pua=com_tounicode):
                    caminho = self.pdfs[(formato, com_tounicode)]
                    analise = _analisar(caminho, biblioteca)

                    self.assertEqual(len(analise.confiaveis), 3)
                    self.assertEqual(analise.pendentes, [])

                    tabelas = extrair.extrair_tabelas_brutas(caminho, analise)
                    self.assertTrue(tabelas[0].texto_confiavel)
                    self.assertEqual(
                        tabelas[0].linhas, pdf_sintetico.TEXTO_CELULAS
                    )

    def test_mapa_automatico_usa_o_codigo_cid_como_chave(self):
        analise = _analisar(self.pdfs[("cff", False)], _biblioteca_confirmada())
        self.assertEqual(
            analise.mapas_automaticos,
            {"AAAAAA+Teste": {"(cid:1)": "A", "(cid:2)": "B", "(cid:3)": "E"}},
        )

    def test_cid_sem_mapeamento_continua_sinalizado_como_nao_confiavel(self):
        # Biblioteca so com "A": os cids 2 e 3 ficam pendentes.
        biblioteca = Biblioteca(_biblioteca_confirmada().referencias[:1])
        caminho = self.pdfs[("truetype", False)]
        analise = _analisar(caminho, biblioteca)

        self.assertEqual(len(analise.confiaveis) + len(analise.pendentes), 3)
        self.assertEqual(len(analise.confiaveis), 1)

        tabelas = extrair.extrair_tabelas_brutas(caminho, analise)
        self.assertFalse(tabelas[0].texto_confiavel)
        self.assertGreater(tabelas[0].fracao_corrompida, 0)
        self.assertIn("A", "".join(c for l in tabelas[0].linhas for c in l))


# --------------------------------------------------------------------------
# Ciclo completo com uma fonte CFF
# --------------------------------------------------------------------------

class TesteCicloComCffCru(_Base):

    def test_pendente_conferido_por_pessoa_vira_automatico(self):
        caminho = self.pdfs[("cff", False)]
        biblioteca = Biblioteca()
        analise = _analisar(caminho, biblioteca)
        self.assertEqual(len(analise.pendentes), 3)

        with tempfile.TemporaryDirectory() as pasta:
            xlsx, _ = revisao.gravar_revisao(analise, caminho, pasta)

            # A pessoa digita o texto de cada glifo.
            wb = load_workbook(xlsx)
            aba = wb["CONFERENCIA"]
            cabecalho = [c.value for c in aba[1]]
            i_id = cabecalho.index(revisao.COLUNA_ID)
            i_texto = cabecalho.index(revisao.COLUNA_TEXTO)

            for linha in range(2, aba.max_row + 1):
                identificador = aba.cell(row=linha, column=i_id + 1).value
                cid = int(identificador.split("CID:")[1])
                aba.cell(row=linha, column=i_texto + 1).value = TEXTO_DO_CID[cid]
            wb.save(xlsx)

            decisoes = revisao.ler_decisoes(xlsx)
            dados, glifos_json = revisao.ler_dados_json(xlsx)
            resumo = confirmar.confirmar_decisoes(
                decisoes, glifos_json, dados["pdf"], biblioteca
            )

        self.assertEqual(len(resumo["adicionadas"]), 3)
        self.assertEqual(resumo["erros"], [])

        nova = _analisar(caminho, biblioteca)
        self.assertEqual(len(nova.confiaveis), 3)
        self.assertEqual(nova.pendentes, [])

        tabelas = extrair.extrair_tabelas_brutas(caminho, nova)
        self.assertTrue(tabelas[0].texto_confiavel)
        self.assertEqual(tabelas[0].linhas, pdf_sintetico.TEXTO_CELULAS)

        # E a mesma fonte, agora em TrueType, tambem e reconhecida.
        em_truetype = _analisar(self.pdfs[("truetype", False)], biblioteca)
        self.assertEqual(len(em_truetype.confiaveis), 3)


if __name__ == "__main__":
    unittest.main()
