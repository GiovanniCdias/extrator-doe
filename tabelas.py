"""
tabelas.py - junta os pedacos de uma mesma tabela e identifica o cabecalho.

Por que este modulo existe
--------------------------
O pdfplumber (extrair.py) entrega cada tabela de cada pagina separadamente.
Quando uma tabela longa continua em outra pagina (ou da coluna esquerda
para a coluna direita do jornal), cada pedaco chegava ao Excel como se fosse
uma tabela nova, e a primeira linha de cada pedaco era formatada como
cabecalho - mesmo sendo um registro (nome, matricula, escola...).

O que este modulo faz
---------------------
1. Coloca os pedacos na ORDEM DE LEITURA do jornal (coluna esquerda de cima
   para baixo, depois coluna direita; tabelas de largura total separam
   blocos).
2. Decide, para cada par de pedacos vizinhos, se o segundo e a CONTINUACAO
   do primeiro. Isso exige TODAS as condicoes abaixo:
     - o primeiro termina no fim da pagina/coluna;
     - o segundo comeca no topo da pagina/coluna;
     - mesma quantidade de colunas e mesma posicao das colunas;
     - o segundo NAO traz um cabecalho diferente do da tabela.
3. Identifica o cabecalho verdadeiro - a primeira linha de um pedaco so e
   cabecalho se houver evidencia (veja _tem_cabecalho_proprio). Nunca se
   assume que a primeira linha de uma pagina e cabecalho.
4. Se o cabecalho se repete no topo da continuacao, ele e removido (uma
   unica vez, so quando o texto e igual ao cabecalho da tabela).

Nenhuma linha de registro e descartada, alterada ou reordenada: so
cabecalhos repetidos (identicos ao cabecalho da propria tabela) saem.
"""

from dataclasses import dataclass, field

from normalizar import normalizar_texto

# Quanto as colunas podem divergir (em pontos do PDF) entre dois pedacos.
TOLERANCIA_COLUNA = 3.0

# A tabela "termina no fim" se sua base esta abaixo desta fracao da altura
# da pagina; "comeca no topo" se o seu topo esta acima desta outra fracao.
FRACAO_FIM_PAGINA = 0.80
FRACAO_TOPO_PAGINA = 0.20

# Margem (em pontos) em torno do centro da pagina para decidir se uma tabela
# esta na coluna esquerda, na direita ou ocupa a largura toda.
TOLERANCIA_CENTRO = 15.0

ESQUERDA = "esquerda"
DIREITA = "direita"
LARGURA_TOTAL = "largura_total"


@dataclass
class TabelaLogica:
    """Uma tabela do documento, possivelmente formada por varios pedacos."""

    pecas: list                 # TabelaBruta, na ordem de leitura
    linhas: list                # todas as linhas (cabecalho 1x, se houver)
    tem_cabecalho: bool         # a linha 1 de "linhas" e o cabecalho?
    cabecalhos_repetidos_removidos: int = 0
    motivos: list = field(default_factory=list)

    @property
    def pagina_inicial(self):
        return self.pecas[0].pagina

    @property
    def pagina_final(self):
        return self.pecas[-1].pagina

    @property
    def indice(self):
        return self.pecas[0].indice

    @property
    def nome_aba(self):
        primeira, ultima = self.pecas[0], self.pecas[-1]
        nome = f"P{primeira.pagina}_T{primeira.indice}"
        if len(self.pecas) > 1:
            nome += f"-P{ultima.pagina}_T{ultima.indice}"
        return nome

    @property
    def paginas(self):
        """Numero da pagina (int) ou texto '2 A 9' quando a tabela continua."""
        if self.pagina_inicial == self.pagina_final:
            return self.pagina_inicial
        return f"{self.pagina_inicial} A {self.pagina_final}"

    @property
    def texto_confiavel(self):
        return all(p.texto_confiavel for p in self.pecas)

    @property
    def avisos(self):
        vistos = []
        for peca in self.pecas:
            for aviso in peca.avisos:
                if aviso not in vistos:
                    vistos.append(aviso)
        return vistos

    @property
    def observacoes(self):
        """Textos curtos que explicam o que foi feito, para auditoria."""
        notas = []
        if len(self.pecas) > 1:
            if self.pagina_inicial == self.pagina_final:
                onde = f"pagina {self.pagina_inicial}, colunas diferentes"
            else:
                onde = (
                    f"paginas {self.pagina_inicial} a {self.pagina_final}"
                )
            notas.append(
                f"continuacao unida: {len(self.pecas)} pedacos ({onde})"
            )
        if self.cabecalhos_repetidos_removidos:
            notas.append(
                "cabecalho repetido removido: "
                f"{self.cabecalhos_repetidos_removidos}x"
            )
        if not self.tem_cabecalho:
            notas.append(
                "cabecalho nao identificado: a linha 1 e dado, "
                "nao titulo"
            )
        return notas


# ----------------------------------------------------------------------
# Ordem de leitura
# ----------------------------------------------------------------------

def _zona(tabela):
    """Diz se a tabela esta na coluna esquerda, direita ou ocupa a largura."""

    largura = tabela.largura_pagina

    if largura <= 0:
        return LARGURA_TOTAL

    meio = largura / 2
    x0, _, x1, _ = tabela.bbox

    if x1 <= meio + TOLERANCIA_CENTRO:
        return ESQUERDA

    if x0 >= meio - TOLERANCIA_CENTRO:
        return DIREITA

    return LARGURA_TOTAL


def _ordenar_colunas(pecas):
    """Coluna esquerda (de cima para baixo) e depois a direita."""

    def por_posicao(t):
        return (t.bbox[1], t.bbox[0])

    esquerda = sorted(
        (t for t in pecas if _zona(t) == ESQUERDA), key=por_posicao
    )
    direita = sorted(
        (t for t in pecas if _zona(t) == DIREITA), key=por_posicao
    )
    return esquerda + direita


def ordenar_por_leitura(tabelas):
    """
    Ordena os pedacos na ordem em que um leitor percorre a pagina.

    Em cada pagina, as tabelas de largura total dividem a pagina em
    blocos (de cima para baixo). Dentro de um bloco, le-se a coluna
    esquerda inteira e depois a direita.
    """

    por_pagina = {}
    for tabela in tabelas:
        por_pagina.setdefault(tabela.pagina, []).append(tabela)

    resultado = []

    for pagina in sorted(por_pagina):

        # Estavel: empates mantem a ordem original de extracao.
        pecas = sorted(
            por_pagina[pagina], key=lambda t: (t.bbox[1], t.bbox[0])
        )

        bloco = []

        for peca in pecas:
            if _zona(peca) == LARGURA_TOTAL:
                resultado.extend(_ordenar_colunas(bloco))
                bloco = []
                resultado.append(peca)
            else:
                bloco.append(peca)

        resultado.extend(_ordenar_colunas(bloco))

    return resultado


# ----------------------------------------------------------------------
# Cabecalho
# ----------------------------------------------------------------------

def _chave_linha(linha):
    """Forma comparavel de uma linha (sem acento/caixa/quebras)."""
    return tuple(normalizar_texto(c or "") for c in linha)


def _negrito_distintivo(peca):
    """
    True/False se o negrito permite distinguir cabecalho de registros;
    None se nao permite (nenhuma linha em negrito, ou todas em negrito).

    Nos DOE o cabecalho verdadeiro e o unico trecho em negrito da tabela.
    """

    negrito = peca.negrito_por_linha

    if not negrito:
        return None

    if len(negrito) == 1:
        # Uma linha so: se for negrito, e o cabecalho.
        return negrito[0] if negrito[0] else None

    if any(negrito) and not all(negrito):
        return negrito[0]

    return None


def _parece_cabecalho_por_texto(linha):
    """
    Plano B, so quando a fonte nao ajuda: cabecalho tem texto e nenhum
    algarismo (matriculas, datas e codigos de registros tem algarismos).
    """

    preenchidas = [c for c in linha if c and c.strip()]

    if not preenchidas:
        return False

    return not any(letra.isdigit() for c in preenchidas for letra in c)


def _tem_cabecalho_proprio(peca):
    """
    A primeira linha deste pedaco e um cabecalho? So e usado para o
    INICIO de uma tabela (um pedaco de continuacao nunca vira cabecalho
    so por ser a primeira linha da pagina).
    """

    if not peca.linhas:
        return False

    distintivo = _negrito_distintivo(peca)

    if distintivo is not None:
        return distintivo

    return _parece_cabecalho_por_texto(peca.linhas[0])


def _traz_cabecalho_diferente(peca):
    """O pedaco comeca com um cabecalho em negrito (evidencia forte)?"""
    return len(peca.linhas) > 1 and _negrito_distintivo(peca) is True


# ----------------------------------------------------------------------
# Continuacao
# ----------------------------------------------------------------------

def _termina_no_fim(peca):
    return peca.bbox[3] >= FRACAO_FIM_PAGINA * peca.altura_pagina


def _comeca_no_topo(peca):
    return peca.bbox[1] <= FRACAO_TOPO_PAGINA * peca.altura_pagina


def _mesma_estrutura(a, b):
    """Mesma quantidade de colunas, nas mesmas posicoes (relativas)."""

    if not a.linhas or not b.linhas:
        return False

    if len(a.linhas[0]) != len(b.linhas[0]):
        return False

    if len(a.colunas_x) != len(b.colunas_x) or not a.colunas_x:
        return False

    a0, b0 = a.colunas_x[0], b.colunas_x[0]

    return all(
        abs((xa - a0) - (xb - b0)) <= TOLERANCIA_COLUNA
        for xa, xb in zip(a.colunas_x, b.colunas_x)
    )


def _vizinhos_na_leitura(a, b):
    """Mesma pagina ou pagina seguinte (nunca saltando paginas)."""
    return b.pagina - a.pagina in (0, 1)


def _classificar_continuacao(atual, peca):
    """
    Decide o que fazer com 'peca' em relacao a tabela 'atual'.

    Retorna:
        "nova"                 - e outra tabela;
        "continuacao"          - continua a tabela; todas as linhas sao dados;
        "continuacao_repetida" - continua a tabela; a linha 1 repete o
                                 cabecalho e deve sair.
    """

    ultima = atual.pecas[-1]

    if not _vizinhos_na_leitura(ultima, peca):
        return "nova"

    if not (_termina_no_fim(ultima) and _comeca_no_topo(peca)):
        return "nova"

    if not _mesma_estrutura(ultima, peca):
        return "nova"

    if atual.tem_cabecalho:
        cabecalho = _chave_linha(atual.linhas[0])
        if _chave_linha(peca.linhas[0]) == cabecalho:
            return "continuacao_repetida"

    # Cabecalho em negrito e DIFERENTE do da tabela: mudanca real de
    # estrutura/assunto, mesmo com as mesmas colunas.
    if _traz_cabecalho_diferente(peca):
        return "nova"

    return "continuacao"


def agrupar_tabelas(tabelas):
    """
    Junta os pedacos (TabelaBruta) em tabelas logicas (TabelaLogica).

    Preserva a ordem de leitura dos registros e todas as linhas, exceto
    os cabecalhos repetidos identicos ao cabecalho da propria tabela.
    """

    logicas = []
    atual = None

    for peca in ordenar_por_leitura(tabelas):

        decisao = "nova" if atual is None else _classificar_continuacao(
            atual, peca
        )

        if decisao == "nova":
            atual = TabelaLogica(
                pecas=[peca],
                linhas=[list(l) for l in peca.linhas],
                tem_cabecalho=_tem_cabecalho_proprio(peca),
            )
            logicas.append(atual)
            continue

        atual.pecas.append(peca)

        if decisao == "continuacao_repetida":
            atual.linhas.extend(list(l) for l in peca.linhas[1:])
            atual.cabecalhos_repetidos_removidos += 1
        else:
            atual.linhas.extend(list(l) for l in peca.linhas)

    return logicas
