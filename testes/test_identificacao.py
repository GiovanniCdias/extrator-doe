"""
Testes da identificacao automatica de glifos PUA.

Executar a partir da pasta do projeto:
    python -m unittest discover -s testes -v

Os testes que dependem de PDFs sao ignorados se o arquivo nao existir
em entrada/.
"""

import copy
import json
import os
import tempfile
import unittest

import numpy as np
from openpyxl import load_workbook

import confirmar
import extrair
import glifos
import identificar
import revisao
from biblioteca import Biblioteca, Referencia
from identificar import (
    CONFERENCIA,
    CONFIAVEL,
    NAO_IDENTIFICADO,
    Analise,
    ResultadoGlifo,
)

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PDF_0105 = os.path.join(RAIZ, "entrada", "2026.01.05.DOE.pdf")
PDF_0121 = os.path.join(RAIZ, "entrada", "2026.01.21.DOE.pdf")
PDF_0122 = os.path.join(RAIZ, "entrada", "2026.01.22.DOE.pdf")
PASTA_BASELINE = os.path.join(RAIZ, "testes", "baseline")

PUA_E05A = "\ue05a"  # "E" acentuado em negrito, ainda nao confirmado


def _tabelas_como_dados(tabelas):
    return [
        {
            "pagina": t.pagina,
            "indice": t.indice,
            "linhas": t.linhas,
            "confiavel": t.texto_confiavel,
            "fracao": t.fracao_corrompida,
            "avisos": t.avisos,
        }
        for t in tabelas
    ]


def _analisar(caminho, biblioteca=None):
    return identificar.analisar_pdf(
        caminho,
        extrair.MAPAS_POR_FONTE,
        biblioteca=biblioteca,
        fontes_ignoradas=extrair.FONTES_DE_SIMBOLOS,
    )


def _resultado_vazio(estilo="regular"):
    return ResultadoGlifo(
        fonte="X+Teste", codigo="\ue001", ocorrencias=1, paginas=[1],
        status=NAO_IDENTIFICADO, estilo=estilo,
    )


def _referencia(texto, assinatura, bitmap, estilo="regular"):
    return Referencia(
        texto=texto, estilo=estilo, assinatura=assinatura,
        bitmap=glifos.bitmap_para_texto(bitmap), origem="mapa_inicial",
    )


def _bitmap_quadrado(lado=30):
    bitmap = np.zeros((glifos.ALTURA_BITMAP, glifos.LARGURA_BITMAP), bool)
    bitmap[20:20 + lado, 20:20 + lado] = True
    return bitmap


# --------------------------------------------------------------------------
# glifos.py
# --------------------------------------------------------------------------

class TesteGlifos(unittest.TestCase):

    def test_bitmap_ida_e_volta(self):
        original = _bitmap_quadrado()
        recuperado = glifos.texto_para_bitmap(
            glifos.bitmap_para_texto(original)
        )
        self.assertTrue(np.array_equal(original, recuperado))

    def test_similaridade(self):
        quadrado = _bitmap_quadrado()
        self.assertEqual(glifos.similaridade(quadrado, quadrado), 1.0)
        vazio = np.zeros_like(quadrado)
        self.assertEqual(glifos.similaridade(quadrado, vazio), 0.0)
        self.assertEqual(glifos.similaridade(vazio, vazio), 0.0)

    def test_estilo_da_fonte(self):
        self.assertEqual(glifos.estilo_da_fonte("AAAAAA+ABC_Verdana"), "regular")
        self.assertEqual(
            glifos.estilo_da_fonte("CAAAAA+ABC_Verdana-Bold"), "negrito"
        )
        self.assertEqual(
            glifos.estilo_da_fonte("X+Arial-BoldItalic"), "negrito+italico"
        )

    @unittest.skipUnless(os.path.isfile(PDF_0122), "PDF 22/01 ausente")
    def test_fontes_do_pdf_sao_lidas_e_glifos_localizados(self):
        import pdfplumber

        with pdfplumber.open(PDF_0122) as pdf:
            fontes, conflitos = glifos.carregar_fontes_embutidas(pdf)

        self.assertEqual(conflitos, set())
        self.assertIn("AAAAAA+ICXPMX_Verdana", fontes)

        fonte = fontes["AAAAAA+ICXPMX_Verdana"]
        nome, falha = glifos.localizar_glifo(fonte, "\ue019")
        self.assertIsNone(falha)
        desenho = glifos.desenhar_glifo(fonte.ttf, nome)
        self.assertFalse(desenho.vazio)

        # Codigo inexistente nao pode ser "adivinhado".
        nome, falha = glifos.localizar_glifo(fonte, "\uf8fe")
        self.assertIsNone(nome)
        self.assertIsNotNone(falha)


# --------------------------------------------------------------------------
# biblioteca.py
# --------------------------------------------------------------------------

class TesteBiblioteca(unittest.TestCase):

    def test_adicionar_duplicada_e_conflito(self):
        bitmap = _bitmap_quadrado()
        biblioteca = Biblioteca()

        self.assertEqual(
            biblioteca.adicionar(
                Referencia("A", "regular", "sig1",
                           glifos.bitmap_para_texto(bitmap), "humano")),
            "adicionada",
        )
        self.assertEqual(
            biblioteca.adicionar(
                Referencia("A", "regular", "sig1",
                           glifos.bitmap_para_texto(bitmap), "humano")),
            "duplicada",
        )
        # Mesmo desenho e estilo, texto diferente: nunca sobrescreve.
        self.assertEqual(
            biblioteca.adicionar(
                Referencia("B", "regular", "sig1",
                           glifos.bitmap_para_texto(bitmap), "humano")),
            "conflito",
        )
        self.assertEqual(len(biblioteca), 1)
        self.assertEqual(biblioteca.referencias[0].texto, "A")

        # Outro estilo com o mesmo desenho e permitido.
        self.assertEqual(
            biblioteca.adicionar(
                Referencia("A", "negrito", "sig1",
                           glifos.bitmap_para_texto(bitmap), "humano")),
            "adicionada",
        )

    def test_origem_invalida_e_rejeitada(self):
        with self.assertRaises(ValueError):
            Biblioteca().adicionar(
                Referencia("A", "regular", "s", "b", "automatica")
            )

    def test_salvar_e_carregar(self):
        biblioteca = Biblioteca()
        biblioteca.adicionar(
            Referencia("É", "negrito", "sigx",
                       glifos.bitmap_para_texto(_bitmap_quadrado()),
                       "humano", fonte="F", codigo="U+E05A", pdf="x.pdf")
        )
        with tempfile.TemporaryDirectory() as pasta:
            caminho = os.path.join(pasta, "mapas", "b.json")
            biblioteca.salvar(caminho)
            carregada = Biblioteca.carregar(caminho)

        self.assertEqual(len(carregada), 1)
        self.assertEqual(carregada.referencias[0].texto, "É")
        self.assertTrue(carregada.referencias[0].data)

    def test_arquivo_inexistente_gera_biblioteca_vazia(self):
        self.assertEqual(len(Biblioteca.carregar("/nao/existe.json")), 0)

    def test_biblioteca_entregue_tem_os_mapas_atuais(self):
        biblioteca = Biblioteca.carregar()
        total_mapas = sum(len(m) for m in extrair.MAPAS_POR_FONTE.values())
        self.assertEqual(len(biblioteca), total_mapas)
        self.assertTrue(
            all(r.origem == "mapa_inicial" for r in biblioteca.referencias)
        )


# --------------------------------------------------------------------------
# identificar.py - regras de classificacao
# --------------------------------------------------------------------------

class TesteClassificacao(unittest.TestCase):

    def _desenho(self, assinatura, bitmap, nome="uniE001"):
        return glifos.DesenhoGlifo(nome, assinatura, bitmap)

    def test_desenho_identico_e_confiavel(self):
        bitmap = _bitmap_quadrado()
        biblioteca = Biblioteca([_referencia("A", "sigA", bitmap)])
        r = _resultado_vazio()
        identificar._classificar(r, self._desenho("sigA", bitmap), biblioteca)
        self.assertEqual(r.status, CONFIAVEL)
        self.assertEqual(r.texto, "A")

    def test_semelhante_mas_nao_identico_nunca_e_automatico(self):
        bitmap = _bitmap_quadrado()
        quase = bitmap.copy()
        quase[20:23, 20:23] = False  # poucos pixels de diferenca
        biblioteca = Biblioteca([_referencia("A", "sigA", bitmap)])
        r = _resultado_vazio()
        identificar._classificar(r, self._desenho("sigOutra", quase), biblioteca)

        self.assertEqual(r.status, CONFERENCIA)
        self.assertIsNone(r.texto)
        self.assertEqual(r.candidatos[0].texto, "A")
        self.assertEqual(r.candidatos[0].tipo, "visual")
        self.assertGreater(r.candidatos[0].pontuacao, 0.95)

    def test_sem_parecido_fica_nao_identificado(self):
        biblioteca = Biblioteca([_referencia("A", "sigA", _bitmap_quadrado())])
        outro = np.zeros((glifos.ALTURA_BITMAP, glifos.LARGURA_BITMAP), bool)
        outro[70:75, 70:90] = True
        r = _resultado_vazio()
        identificar._classificar(r, self._desenho("sigZ", outro), biblioteca)
        self.assertEqual(r.status, NAO_IDENTIFICADO)
        self.assertIsNone(r.texto)

    def test_desenho_igual_a_dois_textos_vai_para_conferencia(self):
        bitmap = _bitmap_quadrado()
        biblioteca = Biblioteca([
            _referencia("I", "sigI", bitmap),
            _referencia("l", "sigI", bitmap),  # mesmo desenho, outro texto
        ])
        r = _resultado_vazio()
        identificar._classificar(r, self._desenho("sigI", bitmap), biblioteca)
        self.assertEqual(r.status, CONFERENCIA)
        self.assertIsNone(r.texto)
        self.assertEqual({c.texto for c in r.candidatos}, {"I", "l"})

    def test_identico_so_em_outro_estilo_vai_para_conferencia(self):
        bitmap = _bitmap_quadrado()
        biblioteca = Biblioteca([_referencia("A", "sigA", bitmap, "regular")])
        r = _resultado_vazio(estilo="negrito")
        identificar._classificar(r, self._desenho("sigA", bitmap), biblioteca)
        self.assertEqual(r.status, CONFERENCIA)
        self.assertIsNone(r.texto)

    def test_nome_do_glifo_contraditorio_vai_para_conferencia(self):
        bitmap = _bitmap_quadrado()
        biblioteca = Biblioteca([_referencia("A", "sigA", bitmap)])
        r = _resultado_vazio()
        # O nome diz "Atilde" (Ã), mas o desenho confirmado e "A".
        identificar._classificar(
            r, self._desenho("sigA", bitmap, nome="Atilde"), biblioteca
        )
        self.assertEqual(r.status, CONFERENCIA)
        self.assertIsNone(r.texto)

    def test_nome_do_glifo_coerente_mantem_confiavel(self):
        bitmap = _bitmap_quadrado()
        biblioteca = Biblioteca([_referencia("Ã", "sigA", bitmap)])
        r = _resultado_vazio()
        identificar._classificar(
            r, self._desenho("sigA", bitmap, nome="Atilde"), biblioteca
        )
        self.assertEqual(r.status, CONFIAVEL)

    def test_nomes_genericos_sao_ignorados(self):
        for nome in ("uniE019", "glyph00005", "g12", ".notdef", "cid45"):
            self.assertIsNone(identificar._texto_do_nome_do_glifo(nome), nome)
        self.assertEqual(identificar._texto_do_nome_do_glifo("Atilde"), "Ã")


# --------------------------------------------------------------------------
# PDFs reais
# --------------------------------------------------------------------------

class TesteRegressaoPdfsJaTestados(unittest.TestCase):
    """A saida dos PDFs ja validados nao pode mudar."""

    def _comparar(self, caminho, nome_baseline):
        with open(
            os.path.join(PASTA_BASELINE, nome_baseline), encoding="utf-8"
        ) as arquivo:
            esperado = json.load(arquivo)

        atual = _tabelas_como_dados(extrair.extrair_tabelas_brutas(caminho))
        self.assertEqual(atual, esperado)

    @unittest.skipUnless(os.path.isfile(PDF_0105), "PDF 05/01 ausente")
    def test_pdf_2026_01_05_inalterado(self):
        self._comparar(PDF_0105, "2026.01.05.DOE.json")

    @unittest.skipUnless(os.path.isfile(PDF_0121), "PDF 21/01 ausente")
    def test_pdf_2026_01_21_inalterado(self):
        self._comparar(PDF_0121, "2026.01.21.DOE.json")

    def test_corrigir_caractere_mantem_prioridade_dos_mapas_fixos(self):
        caractere = {"fontname": "AAAAAA+IZGDXC_Verdana", "text": "\ue01b"}
        self.assertEqual(extrair.corrigir_caractere(caractere), "A")
        # Mapa extra nunca sobrepoe o mapa confirmado.
        extra = {"AAAAAA+IZGDXC_Verdana": {"\ue01b": "Z"}}
        self.assertEqual(extrair.corrigir_caractere(caractere, extra), "A")
        # Sem mapeamento: caractere original preservado.
        desconhecido = {"fontname": "Outra+Fonte", "text": "\ue999"}
        self.assertEqual(
            extrair.corrigir_caractere(desconhecido, extra), "\ue999"
        )


@unittest.skipUnless(os.path.isfile(PDF_0122), "PDF 22/01 ausente")
class TestePdf20260122(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.analise = _analisar(PDF_0122)

    def test_contagem(self):
        a = self.analise
        self.assertIsNone(a.erro)
        self.assertEqual(len(a.resultados), 30)
        self.assertEqual(len(a.confiaveis), 29)
        self.assertEqual(len(a.para_conferencia), 0)
        self.assertEqual(len(a.nao_identificados), 1)

    def test_pendente_e_o_e_acentuado_negrito(self):
        pendente = self.analise.nao_identificados[0]
        self.assertEqual(pendente.codigo, PUA_E05A)
        self.assertEqual(pendente.estilo, "negrito")
        self.assertEqual(pendente.ocorrencias, 18)
        self.assertTrue(any("F[?]RIAS" in c for c in pendente.contextos))

    def test_so_confiaveis_entram_nos_mapas_automaticos(self):
        aplicados = sum(len(m) for m in self.analise.mapas_automaticos.values())
        self.assertEqual(aplicados, 29)
        for fonte, mapa in self.analise.mapas_automaticos.items():
            self.assertNotIn(PUA_E05A, mapa)

    def test_amostra_de_letras_identificadas(self):
        mapa_regular = self.analise.mapas_automaticos["AAAAAA+ICXPMX_Verdana"]
        mapa_negrito = self.analise.mapas_automaticos["CAAAAA+OLUZSL_Verdana-Bold"]
        self.assertEqual(mapa_regular["\ue019"], "A")
        self.assertEqual(mapa_regular["\ue027"], "O")
        self.assertEqual(mapa_negrito["\ue024"], "O")
        self.assertEqual(mapa_negrito["\ue060"], "Ú")

    def test_texto_extraido_e_pendente_preservado(self):
        tabelas = extrair.extrair_tabelas_brutas(PDF_0122, self.analise)
        todas = [c for t in tabelas for l in t.linhas for c in l]
        texto = "\n".join(todas)

        self.assertIn("MUNICÍPIO", texto)
        self.assertIn("PERÍODO AQUISITIVO", texto)
        self.assertIn("Ananindeua 1", texto)
        # O unico PUA restante e o nao identificado, preservado como veio.
        restantes = {l for l in texto if "\ue000" <= l <= "\uf8ff"}
        self.assertEqual(restantes, {PUA_E05A})

        # Tabelas sem o glifo pendente ficam confiaveis; as demais avisam.
        com_pendente = [t for t in tabelas if PUA_E05A in "".join(
            c for l in t.linhas for c in l)]
        self.assertTrue(com_pendente)
        for t in tabelas:
            self.assertEqual(t.texto_confiavel, t not in com_pendente)
        for t in com_pendente:
            self.assertTrue(any("conferencia" in a for a in t.avisos))

    def test_biblioteca_vazia_nao_aplica_nada(self):
        analise = _analisar(PDF_0122, biblioteca=Biblioteca())
        self.assertEqual(analise.mapas_automaticos, {})
        self.assertEqual(len(analise.confiaveis), 0)
        self.assertEqual(len(analise.nao_identificados), 30)

        tabelas = extrair.extrair_tabelas_brutas(PDF_0122, analise)
        texto = "".join(c for t in tabelas for l in t.linhas for c in l)
        self.assertIn("\ue019", texto)  # PUA original preservado

    def test_remover_referencia_exata_nao_vira_aplicacao_por_semelhanca(self):
        """Sem a referencia exata do 'O' negrito, nada pode ser aplicado."""

        completa = Biblioteca.carregar()
        sem_o = Biblioteca(
            r for r in completa.referencias
            if not (r.texto == "O" and r.estilo == "negrito")
        )
        analise = _analisar(PDF_0122, biblioteca=sem_o)

        resultado = next(
            r for r in analise.resultados
            if r.fonte == "CAAAAA+OLUZSL_Verdana-Bold"
            and r.codigo == "\ue024"
        )
        self.assertNotEqual(resultado.status, CONFIAVEL)
        self.assertNotIn(
            "\ue024",
            analise.mapas_automaticos.get("CAAAAA+OLUZSL_Verdana-Bold", {}),
        )

    def test_falha_na_analise_preserva_o_texto(self):
        analise = identificar.analisar_pdf_seguro("/nao/existe.pdf")
        self.assertIsNotNone(analise.erro)
        self.assertEqual(analise.mapas_automaticos, {})


# --------------------------------------------------------------------------
# Ciclo completo: revisao -> confirmacao -> reprocessamento
# --------------------------------------------------------------------------

@unittest.skipUnless(os.path.isfile(PDF_0122), "PDF 22/01 ausente")
class TesteCicloDeConfirmacao(unittest.TestCase):

    def test_ciclo_completo_numa_copia_da_biblioteca(self):
        biblioteca = copy.deepcopy(Biblioteca.carregar())
        antes = len(biblioteca)
        analise = _analisar(PDF_0122, biblioteca)

        with tempfile.TemporaryDirectory() as pasta:
            # 1) relatorio de revisao
            xlsx, json_ = revisao.gravar_revisao(analise, PDF_0122, pasta)
            self.assertTrue(os.path.isfile(xlsx))
            self.assertTrue(os.path.isfile(json_))

            wb = load_workbook(xlsx)
            self.assertEqual(
                wb.sheetnames,
                ["COMO USAR", "CONFERENCIA", "APLICADOS_AUTOMATICAMENTE"],
            )
            self.assertEqual(wb["CONFERENCIA"].max_row, 2)       # 1 pendente
            self.assertEqual(wb["APLICADOS_AUTOMATICAMENTE"].max_row, 30)  # 29 + cabecalho

            # Sem nada preenchido, nenhuma decisao e lida.
            self.assertEqual(revisao.ler_decisoes(xlsx), [])

            # 2) a pessoa digita o texto confirmado
            aba = wb["CONFERENCIA"]
            cabecalho = [c.value for c in aba[1]]
            aba.cell(
                row=2, column=cabecalho.index(revisao.COLUNA_TEXTO) + 1
            ).value = "É"
            wb.save(xlsx)

            decisoes = revisao.ler_decisoes(xlsx)
            self.assertEqual(len(decisoes), 1)
            dados, glifos_json = revisao.ler_dados_json(xlsx)

            # 3) confirmar.py incorpora a biblioteca
            resumo = confirmar.confirmar_decisoes(
                decisoes, glifos_json, dados["pdf"], biblioteca
            )
            self.assertEqual(len(resumo["adicionadas"]), 1)
            self.assertEqual(resumo["erros"], [])
            self.assertEqual(len(biblioteca), antes + 1)
            self.assertEqual(biblioteca.referencias[-1].origem, "humano")

            # Confirmar de novo e idempotente.
            de_novo = confirmar.confirmar_decisoes(
                decisoes, glifos_json, dados["pdf"], biblioteca
            )
            self.assertEqual(len(de_novo["duplicadas"]), 1)
            self.assertEqual(len(biblioteca), antes + 1)

        # 4) reprocessar: agora todos os 30 glifos sao reconhecidos
        nova = _analisar(PDF_0122, biblioteca)
        self.assertEqual(len(nova.confiaveis), 30)
        self.assertEqual(nova.pendentes, [])
        self.assertEqual(
            nova.mapas_automaticos["CAAAAA+OLUZSL_Verdana-Bold"][PUA_E05A], "É"
        )

        tabelas = extrair.extrair_tabelas_brutas(PDF_0122, nova)
        self.assertTrue(all(t.texto_confiavel for t in tabelas))
        texto = "".join(c for t in tabelas for l in t.linhas for c in l)
        self.assertIn("FÉRIAS", texto)
        self.assertFalse(any("\ue000" <= l <= "\uf8ff" for l in texto))

    def test_sem_pendencias_nao_gera_arquivos(self):
        biblioteca = copy.deepcopy(Biblioteca.carregar())
        analise = _analisar(PDF_0122, biblioteca)
        pendente = analise.nao_identificados[0]
        biblioteca.adicionar(Referencia(
            "É", pendente.estilo, pendente.assinatura,
            glifos.bitmap_para_texto(pendente.bitmap), "humano",
        ))
        resolvida = _analisar(PDF_0122, biblioteca)
        self.assertEqual(resolvida.pendentes, [])

        with tempfile.TemporaryDirectory() as pasta:
            self.assertIsNone(
                revisao.gravar_revisao(resolvida, PDF_0122, pasta)
            )
            self.assertEqual(os.listdir(pasta), [])

        # PDF sem nenhum PUA desconhecido: tambem nao gera nada.
        with tempfile.TemporaryDirectory() as pasta:
            self.assertIsNone(
                revisao.gravar_revisao(Analise(), PDF_0122, pasta)
            )

    def test_planilha_preenchida_nao_e_perdida_ao_reprocessar(self):
        analise = _analisar(PDF_0122, copy.deepcopy(Biblioteca.carregar()))

        with tempfile.TemporaryDirectory() as pasta:
            xlsx, _ = revisao.gravar_revisao(analise, PDF_0122, pasta)

            # Planilha em branco pode ser substituida sem backup.
            revisao.gravar_revisao(analise, PDF_0122, pasta)
            self.assertEqual(len(os.listdir(pasta)), 2)

            wb = load_workbook(xlsx)
            aba = wb["CONFERENCIA"]
            cabecalho = [c.value for c in aba[1]]
            aba.cell(
                row=2, column=cabecalho.index(revisao.COLUNA_TEXTO) + 1
            ).value = "É"
            wb.save(xlsx)

            # Reprocessar antes de confirmar: o trabalho e guardado.
            revisao.gravar_revisao(analise, PDF_0122, pasta)
            copias = [n for n in os.listdir(pasta) if "_preenchida_" in n]
            self.assertEqual(len(copias), 1)
            decisoes = revisao.ler_decisoes(os.path.join(pasta, copias[0]))
            self.assertEqual(decisoes[0]["texto"], "É")
            # A planilha nova volta em branco.
            self.assertEqual(revisao.ler_decisoes(xlsx), [])

    def test_aceitar_sugestao_exige_sugestao(self):
        glifo = {
            "id": "F|U+E001", "fonte": "F", "codigo": "U+E001",
            "estilo": "regular", "assinatura": "s", "bitmap": "b",
            "motivo": "", "candidatos": [],
        }
        decisao = {
            "id": "F|U+E001", "aceitar_sugestao": True,
            "aceitar_bruto": "S", "texto": None,
        }
        biblioteca = Biblioteca()
        resumo = confirmar.confirmar_decisoes(
            [decisao], {glifo["id"]: glifo}, "x.pdf", biblioteca
        )
        self.assertEqual(len(resumo["erros"]), 1)
        self.assertEqual(len(biblioteca), 0)

    def test_conflito_nao_sobrescreve(self):
        bitmap = glifos.bitmap_para_texto(_bitmap_quadrado())
        biblioteca = Biblioteca([
            Referencia("A", "regular", "sigA", bitmap, "mapa_inicial")
        ])
        glifo = {
            "id": "F|U+E001", "fonte": "F", "codigo": "U+E001",
            "estilo": "regular", "assinatura": "sigA", "bitmap": bitmap,
            "motivo": "", "candidatos": [],
        }
        decisao = {
            "id": "F|U+E001", "aceitar_sugestao": False,
            "aceitar_bruto": "", "texto": "B",
        }
        resumo = confirmar.confirmar_decisoes(
            [decisao], {glifo["id"]: glifo}, "x.pdf", biblioteca
        )
        self.assertEqual(len(resumo["conflitos"]), 1)
        self.assertEqual(biblioteca.referencias[0].texto, "A")
        self.assertEqual(len(biblioteca), 1)

    def test_validacao_do_texto_confirmado(self):
        self.assertIsNone(confirmar.validar_texto("É"))
        self.assertIsNone(confirmar.validar_texto("fi"))
        # Vazio, longo demais, com espaco, controle ou PUA (categoria Co).
        for ruim in ("", "ABCD", "A B", "\ue05a", " ", "\n"):
            self.assertIsNotNone(confirmar.validar_texto(ruim), repr(ruim))


if __name__ == "__main__":
    unittest.main()
