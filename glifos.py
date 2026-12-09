"""
glifos.py - fontes embutidas no PDF e desenhos de glifos.

Responsabilidades:
    - Ler as fontes embutidas no PDF (sem depender de PyMuPDF): TrueType
      (FontFile2) e CFF/OpenType-CFF (FontFile3), sempre como fontes Type0.
    - Descobrir qual glifo da fonte corresponde a um codigo PUA do texto
      ou a um codigo "(cid:N)" (fonte sem ToUnicode).
    - Gerar a ASSINATURA do desenho do glifo (hash dos contornos).
    - Gerar um BITMAP do glifo, para comparacao visual aproximada.

Este modulo nao decide nada sobre qual letra um glifo representa.
Essa decisao pertence a identificar.py.
"""

import base64
import hashlib
import io
import re
from dataclasses import dataclass, field

import numpy as np
from fontTools.pens.basePen import BasePen
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.ttLib import TTFont, newTable
from PIL import Image, ImageDraw
from pdfminer.cmapdb import CMapParser, FileUnicodeMap
from pdfminer.pdftypes import resolve1

# Unidades por em usadas para normalizar fontes com tamanhos diferentes.
EM_NORMALIZADO = 2048

# Caixa desenhada no bitmap, em ems: (x0, y0, x1, y1).
# Cobre descendentes e ascendentes sem recortar o glifo.
CAIXA_EM = (-0.20, -0.35, 1.40, 1.15)
PIXELS_POR_EM = 64
LARGURA_BITMAP = int(round((CAIXA_EM[2] - CAIXA_EM[0]) * PIXELS_POR_EM))
ALTURA_BITMAP = int(round((CAIXA_EM[3] - CAIXA_EM[1]) * PIXELS_POR_EM))

# Passos usados para transformar curvas em segmentos de reta.
PASSOS_CURVA = 8


@dataclass
class FonteEmbutida:
    """Fonte embutida (CIDFontType2 ou CIDFontType0) lida do PDF."""

    nome: str
    ttf: TTFont
    sha1: str
    cid_para_texto: dict = field(default_factory=dict)
    cid_para_gid: object = None  # None = Identity; ou bytes do CIDToGIDMap
    # Fontes CFF com charset CID (CIDFontType0): dict cid -> glifo.
    # None = CID e o proprio indice do glifo.
    cid_para_gid_cff: object = None
    formato: str = "truetype"    # "truetype", "opentype" ou "cff"

    def gid_do_cid(self, cid):
        """Converte CID em indice de glifo (CIDToGIDMap ou charset CFF)."""
        if self.cid_para_gid_cff is not None:
            return self.cid_para_gid_cff.get(cid)
        if self.cid_para_gid is None:
            return cid
        inicio = cid * 2
        pedaco = self.cid_para_gid[inicio:inicio + 2]
        if len(pedaco) < 2:
            return None
        return int.from_bytes(pedaco, "big")

    def nome_do_glifo(self, gid):
        """Nome do glifo no indice informado (ou None)."""
        ordem = self.ttf.getGlyphOrder()
        if gid is None or not 0 <= gid < len(ordem):
            return None
        return ordem[gid]


@dataclass
class DesenhoGlifo:
    """Desenho de um glifo, pronto para comparacao."""

    nome_glifo: str
    assinatura: str
    bitmap: np.ndarray  # matriz booleana ALTURA x LARGURA

    @property
    def vazio(self):
        return not self.bitmap.any()


# --------------------------------------------------------------------------
# Leitura das fontes embutidas
# --------------------------------------------------------------------------

def _nome_base_da_fonte(fonte_pdf):
    nome = resolve1(fonte_pdf.get("BaseFont"))
    nome = getattr(nome, "name", nome)
    if isinstance(nome, bytes):
        nome = nome.decode("latin-1")
    return str(nome).lstrip("/").strip("'")


_PADRAO_CID = re.compile(r"^\(cid:(\d+)\)$")


def cid_do_codigo(codigo):
    """CID de um codigo no formato '(cid:N)', ou None se nao for esse formato."""

    achado = _PADRAO_CID.match(codigo or "")
    return int(achado.group(1)) if achado else None


def eh_codigo_cid(codigo):
    return cid_do_codigo(codigo) is not None


def cmap_da_fonte(ttf):
    """cmap da fonte, ou {} quando ela nao tem tabela cmap (CFF cru)."""

    if "cmap" not in ttf:
        return {}
    return ttf.getBestCmap() or {}


def _ttfont_de_cff_cru(dados):
    """
    Monta um TTFont a partir de um CFF cru (FontFile3 / CIDFontType0C).

    O CFF cru nao tem head, hmtx nem cmap. Cria so o minimo necessario
    para desenhar os glifos: unidades por em (do FontMatrix) e metricas
    vazias (a largura nao importa para o contorno).
    """

    ttf = TTFont()
    ttf["CFF "] = newTable("CFF ")
    ttf["CFF "].decompile(dados, ttf)

    topo = ttf["CFF "].cff[0]
    matriz = getattr(topo, "FontMatrix", None) or [0.001]
    unidades = int(round(1.0 / matriz[0])) if matriz[0] else 1000

    cabecalho = newTable("head")
    cabecalho.unitsPerEm = unidades
    ttf["head"] = cabecalho

    metricas = newTable("hmtx")
    metricas.metrics = {nome: (0, 0) for nome in ttf.getGlyphOrder()}
    ttf["hmtx"] = metricas

    return ttf


def _mapa_cid_gid_cff(topo):
    """
    dict cid -> indice do glifo para CFF com charset CID (CID-keyed).

    Devolve None quando o CFF e "name-keyed": nesse caso, pela
    especificacao do PDF, o CID e o proprio indice do glifo.
    """

    if not hasattr(topo, "ROS"):
        return None

    mapa = {}
    for gid, nome in enumerate(topo.charset):
        digitos = re.sub(r"\D", "", nome)
        if nome != ".notdef" and digitos:
            mapa[int(digitos)] = gid
    mapa.setdefault(0, 0)
    return mapa


def _nome_do_literal(valor):
    valor = resolve1(valor)
    valor = getattr(valor, "name", valor)
    if isinstance(valor, bytes):
        valor = valor.decode("latin-1")
    return str(valor) if valor is not None else None


def _abrir_programa_da_fonte(descritor):
    """
    Abre o programa de fonte embutido. Retorna (TTFont, dados, formato)
    ou None se o formato nao for suportado.

    Suportados: TrueType (FontFile2), OpenType com glyf ou CFF e CFF cru
    (FontFile3). Type1 (FontFile) e CFF2 ficam de fora.
    """

    if "FontFile2" in descritor:
        dados = resolve1(descritor["FontFile2"]).get_data()
        return TTFont(io.BytesIO(dados)), dados, "truetype"

    if "FontFile3" in descritor:
        fluxo = resolve1(descritor["FontFile3"])
        subtipo = _nome_do_literal(fluxo.attrs.get("Subtype"))
        dados = fluxo.get_data()

        if subtipo == "OpenType":
            ttf = TTFont(io.BytesIO(dados))
            if "glyf" not in ttf and "CFF " not in ttf:
                return None
            return ttf, dados, "opentype"

        if subtipo == "CIDFontType0C":
            return _ttfont_de_cff_cru(dados), dados, "cff"

    return None


def _ler_fonte_type0(fonte_pdf):
    """Retorna FonteEmbutida ou None se o tipo de fonte nao e suportado."""

    descendentes = resolve1(fonte_pdf.get("DescendantFonts"))
    if not descendentes:
        return None

    cid_font = resolve1(descendentes[0])
    descritor = resolve1(cid_font.get("FontDescriptor"))

    if not descritor:
        return None

    aberta = _abrir_programa_da_fonte(descritor)
    if aberta is None:
        return None

    ttf, dados, formato = aberta

    cid_para_texto = {}
    if "ToUnicode" in fonte_pdf:
        mapa = FileUnicodeMap()
        fluxo = resolve1(fonte_pdf["ToUnicode"]).get_data()
        CMapParser(mapa, io.BytesIO(fluxo)).run()
        cid_para_texto = dict(mapa.cid2unichr)

    cid_para_gid = None
    cid_para_gid_cff = None

    if "CFF " in ttf:
        # CFF: o CID vem do charset (ou e o proprio indice do glifo).
        cid_para_gid_cff = _mapa_cid_gid_cff(ttf["CFF "].cff[0])
    else:
        c2g = resolve1(cid_font.get("CIDToGIDMap"))
        if hasattr(c2g, "get_data"):
            cid_para_gid = c2g.get_data()

    return FonteEmbutida(
        nome=_nome_base_da_fonte(fonte_pdf),
        ttf=ttf,
        sha1=hashlib.sha1(dados).hexdigest(),
        cid_para_texto=cid_para_texto,
        cid_para_gid=cid_para_gid,
        cid_para_gid_cff=cid_para_gid_cff,
        formato=formato,
    )


def _percorrer_recursos(recursos, visitados, destino, conflitos):
    """Coleta fontes dos recursos da pagina e de XObjects de formulario."""

    recursos = resolve1(recursos)
    if not recursos or id(recursos) in visitados:
        return
    visitados.add(id(recursos))

    fontes = resolve1(recursos.get("Font")) or {}
    for referencia in fontes.values():
        fonte_pdf = resolve1(referencia)
        if resolve1(fonte_pdf.get("Subtype")) is None:
            continue
        try:
            fonte = _ler_fonte_type0(fonte_pdf)
        except Exception:
            fonte = None
        if fonte is None:
            continue

        existente = destino.get(fonte.nome)
        if existente is None:
            destino[fonte.nome] = fonte
        elif existente.sha1 != fonte.sha1:
            # Mesmo nome, programas de fonte diferentes: nao e seguro
            # escolher um deles.
            conflitos.add(fonte.nome)

    xobjetos = resolve1(recursos.get("XObject")) or {}
    for referencia in xobjetos.values():
        xobj = resolve1(referencia)
        atributos = getattr(xobj, "attrs", None) or {}
        if atributos.get("Subtype") is not None and "Resources" in atributos:
            _percorrer_recursos(
                atributos["Resources"], visitados, destino, conflitos
            )


def carregar_fontes_embutidas(pdf):
    """
    Le as fontes TrueType embutidas de um pdfplumber.PDF.

    Retorna (fontes, conflitos):
        fontes    - dict nome_da_fonte -> FonteEmbutida
        conflitos - set de nomes que aparecem com programas diferentes
    """

    fontes = {}
    conflitos = set()
    visitados = set()

    for pagina in pdf.pages:
        _percorrer_recursos(
            pagina.page_obj.resources, visitados, fontes, conflitos
        )

    return fontes, conflitos


# --------------------------------------------------------------------------
# Codigo PUA -> glifo
# --------------------------------------------------------------------------

def localizar_glifo(fonte, codigo, aceitar_somente_cmap=False):
    """
    Descobre o glifo usado por um codigo do texto (ex.: '\\ue01b' ou
    '(cid:57)').

    Para codigos PUA, o caminho principal e o do proprio PDF: ToUnicode
    (codigo -> CID) e CIDToGIDMap/charset (CID -> glifo). Se a fonte
    tambem tem tabela cmap propria, ela precisa concordar; se discordar,
    o glifo nao e confiavel.

    Para codigos '(cid:N)' (fonte sem ToUnicode), N ja e o CID: vai-se
    direto de CID para glifo. Nao ha texto Unicode para conferir.

    aceitar_somente_cmap so deve ser usado ao semear a biblioteca a partir
    de mapas confirmados visualmente sobre a tabela cmap da fonte: nesse
    caso, um codigo que o texto do PDF nao usa (ausente do ToUnicode) pode
    ser lido direto da cmap. A deteccao em texto nunca usa essa opcao.

    Retorna (nome_do_glifo, motivo_de_falha). Um dos dois e None.
    """

    cid_direto = cid_do_codigo(codigo)

    if cid_direto is not None:
        gid = fonte.gid_do_cid(cid_direto)
        nome = fonte.nome_do_glifo(gid)

        if nome is None:
            return None, "glifo fora do intervalo da fonte"

        return nome, None

    cids = [
        cid for cid, texto in fonte.cid_para_texto.items()
        if texto == codigo
    ]

    cmap = cmap_da_fonte(fonte.ttf)

    if not cids and aceitar_somente_cmap:
        nome_no_cmap = cmap.get(ord(codigo))
        if nome_no_cmap is not None:
            return nome_no_cmap, None

    if len(cids) != 1:
        return None, (
            "o codigo nao aponta para um unico glifo no PDF "
            f"({len(cids)} correspondencias no ToUnicode)"
        )

    gid = fonte.gid_do_cid(cids[0])
    nome = fonte.nome_do_glifo(gid)

    if nome is None:
        return None, "glifo fora do intervalo da fonte"

    nome_no_cmap = cmap.get(ord(codigo))

    if nome_no_cmap is not None and nome_no_cmap != nome:
        return None, (
            "o ToUnicode do PDF e a tabela cmap da fonte discordam "
            f"({nome} x {nome_no_cmap})"
        )

    return nome, None


# --------------------------------------------------------------------------
# Desenho do glifo
# --------------------------------------------------------------------------

class _PenPolilinhas(BasePen):
    """Converte os contornos de um glifo em listas de pontos."""

    def __init__(self, conjunto_glifos, escala):
        super().__init__(conjunto_glifos)
        self.escala = escala
        self.contornos = []
        self._atual = []

    def _ponto(self, p):
        return (p[0] * self.escala, p[1] * self.escala)

    def _moveTo(self, p):
        self._atual = [self._ponto(p)]

    def _lineTo(self, p):
        self._atual.append(self._ponto(p))

    def _curveToOne(self, p1, p2, p3):
        p0 = self._atual[-1]
        p1, p2, p3 = self._ponto(p1), self._ponto(p2), self._ponto(p3)
        for i in range(1, PASSOS_CURVA + 1):
            t = i / PASSOS_CURVA
            u = 1 - t
            self._atual.append((
                u**3 * p0[0] + 3 * u**2 * t * p1[0]
                + 3 * u * t**2 * p2[0] + t**3 * p3[0],
                u**3 * p0[1] + 3 * u**2 * t * p1[1]
                + 3 * u * t**2 * p2[1] + t**3 * p3[1],
            ))

    def _qCurveToOne(self, p1, p2):
        p0 = self._atual[-1]
        p1, p2 = self._ponto(p1), self._ponto(p2)
        for i in range(1, PASSOS_CURVA + 1):
            t = i / PASSOS_CURVA
            u = 1 - t
            self._atual.append((
                u**2 * p0[0] + 2 * u * t * p1[0] + t**2 * p2[0],
                u**2 * p0[1] + 2 * u * t * p1[1] + t**2 * p2[1],
            ))

    def _closePath(self):
        if len(self._atual) >= 3:
            self.contornos.append(self._atual)
        self._atual = []

    def _endPath(self):
        self._closePath()


def _assinatura_dos_contornos(ttf, nome_glifo):
    """Hash dos contornos, normalizado para 2048 unidades por em."""

    conjunto = ttf.getGlyphSet()
    pen = DecomposingRecordingPen(conjunto)
    conjunto[nome_glifo].draw(pen)

    fator = EM_NORMALIZADO / ttf["head"].unitsPerEm

    normalizado = [
        (
            operacao,
            tuple(
                (round(x * fator), round(y * fator))
                for x, y in argumentos
            ),
        )
        for operacao, argumentos in pen.value
    ]

    return hashlib.sha1(repr(normalizado).encode()).hexdigest()[:16]


def _bitmap_do_glifo(ttf, nome_glifo):
    """Rasteriza o glifo numa caixa fixa (regra par-impar nos contornos)."""

    conjunto = ttf.getGlyphSet()
    escala_em = 1.0 / ttf["head"].unitsPerEm
    pen = _PenPolilinhas(conjunto, escala_em)
    conjunto[nome_glifo].draw(pen)

    resultado = np.zeros((ALTURA_BITMAP, LARGURA_BITMAP), dtype=bool)

    x0, y0, _, y1 = CAIXA_EM

    for contorno in pen.contornos:
        pontos = [
            ((x - x0) * PIXELS_POR_EM, (y1 - y) * PIXELS_POR_EM)
            for x, y in contorno
        ]
        imagem = Image.new("1", (LARGURA_BITMAP, ALTURA_BITMAP), 0)
        ImageDraw.Draw(imagem).polygon(pontos, fill=1)
        resultado ^= np.array(imagem, dtype=bool)

    return resultado


def desenhar_glifo(ttf, nome_glifo):
    """Retorna o DesenhoGlifo (assinatura + bitmap) de um glifo."""

    return DesenhoGlifo(
        nome_glifo=nome_glifo,
        assinatura=_assinatura_dos_contornos(ttf, nome_glifo),
        bitmap=_bitmap_do_glifo(ttf, nome_glifo),
    )


# --------------------------------------------------------------------------
# Utilidades de comparacao e armazenamento
# --------------------------------------------------------------------------

def similaridade(bitmap_a, bitmap_b):
    """Intersecao sobre uniao (0 a 1) entre dois bitmaps."""

    uniao = np.logical_or(bitmap_a, bitmap_b).sum()
    if uniao == 0:
        return 0.0
    return float(np.logical_and(bitmap_a, bitmap_b).sum() / uniao)


def bitmap_para_texto(bitmap):
    """Serializa o bitmap (bits empacotados em base64) para JSON."""

    return base64.b64encode(np.packbits(bitmap.ravel()).tobytes()).decode()


def texto_para_bitmap(texto):
    """Operacao inversa de bitmap_para_texto."""

    bytes_ = np.frombuffer(base64.b64decode(texto), dtype=np.uint8)
    bits = np.unpackbits(bytes_)[: ALTURA_BITMAP * LARGURA_BITMAP]
    return bits.reshape(ALTURA_BITMAP, LARGURA_BITMAP).astype(bool)


def bitmap_para_imagem(bitmap, ampliacao=1):
    """Converte o bitmap em imagem PIL (preto sobre branco)."""

    imagem = Image.fromarray(np.where(bitmap, 0, 255).astype(np.uint8), "L")
    if ampliacao != 1:
        imagem = imagem.resize(
            (imagem.width * ampliacao, imagem.height * ampliacao),
            Image.NEAREST,
        )
    return imagem


def estilo_da_fonte(nome_fonte):
    """
    Estilo da fonte a partir do nome (ex.: ...Verdana-Bold -> negrito).

    O nome sem o prefixo de subconjunto e usado so para reconhecer
    negrito/italico; o identificador aleatorio da fonte e ignorado.
    """

    minusculo = nome_fonte.lower()
    partes = []
    if re.search(r"bold|black|heavy", minusculo):
        partes.append("negrito")
    if re.search(r"italic|oblique", minusculo):
        partes.append("italico")
    return "+".join(partes) if partes else "regular"
