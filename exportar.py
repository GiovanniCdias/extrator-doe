"""
exportar.py - gravação de arquivos Excel na pasta "saida".

O Excel é exportado com textos em MAIÚSCULAS e sem acentos,
quebras de linha tratadas, colunas dimensionadas e texto ajustado.

Tabelas que continuam em outra página (ou em outra coluna do jornal) são
unidas em uma única aba por tabelas.py. A linha 1 só recebe o estilo de
cabeçalho (e o painel congelado e o filtro) quando ela é, de fato, um
cabeçalho; caso contrário é um registro como os demais.
"""

import os

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from normalizar import normalizar_texto
from tabelas import agrupar_tabelas

PASTA_SAIDA = "saida"

# Larguras máximas para evitar colunas excessivamente largas.
LARGURA_MINIMA = 14
LARGURA_MAXIMA = 42


def _formatar_planilha(aba, tem_cabecalho=True):
    """
    Ajusta largura das colunas e a apresentação das células.

    tem_cabecalho: se False, a linha 1 é um registro e não recebe estilo de
    cabeçalho nem painel congelado.
    """
    aba.sheet_view.showGridLines = False

    if tem_cabecalho:
        aba.freeze_panes = "A2"

        # Cabeçalho com destaque visual.
        for celula in aba[1]:
            celula.font = Font(bold=True, color="FFFFFF")
            celula.fill = PatternFill(
                fill_type="solid",
                fgColor="1F4E78"
            )
            celula.alignment = Alignment(
                horizontal="center",
                vertical="center",
                wrap_text=True
            )

    # Ajusta a largura de cada coluna conforme o maior conteúdo,
    # respeitando os limites definidos no início do arquivo.
    for indice_coluna in range(1, aba.max_column + 1):
        maior_conteudo = 0

        for linha in aba.iter_rows(
            min_col=indice_coluna,
            max_col=indice_coluna
        ):
            celula = linha[0]
            if celula.value is not None:
                maior_conteudo = max(
                    maior_conteudo,
                    len(str(celula.value))
                )

        largura = max(LARGURA_MINIMA, maior_conteudo + 2)
        largura = min(LARGURA_MAXIMA, largura)

        letra_coluna = get_column_letter(indice_coluna)
        aba.column_dimensions[letra_coluna].width = largura

    # Habilita quebra automática de texto e alinhamento superior.
    # Assim, textos maiores aparecem em várias linhas dentro da célula.
    primeira_linha_de_dados = 2 if tem_cabecalho else 1
    for linha in aba.iter_rows(min_row=primeira_linha_de_dados):
        for celula in linha:
            celula.alignment = Alignment(
                vertical="top",
                wrap_text=True
            )


def salvar_bruto_xlsx(tabelas, caminho_pdf, logicas=None):
    """
    Grava um .xlsx em saida/ com:
      - aba RESUMO: uma linha por tabela encontrada;
      - uma aba por tabela (P1_T1 = página 1, tabela 1). Quando a tabela
        continua em outras páginas/colunas, a aba traz todos os registros
        em ordem e o nome indica o início e o fim (P1_T2-P1_T1).

    tabelas: lista de TabelaBruta (um pedaço por página/coluna).
    logicas: resultado de tabelas.agrupar_tabelas; se omitido, é calculado.

    Todo conteúdo textual é normalizado antes de ser gravado.
    """
    os.makedirs(PASTA_SAIDA, exist_ok=True)

    nome_base = os.path.splitext(os.path.basename(caminho_pdf))[0]
    nome_base = normalizar_texto(nome_base)
    caminho_xlsx = os.path.join(
        PASTA_SAIDA,
        f"{nome_base}_bruto.xlsx"
    )

    if logicas is None:
        logicas = agrupar_tabelas(tabelas)

    wb = Workbook()

    # Aba RESUMO.
    resumo = wb.active
    resumo.title = "RESUMO"
    resumo.append([
        "ABA", "PAGINA", "TABELA", "LINHAS", "COLUNAS",
        "TEXTO CONFIAVEL", "AVISOS", "OBSERVACAO"
    ])

    # Uma aba para cada tabela lógica.
    abas_com_cabecalho = {"RESUMO": True}

    for tabela in logicas:
        aba = wb.create_sheet(tabela.nome_aba)
        abas_com_cabecalho[tabela.nome_aba] = tabela.tem_cabecalho

        for linha in tabela.linhas:
            aba.append([
                "" if celula is None else normalizar_texto(celula)
                for celula in linha
            ])

    # Preenche o resumo depois de criar as abas de dados.
    for tabela in logicas:
        resumo.append([
            tabela.nome_aba,
            tabela.paginas,
            tabela.indice,
            len(tabela.linhas),
            len(tabela.linhas[0]) if tabela.linhas else 0,
            "SIM" if tabela.texto_confiavel else "NAO",
            normalizar_texto(" ".join(tabela.avisos)),
            normalizar_texto("; ".join(tabela.observacoes)),
        ])

    # Formata todas as abas, inclusive RESUMO.
    for aba in wb.worksheets:
        tem_cabecalho = abas_com_cabecalho[aba.title]
        _formatar_planilha(aba, tem_cabecalho)

        # O filtro facilita localizar e ordenar registros no Excel.
        # Só faz sentido quando a linha 1 é um cabeçalho de verdade.
        if tem_cabecalho and aba.max_row > 1 and aba.max_column > 0:
            aba.auto_filter.ref = aba.dimensions

    wb.save(caminho_xlsx)
    return caminho_xlsx
