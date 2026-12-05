"""
Testes da uniao de tabelas que continuam e da identificacao de cabecalho.

Executar a partir da pasta do projeto:
    python -m unittest discover -s testes -v

Tres grupos:
  1. Regras isoladas (sem PDF): usam tabelas montadas na mao.
  2. PDF sintetico de 9 paginas (testes/fixtures/tabela_longa_sintetica.pdf,
     dados ficticios): tabela longa sem cabecalho nas paginas seguintes,
     cabecalho repetido, cabecalho diferente e mudanca de estrutura.
  3. Auditoria nos PDFs reais de entrada/: nenhuma linha perdida,
     duplicada ou fora de ordem. Ignorada se o PDF nao existir.
"""

import os
import tempfile
import unittest

from openpyxl import load_workbook

import exportar
import extrair
from normalizar import normalizar_texto
from tabelas import agrupar_tabelas, ordenar_por_leitura

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PDF_SINTETICO = os.path.join(
    RAIZ, "testes", "fixtures", "tabela_longa_sintetica.pdf"
)
PDFS_REAIS = [
    os.path.join(RAIZ, "entrada", nome)
    for nome in (
        "2026.01.05.DOE.pdf",
        "2026.01.21.DOE.pdf",
        "2026.01.22.DOE.pdf",
    )
]

COLUNAS_5 = [40, 110, 250, 390, 480]
CABECALHO = ["MATRICULA", "NOME", "ESCOLA", "CARGO", "LOTACAO"]


def _registro(n):
    return [f"{n}/1", f"Servidor {n}", f"Escola {n}", "Vigia", "Belem"]


def _peca(
    pagina, linhas, negrito, indice=1, topo=50, base=800,
    x0=40, x1=560, colunas=None,
):
    """Monta um pedaco de tabela (TabelaBruta) sem precisar de PDF."""
    colunas = colunas or [x0 + (c - COLUNAS_5[0]) for c in COLUNAS_5]
    return extrair.TabelaBruta(
        pagina=pagina, indice=indice, bbox=(x0, topo, x1, base),
        linhas=linhas, negrito_por_linha=negrito, colunas_x=colunas,
        largura_pagina=595.0, altura_pagina=842.0,
    )


def _extrair_sem_analise(caminho):
    """Extrai tabelas com a analise de glifos padrao do projeto."""
    return extrair.extrair_tabelas_brutas(caminho)


class TestRegrasIsoladas(unittest.TestCase):

    def test_continuacao_sem_cabecalho_nao_vira_titulo(self):
        p1 = _peca(1, [CABECALHO, _registro(1), _registro(2)],
                   [True, False, False])
        p2 = _peca(2, [_registro(3), _registro(4)], [False, False])

        logicas = agrupar_tabelas([p1, p2])

        self.assertEqual(len(logicas), 1)
        t = logicas[0]
        self.assertTrue(t.tem_cabecalho)
        self.assertEqual(t.linhas[0], CABECALHO)
        # Registro da pagina 2 entra como dado, na ordem original.
        self.assertEqual(
            [l[0] for l in t.linhas[1:]], ["1/1", "2/1", "3/1", "4/1"]
        )
        self.assertEqual(t.cabecalhos_repetidos_removidos, 0)

    def test_cabecalho_repetido_e_removido_uma_vez(self):
        p1 = _peca(1, [CABECALHO, _registro(1)], [True, False])
        p2 = _peca(2, [CABECALHO, _registro(2)], [True, False])
        p3 = _peca(3, [CABECALHO, _registro(3)], [True, False])

        t = agrupar_tabelas([p1, p2, p3])[0]

        self.assertEqual(len(t.linhas), 4)  # 1 cabecalho + 3 registros
        self.assertEqual(t.linhas.count(CABECALHO), 1)
        self.assertEqual(t.cabecalhos_repetidos_removidos, 2)

    def test_cabecalho_diferente_com_mesma_geometria_e_outra_tabela(self):
        outro = ["MATRICULA", "NOME", "UNIDADE", "FUNCAO", "MUNICIPIO"]
        p1 = _peca(1, [CABECALHO, _registro(1)], [True, False])
        p2 = _peca(2, [outro, _registro(2)], [True, False])

        logicas = agrupar_tabelas([p1, p2])

        self.assertEqual(len(logicas), 2)
        self.assertEqual(logicas[1].linhas[0], outro)

    def test_estrutura_diferente_nao_une(self):
        p1 = _peca(1, [CABECALHO, _registro(1)], [True, False])
        p2 = _peca(
            2, [["A", "B", "C"], ["1", "2", "3"]], [True, False],
            colunas=[40, 200, 400],
        )
        self.assertEqual(len(agrupar_tabelas([p1, p2])), 2)

    def test_mesmo_numero_de_colunas_em_outras_posicoes_nao_une(self):
        p1 = _peca(1, [CABECALHO, _registro(1)], [True, False])
        p2 = _peca(
            2, [_registro(2)], [False],
            colunas=[40, 100, 200, 300, 500],
        )
        self.assertEqual(len(agrupar_tabelas([p1, p2])), 2)

    def test_tabela_que_nao_termina_no_fim_da_pagina_nao_une(self):
        p1 = _peca(1, [CABECALHO, _registro(1)], [True, False], base=400)
        p2 = _peca(2, [_registro(2)], [False])
        self.assertEqual(len(agrupar_tabelas([p1, p2])), 2)

    def test_tabela_que_nao_comeca_no_topo_nao_une(self):
        p1 = _peca(1, [CABECALHO, _registro(1)], [True, False])
        p2 = _peca(2, [_registro(2)], [False], topo=400)
        self.assertEqual(len(agrupar_tabelas([p1, p2])), 2)

    def test_pagina_intermediaria_sem_tabela_nao_une(self):
        p1 = _peca(1, [CABECALHO, _registro(1)], [True, False])
        p3 = _peca(3, [_registro(2)], [False])
        self.assertEqual(len(agrupar_tabelas([p1, p3])), 2)

    def test_pedaco_sem_cabecalho_nao_marca_a_linha_1_como_titulo(self):
        # Primeira linha tem matricula (algarismos) e nada esta em negrito.
        p = _peca(2, [_registro(7), _registro(8)], [False, False])

        t = agrupar_tabelas([p])[0]

        self.assertFalse(t.tem_cabecalho)
        self.assertEqual(len(t.linhas), 2)  # nada se perde
        self.assertIn("cabecalho nao identificado", t.observacoes[0])

    def test_sem_negrito_usa_texto_como_plano_b(self):
        p = _peca(1, [CABECALHO, _registro(1)], [False, False])
        self.assertTrue(agrupar_tabelas([p])[0].tem_cabecalho)

    def test_pedaco_todo_em_negrito_continua_como_dado(self):
        # Negrito em todas as linhas nao distingue cabecalho de registro.
        p1 = _peca(1, [CABECALHO, _registro(1)], [True, False])
        p2 = _peca(2, [_registro(2), _registro(3)], [True, True])

        logicas = agrupar_tabelas([p1, p2])

        self.assertEqual(len(logicas), 1)
        self.assertEqual(len(logicas[0].linhas), 4)

    def test_ordem_de_leitura_esquerda_antes_da_direita(self):
        # Como no DOE: coluna direita no TOPO, coluna esquerda embaixo.
        # O pdfplumber entrega a direita primeiro (ordena por altura).
        direita = _peca(
            1, [CABECALHO, _registro(3)], [True, False], indice=1,
            topo=50, base=250, x0=305, x1=567,
        )
        esquerda = _peca(
            1, [CABECALHO, _registro(1), _registro(2)],
            [True, False, False], indice=2, topo=514, base=814,
            x0=28, x1=290,
        )

        ordem = ordenar_por_leitura([direita, esquerda])
        self.assertEqual([t.indice for t in ordem], [2, 1])

        t = agrupar_tabelas([direita, esquerda])[0]
        self.assertEqual(
            [l[0] for l in t.linhas[1:]], ["1/1", "2/1", "3/1"]
        )
        self.assertEqual(t.cabecalhos_repetidos_removidos, 1)

    def test_nao_altera_as_tabelas_de_entrada(self):
        p1 = _peca(1, [CABECALHO, _registro(1)], [True, False])
        p2 = _peca(2, [CABECALHO, _registro(2)], [True, False])
        agrupar_tabelas([p1, p2])
        self.assertEqual(len(p1.linhas), 2)
        self.assertEqual(len(p2.linhas), 2)


class TestExcel(unittest.TestCase):

    def setUp(self):
        self._pasta = tempfile.TemporaryDirectory()
        self._saida_original = exportar.PASTA_SAIDA
        exportar.PASTA_SAIDA = self._pasta.name

    def tearDown(self):
        exportar.PASTA_SAIDA = self._saida_original
        self._pasta.cleanup()

    def test_so_o_cabecalho_verdadeiro_recebe_estilo_de_cabecalho(self):
        p1 = _peca(1, [CABECALHO, _registro(1)], [True, False])
        p2 = _peca(2, [_registro(2)], [False])           # continuacao
        p3 = _peca(
            5, [_registro(9), _registro(10)], [False, False],
            topo=300, base=500,                           # sem cabecalho
        )

        caminho = exportar.salvar_bruto_xlsx([p1, p2, p3], "x/teste.pdf")
        wb = load_workbook(caminho)

        com = wb["P1_T1-P2_T1"]
        self.assertEqual(com["A1"].value, "MATRICULA")
        self.assertTrue(com["A1"].font.b)
        self.assertEqual(com.freeze_panes, "A2")
        self.assertIsNotNone(com.auto_filter.ref)
        self.assertEqual(com["A3"].value, "2/1")  # registro, nao titulo
        self.assertFalse(com["A3"].font.b)

        sem = wb["P5_T1"]
        self.assertEqual(sem["A1"].value, "9/1")
        self.assertFalse(sem["A1"].font.b)
        self.assertIsNone(sem.freeze_panes)
        self.assertIsNone(sem.auto_filter.ref)

        # RESUMO traz a explicacao do que foi feito.
        resumo = wb["RESUMO"]
        self.assertEqual(resumo["H1"].value, "OBSERVACAO")
        self.assertIn("CONTINUACAO UNIDA", resumo["H2"].value)
        self.assertIn("CABECALHO NAO IDENTIFICADO", resumo["H3"].value)


@unittest.skipUnless(os.path.isfile(PDF_SINTETICO), "PDF sintetico ausente")
class TestPdfSinteticoNovePaginas(unittest.TestCase):
    """
    9 paginas: X (p1-4, cabecalho so na p1), Y (p5-7, cabecalho diferente
    repetido em cada pagina), Z (p8-9, 3 colunas).
    """

    @classmethod
    def setUpClass(cls):
        cls.pecas = _extrair_sem_analise(PDF_SINTETICO)
        cls.logicas = agrupar_tabelas(cls.pecas)

    def test_tres_tabelas_com_o_tamanho_esperado(self):
        self.assertEqual(len(self.pecas), 9)
        self.assertEqual([len(t.linhas) for t in self.logicas], [144, 106, 61])
        self.assertEqual(
            [(t.pagina_inicial, t.pagina_final) for t in self.logicas],
            [(1, 4), (5, 7), (8, 9)],
        )

    def test_cabecalhos_verdadeiros(self):
        x, y, z = self.logicas
        self.assertEqual(x.linhas[0][2], "ESCOLA")
        self.assertEqual(y.linhas[0][2], "UNIDADE")
        self.assertEqual(z.linhas[0], ["CODIGO", "DESCRICAO", "VALOR"])
        self.assertTrue(all(t.tem_cabecalho for t in self.logicas))

    def test_registros_nunca_viram_titulo(self):
        for t in self.logicas:
            for linha in t.linhas[1:]:
                self.assertNotIn(linha[0], ("MATRICULA", "CODIGO"))
        # O primeiro registro da pagina 2 (1036/1) esta no meio dos dados.
        x = self.logicas[0]
        self.assertEqual(x.linhas[36][0], "1036/1")

    def test_ordem_e_ausencia_de_duplicacao(self):
        x, y, z = self.logicas
        self.assertEqual(
            [l[0] for l in x.linhas[1:]],
            [f"{1000 + n}/1" for n in range(1, 144)],
        )
        self.assertEqual(
            [l[0] for l in y.linhas[1:]],
            [f"{1000 + n}/1" for n in range(201, 306)],
        )
        self.assertEqual(
            [l[0] for l in z.linhas[1:]], [f"Z{n:03d}" for n in range(1, 61)]
        )
        self.assertEqual(y.cabecalhos_repetidos_removidos, 2)

    def test_excel_gerado(self):
        with tempfile.TemporaryDirectory() as pasta:
            original = exportar.PASTA_SAIDA
            exportar.PASTA_SAIDA = pasta
            try:
                caminho = exportar.salvar_bruto_xlsx(
                    self.pecas, PDF_SINTETICO, self.logicas
                )
            finally:
                exportar.PASTA_SAIDA = original
            wb = load_workbook(caminho)

        self.assertEqual(
            wb.sheetnames,
            ["RESUMO", "P1_T1-P4_T1", "P5_T1-P7_T1", "P8_T1-P9_T1"],
        )
        aba = wb["P1_T1-P4_T1"]
        self.assertEqual(aba.max_row, 144)
        self.assertEqual(aba["A1"].value, "MATRICULA")
        self.assertEqual(aba["A37"].value, "1036/1")
        self.assertFalse(aba["A37"].font.b)
        self.assertEqual(aba.freeze_panes, "A2")


def _linhas_em_ordem_de_leitura(pecas):
    """Todas as linhas dos pedacos, na ordem de leitura (sem juntar)."""
    return [
        linha
        for peca in ordenar_por_leitura(pecas)
        for linha in peca.linhas
    ]


class TestAuditoriaPdfsReais(unittest.TestCase):
    """
    Nenhuma linha perdida, duplicada ou fora de ordem; so cabecalhos
    repetidos (identicos ao da propria tabela) podem sair.
    """

    def _auditar(self, caminho):
        pecas = _extrair_sem_analise(caminho)
        logicas = agrupar_tabelas(pecas)

        esperadas = _linhas_em_ordem_de_leitura(pecas)
        gravadas = [l for t in logicas for l in t.linhas]
        removidos = sum(t.cabecalhos_repetidos_removidos for t in logicas)

        # Contagem fecha.
        self.assertEqual(len(gravadas) + removidos, len(esperadas))

        # As linhas gravadas sao exatamente as esperadas, na mesma ordem,
        # exceto as repetidas removidas: percorre as duas listas juntas.
        i = 0
        puladas = 0
        cabecalhos = {
            tuple(t.linhas[0]) for t in logicas if t.tem_cabecalho
        }
        for linha in gravadas:
            while esperadas[i] != linha:
                # So pode ser pulado um cabecalho repetido.
                self.assertIn(tuple(esperadas[i]), cabecalhos)
                puladas += 1
                i += 1
            i += 1
        # Sobras no fim tambem so podem ser cabecalhos repetidos.
        for sobra in esperadas[i:]:
            self.assertIn(tuple(sobra), cabecalhos)
            puladas += 1
        self.assertEqual(puladas, removidos)

        # Excel: cada aba tem as mesmas linhas, normalizadas.
        with tempfile.TemporaryDirectory() as pasta:
            original = exportar.PASTA_SAIDA
            exportar.PASTA_SAIDA = pasta
            try:
                xlsx = exportar.salvar_bruto_xlsx(pecas, caminho, logicas)
            finally:
                exportar.PASTA_SAIDA = original
            wb = load_workbook(xlsx)

        for t in logicas:
            aba = wb[t.nome_aba]
            lidas = [
                ["" if c is None else c for c in linha]
                for linha in aba.iter_rows(values_only=True)
            ]
            esperado = [
                [normalizar_texto(c or "") for c in linha]
                for linha in t.linhas
            ]
            self.assertEqual(lidas, esperado)

        return pecas, logicas

    def _teste_pdf(self, nome):
        caminho = os.path.join(RAIZ, "entrada", nome)
        if not os.path.isfile(caminho):
            self.skipTest(f"{nome} ausente em entrada/")
        return self._auditar(caminho)

    def test_2026_01_05_une_so_a_continuacao_entre_colunas(self):
        pecas, logicas = self._teste_pdf("2026.01.05.DOE.pdf")

        self.assertEqual(len(pecas), 3)
        self.assertEqual(len(logicas), 2)

        ferias = logicas[0]
        self.assertEqual(ferias.nome_aba, "P1_T2-P1_T1")
        self.assertEqual(ferias.cabecalhos_repetidos_removidos, 1)
        # Ordem do documento: a coluna esquerda (Ana...) vem antes da
        # direita (Maria Helena...), e o ultimo registro e o Rubens.
        self.assertEqual(ferias.linhas[1][0], "32964/1")
        self.assertEqual(ferias.linhas[-1][0], "31259/1")
        self.assertEqual(len(ferias.linhas), 1 + 10 + 5)

        # A tabela da pagina 2 (outra estrutura) continua separada.
        self.assertEqual(logicas[1].nome_aba, "P2_T1")
        self.assertEqual(len(logicas[1].linhas[0]), 7)

    def test_2026_01_21_tabelas_diferentes_continuam_separadas(self):
        pecas, logicas = self._teste_pdf("2026.01.21.DOE.pdf")
        self.assertEqual(len(logicas), len(pecas))
        self.assertTrue(all(t.tem_cabecalho for t in logicas))

    def test_2026_01_22_tabelas_diferentes_continuam_separadas(self):
        pecas, logicas = self._teste_pdf("2026.01.22.DOE.pdf")
        self.assertEqual(len(logicas), len(pecas))
        self.assertTrue(all(t.tem_cabecalho for t in logicas))


if __name__ == "__main__":
    unittest.main()
