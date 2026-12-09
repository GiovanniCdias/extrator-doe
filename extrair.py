
"""
extrair.py - Extracao de tabelas de PDFs.

Responsabilidades:
    - Abrir o PDF.
    - Localizar tabelas.
    - Corrigir caracteres PUA conhecidos.
    - Corrigir tambem os PUA e os "(cid:N)" identificados automaticamente
      por desenho identico de glifo (identificar.py), sem nunca aplicar
      sugestoes.
    - Reconstruir os espacos entre caracteres.
    - Preservar as linhas e celulas das tabelas.
    - Registrar, para cada tabela, os dados que permitem ligar pedacos de
      uma mesma tabela entre paginas/colunas (tabelas.py): quais linhas
      estao em negrito, posicao das colunas e tamanho da pagina.

Este modulo nao normaliza maiusculas nem remove acentos.
Essa responsabilidade continua em normalizar.py.
"""

from dataclasses import dataclass, field

import pdfplumber

from identificar import analisar_pdf_seguro


# Mapeamento da fonte Verdana regular.
MAPA_VERDANA = {
    "\ue01b": "A", "\ue01c": "B", "\ue01d": "C",
    "\ue01e": "D", "\ue01f": "E", "\ue020": "F",
    "\ue021": "G", "\ue022": "H", "\ue023": "I",
    "\ue024": "J", "\ue026": "L", "\ue027": "M",
    "\ue028": "N", "\ue029": "O", "\ue02a": "P",
    "\ue02b": "Q", "\ue02c": "R", "\ue02d": "S",
    "\ue02e": "T", "\ue02f": "U", "\ue030": "V",
    "\ue032": "X", "\ue033": "Y", "\ue034": "Z",
    "\ue039": "a", "\ue03a": "b", "\ue03b": "c",
    "\ue03c": "d", "\ue03d": "e", "\ue03e": "f",
    "\ue03f": "g", "\ue040": "h", "\ue041": "i",
    "\ue042": "j", "\ue044": "l", "\ue045": "m",
    "\ue046": "n", "\ue047": "o", "\ue048": "p",
    "\ue049": "q", "\ue04a": "r", "\ue04b": "s",
    "\ue065": "Â", "\ue067": "Ã", "\ue076": "é",
}

# Mapeamento da fonte Verdana negrito.
MAPA_NEGRITO = {
    "\ue016": "C", "\ue019": "F", "\ue01c": "I",
    "\ue022": "O", "\ue027": "T", "\ue028": "U",
    "\ue029": "V", "\ue02b": "X",
    "\ue02e": "a", "\ue030": "c", "\ue031": "d",
    "\ue032": "e", "\ue036": "i", "\ue038": "l",
    "\ue039": "m", "\ue03a": "n", "\ue03b": "o",
    "\ue03c": "p", "\ue03e": "r", "\ue03f": "s",
    "\ue040": "t", "\ue041": "u", "\ue043": "x",
    "\ue052": "Ã", "\ue053": "Ç", "\ue056": "Í",
    "\ue05a": "Ú", "\ue060": "ê",
}

# Mapeamento de uma ligacao especial.
MAPA_FONTE_ESPECIAL = {
    "\ue05f": "fi",
}

MAPAS_POR_FONTE = {
    "AAAAAA+IZGDXC_Verdana": MAPA_VERDANA,
    "CAAAAA+MFEBBU_Verdana-Bold": MAPA_NEGRITO,
    "FAAAAA+LMOXJW_Verdana": MAPA_FONTE_ESPECIAL,
}

# Fontes de simbolos que nao devem ser consideradas texto corrompido.
FONTES_DE_SIMBOLOS = ("wingdings", "symbol")

# Limites utilizados na reconstrucao.
LIMITE_ESPACO = 0.8
TOLERANCIA_VERTICAL = 2.0

# Uma linha e "em negrito" quando pelo menos esta fracao das letras dela
# usa uma fonte cujo nome contem "bold".
FRACAO_NEGRITO = 0.9

# Faixa Unicode de Uso Privado.
PUA_INICIO = "\ue000"
PUA_FIM = "\uf8ff"


@dataclass
class TabelaBruta:
    """Tabela extraida do PDF."""

    pagina: int
    indice: int
    bbox: tuple
    linhas: list
    texto_confiavel: bool = True
    fracao_corrompida: float = 0.0
    avisos: list = field(default_factory=list)

    # Dados usados por tabelas.py para reconhecer continuacoes.
    # negrito_por_linha[i] e True quando a linha i esta toda em negrito
    # (nos DOE, o cabecalho verdadeiro e sempre em negrito).
    negrito_por_linha: list = field(default_factory=list)
    # Posicao horizontal (x0) de cada coluna da primeira linha.
    colunas_x: list = field(default_factory=list)
    largura_pagina: float = 0.0
    altura_pagina: float = 0.0


def corrigir_caractere(caractere, mapas_extra=None):
    """
    Converte caracteres PUA conforme a fonte utilizada.

    Os mapas confirmados (MAPAS_POR_FONTE) tem prioridade. Depois deles,
    mapas_extra (identificacao automatica, so correspondencias
    confiaveis) e consultado. Sem mapeamento, o caractere original e
    preservado.
    """

    fonte = caractere["fontname"]
    texto = caractere["text"]

    mapa = MAPAS_POR_FONTE.get(fonte, {})

    if texto in mapa:
        return mapa[texto]

    if mapas_extra:
        return mapas_extra.get(fonte, {}).get(texto, texto)

    return texto


def reconstruir_linha(caracteres, mapas_extra=None):
    """Reconstrói uma linha usando a distancia entre caracteres."""

    caracteres = sorted(caracteres, key=lambda c: c["x0"])

    texto = ""
    caractere_anterior = None

    for caractere in caracteres:

        atual = corrigir_caractere(caractere, mapas_extra)

        if caractere_anterior is not None:

            distancia = (
                caractere["x0"] - caractere_anterior["x1"]
            )

            if distancia > LIMITE_ESPACO:
                texto += " "

        texto += atual
        caractere_anterior = caractere

    return texto


def corrigir_celula(pagina, bbox, mapas_extra=None):
    """Corrige os caracteres e reconstrói o texto de uma celula."""

    if bbox is None:
        return ""

    caracteres = pagina.crop(bbox).chars

    if not caracteres:
        return ""

    caracteres = sorted(
        caracteres,
        key=lambda c: (c["top"], c["x0"])
    )

    linhas = []
    linha_atual = []
    topo_linha = None

    for caractere in caracteres:

        if topo_linha is None:
            topo_linha = caractere["top"]
            linha_atual.append(caractere)
            continue

        diferenca_vertical = abs(
            caractere["top"] - topo_linha
        )

        if diferenca_vertical <= TOLERANCIA_VERTICAL:
            linha_atual.append(caractere)

        else:
            linhas.append(reconstruir_linha(linha_atual, mapas_extra))

            linha_atual = [caractere]
            topo_linha = caractere["top"]

    if linha_atual:
        linhas.append(reconstruir_linha(linha_atual, mapas_extra))

    return "\n".join(linhas)


def _fracao_corrompida(pagina, bbox, mapas_extra=None):
    """Calcula a proporcao de caracteres PUA/CID sem mapeamento."""

    caracteres = pagina.crop(bbox).chars

    caracteres = [
        c for c in caracteres
        if not any(
            fonte in c["fontname"].lower()
            for fonte in FONTES_DE_SIMBOLOS
        )
    ]

    if not caracteres:
        return 0.0

    desconhecidos = 0

    for caractere in caracteres:

        texto = caractere["text"]

        if not texto:
            continue

        eh_pua = any(
            PUA_INICIO <= letra <= PUA_FIM
            for letra in texto
        )

        # Codigos PUA e "(cid:N)" so sao legiveis se houver mapeamento
        # (fixo ou identificado por desenho identico).
        if eh_pua or "(cid:" in texto:
            fonte = caractere["fontname"]
            mapa = MAPAS_POR_FONTE.get(fonte, {})
            mapa_extra = (mapas_extra or {}).get(fonte, {})

            if texto not in mapa and texto not in mapa_extra:
                desconhecidos += 1

    return desconhecidos / len(caracteres)


def _linha_em_negrito(pagina, celulas):
    """
    Informa se uma linha da tabela esta (quase) toda em negrito.

    Considera so as letras visiveis, ignora fontes de simbolos e linhas
    sem nenhum texto (que nao contam como negrito).
    """

    total = 0
    em_negrito = 0

    for bbox in celulas:

        if bbox is None:
            continue

        for caractere in pagina.crop(bbox).chars:

            if not caractere["text"].strip():
                continue

            nome_fonte = caractere["fontname"].lower()

            if any(simbolo in nome_fonte for simbolo in FONTES_DE_SIMBOLOS):
                continue

            total += 1

            if "bold" in nome_fonte:
                em_negrito += 1

    if total == 0:
        return False

    return em_negrito / total >= FRACAO_NEGRITO


def contar_paginas(caminho_pdf):
    """Retorna a quantidade de paginas do PDF."""

    with pdfplumber.open(caminho_pdf) as pdf:
        return len(pdf.pages)


def extrair_tabelas_brutas(caminho_pdf, analise=None):
    """
    Extrai todas as tabelas do PDF.

    Retorna uma lista de TabelaBruta, preservando a ordem
    das paginas, tabelas, linhas e celulas.

    analise: resultado de identificar.analisar_pdf. Se omitida, a
    analise e feita aqui. Somente os mapeamentos confiaveis dela sao
    aplicados; glifos em conferencia ou nao identificados mantem o
    caractere original.
    """

    if analise is None:
        analise = analisar_pdf_seguro(
            caminho_pdf,
            MAPAS_POR_FONTE,
            fontes_ignoradas=FONTES_DE_SIMBOLOS,
        )

    mapas_extra = analise.mapas_automaticos
    resultado = []

    with pdfplumber.open(caminho_pdf) as pdf:

        for numero, pagina in enumerate(pdf.pages, start=1):

            tabelas = pagina.find_tables()

            for indice, tabela in enumerate(tabelas, start=1):

                linhas = []
                negrito_por_linha = []

                for linha in tabela.rows:

                    celulas = []

                    for bbox in linha.cells:
                        texto = corrigir_celula(
                            pagina, bbox, mapas_extra
                        )
                        celulas.append(texto)

                    linhas.append(celulas)
                    negrito_por_linha.append(
                        _linha_em_negrito(pagina, linha.cells)
                    )

                colunas_x = [
                    c[0] for c in tabela.rows[0].cells if c is not None
                ] if tabela.rows else []

                fracao = _fracao_corrompida(
                    pagina,
                    tabela.bbox,
                    mapas_extra
                )

                confiavel = fracao == 0

                avisos = []

                if not confiavel:
                    percentual = f"{fracao:.1%}"
                    if percentual == "0.0%" and fracao > 0:
                        percentual = "menos de 0,1%"

                    avisos.append(
                        f"{percentual} dos caracteres possuem "
                        "mapeamento desconhecido. "
                        "O texto precisa de conferencia."
                    )

                    if analise.pendentes:
                        avisos.append(
                            "Ha glifos pendentes de conferencia no "
                            "documento (veja a planilha de revisao de glifos)."
                        )

                    if analise.erro:
                        avisos.append(
                            "A identificacao automatica de glifos "
                            f"nao pode ser executada ({analise.erro})."
                        )

                resultado.append(
                    TabelaBruta(
                        pagina=numero,
                        indice=indice,
                        bbox=tabela.bbox,
                        linhas=linhas,
                        texto_confiavel=confiavel,
                        fracao_corrompida=fracao,
                        avisos=avisos,
                        negrito_por_linha=negrito_por_linha,
                        colunas_x=colunas_x,
                        largura_pagina=float(pagina.width),
                        altura_pagina=float(pagina.height),
                    )
                )

    return resultado
