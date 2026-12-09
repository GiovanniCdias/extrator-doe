"""
identificar.py - identificacao automatica de caracteres desconhecidos.

Sao "desconhecidos" os codigos PUA (ex.: \\ue01b) e os codigos "(cid:N)"
(fontes sem ToUnicode) que ainda nao tem mapeamento.

Fluxo:
    1. Detecta (fonte, codigo) que ainda nao tem mapeamento.
    2. Extrai o desenho de cada glifo na fonte embutida do PDF.
    3. Compara com os glifos ja confirmados (biblioteca.py).
    4. Classifica cada glifo em:

        CONFIAVEL         desenho IDENTICO a um unico texto confirmado,
                          no mesmo estilo de fonte, sem contradicao.
                          Este e o unico caso aplicado automaticamente.
        CONFERENCIA       ha sugestoes (desenho parecido, ambiguo ou de
                          outro estilo), mas uma pessoa precisa decidir.
                          NADA e aplicado.
        NAO_IDENTIFICADO  sem correspondencia aceitavel ou sem como ler
                          o glifo. NADA e aplicado.

Regra de seguranca: so correspondencia exata automatica. Semelhanca
visual, por maior que seja, nunca e aplicada sozinha. Em qualquer duvida
o caractere original permanece no texto.
"""

import re
import unicodedata
from dataclasses import dataclass, field

import pdfplumber
from fontTools.agl import toUnicode as texto_do_nome_agl

from biblioteca import Biblioteca
from glifos import (
    carregar_fontes_embutidas,
    cid_do_codigo,
    desenhar_glifo,
    eh_codigo_cid,
    estilo_da_fonte,
    localizar_glifo,
    similaridade,
)

CONFIAVEL = "confiavel"
CONFERENCIA = "conferencia"
NAO_IDENTIFICADO = "nao_identificado"

# Semelhanca minima (0 a 1) para listar uma sugestao.
LIMIAR_SUGESTAO = 0.85
MAX_SUGESTOES = 3

# Fontes de simbolos nao sao texto corrompido (mesmo criterio de extrair.py).
FONTES_DE_SIMBOLOS_PADRAO = ("wingdings", "symbol")

# Mesmos limites de extrair.py, usados so para montar o contexto de leitura.
LIMITE_ESPACO = 0.8
TOLERANCIA_VERTICAL = 2.0
JANELA_CONTEXTO = 14
MAX_CONTEXTOS = 3

PUA_INICIO = "\ue000"
PUA_FIM = "\uf8ff"

# Nomes de glifo que nao dizem nada sobre o caractere.
_NOME_GENERICO = re.compile(
    r"^(\.notdef|(uni|u)[0-9A-Fa-f]{4,6}|glyph\d+|g\d+|cid\d+|gid\d+)$"
)


@dataclass
class Candidato:
    """Texto possivel para um glifo."""

    texto: str
    pontuacao: float  # 1.0 = desenho identico
    tipo: str         # "exata" ou "visual"
    estilo: str
    origem: str       # origem da referencia na biblioteca


@dataclass
class ResultadoGlifo:
    """Resultado da analise de um (fonte, codigo)."""

    fonte: str
    codigo: str
    ocorrencias: int
    paginas: list
    status: str
    texto: str = None
    candidatos: list = field(default_factory=list)
    motivo: str = ""
    assinatura: str = ""
    estilo: str = ""
    nome_glifo: str = ""
    bitmap: object = None
    contextos: list = field(default_factory=list)

    @property
    def id(self):
        return f"{self.fonte}|{self.codigo_unicode}"

    @property
    def codigo_unicode(self):
        """U+XXXX para codigos PUA, ou CID:N para codigos (cid:N)."""
        cid = cid_do_codigo(self.codigo)
        if cid is not None:
            return f"CID:{cid}"
        return f"U+{ord(self.codigo):04X}"


@dataclass
class Analise:
    """Resultado completo da analise de um PDF."""

    resultados: list = field(default_factory=list)
    mapas_automaticos: dict = field(default_factory=dict)
    tamanho_biblioteca: int = 0
    erro: str = None

    @property
    def confiaveis(self):
        return [r for r in self.resultados if r.status == CONFIAVEL]

    @property
    def para_conferencia(self):
        return [r for r in self.resultados if r.status == CONFERENCIA]

    @property
    def nao_identificados(self):
        return [r for r in self.resultados if r.status == NAO_IDENTIFICADO]

    @property
    def pendentes(self):
        """Tudo que nao foi aplicado automaticamente."""
        return [r for r in self.resultados if r.status != CONFIAVEL]


# --------------------------------------------------------------------------
# Deteccao
# --------------------------------------------------------------------------

def _eh_pua(texto):
    return len(texto) == 1 and PUA_INICIO <= texto <= PUA_FIM


def _eh_desconhecivel(texto):
    """Codigo que so pode ser lido pelo desenho: PUA ou (cid:N)."""
    return _eh_pua(texto) or eh_codigo_cid(texto)


def _detectar_desconhecidos(pdf, mapas_conhecidos, fontes_ignoradas):
    """
    Varre todas as paginas e retorna dict
    (fonte, codigo) -> {"ocorrencias", "paginas", "exemplos"}.

    Um exemplo e (indice_da_pagina, caractere), usado para montar contexto.
    """

    achados = {}

    for indice, pagina in enumerate(pdf.pages):
        for caractere in pagina.chars:
            texto = caractere["text"]
            fonte = caractere["fontname"]

            if not _eh_desconhecivel(texto):
                continue

            if any(s in fonte.lower() for s in fontes_ignoradas):
                continue

            if texto in mapas_conhecidos.get(fonte, {}):
                continue

            registro = achados.setdefault(
                (fonte, texto),
                {"ocorrencias": 0, "paginas": set(), "exemplos": []},
            )
            registro["ocorrencias"] += 1
            registro["paginas"].add(indice + 1)

            if len(registro["exemplos"]) < MAX_CONTEXTOS:
                registro["exemplos"].append((indice, caractere))

    return achados


# --------------------------------------------------------------------------
# Classificacao
# --------------------------------------------------------------------------

def _texto_do_nome_do_glifo(nome):
    """Texto que o NOME do glifo indica, ou None se o nome for generico."""

    if not nome or _NOME_GENERICO.match(nome):
        return None

    try:
        texto = texto_do_nome_agl(nome)
    except Exception:
        return None

    if not texto or any(_eh_pua(letra) for letra in texto):
        return None

    return texto


def _normalizar_comparacao(texto):
    return unicodedata.normalize("NFKC", texto)


def _candidatos_visuais(desenho, estilo, biblioteca):
    """Melhores candidatos por semelhanca visual (mesmo estilo)."""

    melhores = {}

    for ref in biblioteca.referencias:
        if ref.estilo != estilo:
            continue

        nota = similaridade(desenho.bitmap, ref.bitmap_matriz())

        if nota < LIMIAR_SUGESTAO:
            continue

        atual = melhores.get(ref.texto)
        if atual is None or nota > atual.pontuacao:
            melhores[ref.texto] = Candidato(
                texto=ref.texto,
                pontuacao=round(nota, 4),
                tipo="visual",
                estilo=ref.estilo,
                origem=ref.origem,
            )

    ordenados = sorted(
        melhores.values(), key=lambda c: c.pontuacao, reverse=True
    )
    return ordenados[:MAX_SUGESTOES]


def _classificar(resultado, desenho, biblioteca):
    """Preenche status, texto, candidatos e motivo de um resultado."""

    estilo = resultado.estilo
    exatas = biblioteca.buscar_exata(desenho.assinatura)
    mesmo_estilo = [r for r in exatas if r.estilo == estilo]
    outro_estilo = [r for r in exatas if r.estilo != estilo]

    textos = sorted({r.texto for r in mesmo_estilo})

    # --- desenho identico encontrado ------------------------------------
    if textos:
        resultado.candidatos = [
            Candidato(
                texto=t,
                pontuacao=1.0,
                tipo="exata",
                estilo=estilo,
                origem=next(r.origem for r in mesmo_estilo if r.texto == t),
            )
            for t in textos
        ]

        if len(textos) > 1:
            resultado.status = CONFERENCIA
            resultado.motivo = (
                "desenho identico a mais de um texto confirmado: "
                + ", ".join(repr(t) for t in textos)
            )
            return

        contradicao = [r for r in outro_estilo if r.texto != textos[0]]
        if contradicao:
            resultado.status = CONFERENCIA
            resultado.motivo = (
                "desenho identico tambem em outro estilo de fonte, "
                "com texto diferente"
            )
            return

        # Confere o nome do glifo, quando ele for informativo.
        nome_indica = _texto_do_nome_do_glifo(desenho.nome_glifo)
        if nome_indica is not None and (
            _normalizar_comparacao(nome_indica)
            != _normalizar_comparacao(textos[0])
        ):
            resultado.status = CONFERENCIA
            resultado.motivo = (
                f"o nome do glifo ({desenho.nome_glifo}) indica "
                f"{nome_indica!r}, mas o desenho confirmado e "
                f"{textos[0]!r}"
            )
            return

        resultado.status = CONFIAVEL
        resultado.texto = textos[0]
        resultado.motivo = "desenho identico a glifo confirmado"
        return

    # --- identico, mas so em outro estilo --------------------------------
    if outro_estilo:
        resultado.candidatos = [
            Candidato(
                texto=r.texto,
                pontuacao=1.0,
                tipo="exata",
                estilo=r.estilo,
                origem=r.origem,
            )
            for r in outro_estilo
        ]
        resultado.status = CONFERENCIA
        resultado.motivo = (
            "desenho identico so em outro estilo de fonte "
            f"({outro_estilo[0].estilo}); o estilo deste glifo e {estilo}"
        )
        return

    # --- semelhanca visual (nunca automatica) -----------------------------
    visuais = _candidatos_visuais(desenho, estilo, biblioteca)

    if visuais:
        resultado.candidatos = visuais
        resultado.status = CONFERENCIA
        resultado.motivo = (
            "nenhum desenho identico; ha glifos parecidos para conferir"
        )
        return

    resultado.status = NAO_IDENTIFICADO
    resultado.motivo = "nenhum glifo confirmado e parecido o bastante"


# --------------------------------------------------------------------------
# Contexto de leitura (ajuda a conferencia humana)
# --------------------------------------------------------------------------

def _texto_do_caractere(caractere, mapas_conhecidos, mapas_automaticos):
    fonte, texto = caractere["fontname"], caractere["text"]
    for mapa in (mapas_conhecidos, mapas_automaticos):
        if texto in mapa.get(fonte, {}):
            return mapa[fonte][texto]
    return "?" if _eh_desconhecivel(texto) else texto


def _montar_contexto(pagina, alvo, mapas_conhecidos, mapas_automaticos):
    """Trecho da linha ao redor do caractere, com [?] no glifo alvo."""

    linha = [
        c for c in pagina.chars
        if abs(c["top"] - alvo["top"]) <= TOLERANCIA_VERTICAL
    ]
    linha.sort(key=lambda c: c["x0"])

    pecas = []
    posicao_alvo = None
    anterior = None

    for c in linha:
        if anterior is not None and c["x0"] - anterior["x1"] > LIMITE_ESPACO:
            pecas.append(" ")
        if c["fontname"] == alvo["fontname"] and c["text"] == alvo["text"]:
            # Toda ocorrencia do mesmo glifo desconhecido vira [?].
            if c["x0"] == alvo["x0"] and c["top"] == alvo["top"]:
                posicao_alvo = len(pecas)
            pecas.append("[?]")
        else:
            pecas.append(
                _texto_do_caractere(c, mapas_conhecidos, mapas_automaticos)
            )
        anterior = c

    if posicao_alvo is None:
        return ""

    inicio = max(0, posicao_alvo - JANELA_CONTEXTO)
    fim = posicao_alvo + JANELA_CONTEXTO + 1
    return "".join(pecas[inicio:fim]).strip()


# --------------------------------------------------------------------------
# Funcao principal
# --------------------------------------------------------------------------

def analisar_pdf(
    caminho_pdf,
    mapas_conhecidos=None,
    biblioteca=None,
    fontes_ignoradas=FONTES_DE_SIMBOLOS_PADRAO,
):
    """
    Analisa os caracteres PUA e (cid:N) sem mapeamento de um PDF.

    mapas_conhecidos: dict fonte -> {codigo: texto} ja em uso (extrair.py).
    biblioteca: glifos confirmados; se omitida, carrega a biblioteca padrao.

    Retorna Analise. Em Analise.mapas_automaticos ficam SOMENTE os
    mapeamentos classificados como CONFIAVEL.
    """

    mapas_conhecidos = mapas_conhecidos or {}
    biblioteca = biblioteca if biblioteca is not None else Biblioteca.carregar()

    analise = Analise(tamanho_biblioteca=len(biblioteca))

    with pdfplumber.open(caminho_pdf) as pdf:
        achados = _detectar_desconhecidos(
            pdf, mapas_conhecidos, fontes_ignoradas
        )

        if not achados:
            return analise

        fontes, conflitos = carregar_fontes_embutidas(pdf)

        for (nome_fonte, codigo), registro in sorted(achados.items()):
            resultado = ResultadoGlifo(
                fonte=nome_fonte,
                codigo=codigo,
                ocorrencias=registro["ocorrencias"],
                paginas=sorted(registro["paginas"]),
                status=NAO_IDENTIFICADO,
                estilo=estilo_da_fonte(nome_fonte),
            )
            analise.resultados.append(resultado)

            fonte = fontes.get(nome_fonte)

            if nome_fonte in conflitos:
                resultado.motivo = (
                    "o mesmo nome de fonte aparece com programas "
                    "diferentes no PDF"
                )
                continue

            if fonte is None:
                resultado.motivo = (
                    "fonte sem programa TrueType/CFF embutido que o "
                    "programa saiba ler (ex.: Type1 ou Type3); "
                    "nao ha desenho para comparar"
                )
                continue

            nome_glifo, falha = localizar_glifo(fonte, codigo)
            if falha:
                resultado.motivo = falha
                continue

            try:
                desenho = desenhar_glifo(fonte.ttf, nome_glifo)
            except Exception as erro:
                resultado.motivo = f"falha ao desenhar o glifo: {erro}"
                continue

            resultado.nome_glifo = nome_glifo
            resultado.assinatura = desenho.assinatura
            resultado.bitmap = desenho.bitmap

            if desenho.vazio:
                resultado.motivo = "glifo sem desenho (espaco ou vazio)"
                continue

            _classificar(resultado, desenho, biblioteca)

        for resultado in analise.confiaveis:
            analise.mapas_automaticos.setdefault(resultado.fonte, {})[
                resultado.codigo
            ] = resultado.texto

        # Contexto de leitura para quem vai conferir os pendentes.
        for resultado in analise.pendentes:
            registro = achados[(resultado.fonte, resultado.codigo)]
            for indice, caractere in registro["exemplos"]:
                contexto = _montar_contexto(
                    pdf.pages[indice],
                    caractere,
                    mapas_conhecidos,
                    analise.mapas_automaticos,
                )
                if contexto and contexto not in resultado.contextos:
                    resultado.contextos.append(contexto)

    return analise


def analisar_pdf_seguro(caminho_pdf, mapas_conhecidos=None, **opcoes):
    """
    Igual a analisar_pdf, mas nunca interrompe a extracao.

    Se algo falhar, retorna uma Analise sem mapeamentos automaticos e com
    a mensagem de erro; o texto original e preservado.
    """

    try:
        return analisar_pdf(caminho_pdf, mapas_conhecidos, **opcoes)
    except Exception as erro:
        return Analise(erro=f"{type(erro).__name__}: {erro}")
