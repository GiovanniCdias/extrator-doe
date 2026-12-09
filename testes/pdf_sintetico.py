"""
pdf_sintetico.py - monta PDFs minimos para testar fontes que os PDFs reais
da pasta entrada/ nao cobrem.

Cria fontes proprias (so poligonos, sem arquivos externos) em tres formatos
e as embute num PDF escrito a mao, com uma tabela de 2x2 celulas:

    TrueType   (FontFile2, CIDFontType2)
    OpenType   (FontFile3 /OpenType com CFF, CIDFontType0)
    CFF cru    (FontFile3 /CIDFontType0C, CIDFontType0)

Cada PDF pode ter ou nao ToUnicode. Sem ToUnicode, o pdfminer devolve os
codigos como "(cid:N)". Com ToUnicode, os codigos viram caracteres PUA.

Glifos (CID = indice do glifo): 1 = A, 2 = B, 3 = E.
"""

import io
import zlib

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.ttGlyphPen import TTGlyphPen

FORMAS = {
    "A": [[(100, 0), (500, 700), (900, 0), (700, 0), (500, 400), (300, 0)]],
    "B": [[(100, 0), (100, 700), (800, 700), (800, 0)]],
    "E": [[
        (100, 0), (100, 700), (800, 700), (800, 550), (300, 550),
        (300, 420), (700, 420), (700, 300), (300, 300), (300, 150),
        (800, 150), (800, 0),
    ]],
}
ORDEM = [".notdef"] + list(FORMAS)          # indice do glifo = CID
CID_DE = {nome: i for i, nome in enumerate(ORDEM)}
PUA_DE = {1: "\ue0a1", 2: "\ue0a2", 3: "\ue0a3"}   # usados no ToUnicode


def _desenhar(pen, contornos):
    for contorno in contornos:
        pen.moveTo(contorno[0])
        for ponto in contorno[1:]:
            pen.lineTo(ponto)
        pen.closePath()


_CMAP = {65: "A", 66: "B", 69: "E"}


def _acabamento(fb):
    # O OS/2 exige um cmap na montagem; ele e removido no final.
    fb.setupCharacterMap(_CMAP)
    # lsb = xMin de cada glifo (100); sem isso o fontTools desloca os
    # glifos TrueType ao desenhar. O glifo vazio (.notdef) usa 0.
    fb.setupHorizontalMetrics(
        {n: (1000, 100 if n in FORMAS else 0) for n in ORDEM}
    )
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "Teste", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    del fb.font["cmap"]


def fonte_truetype():
    """
    TTFont com contornos TrueType (glyf).

    Nenhuma das fontes de teste tem tabela cmap (como nos subconjuntos
    embutidos reais): sem ToUnicode, o pdfminer nao tem como adivinhar o
    texto e devolve "(cid:N)".
    """

    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(ORDEM)
    glifos = {}
    for nome in ORDEM:
        pen = TTGlyphPen(None)
        _desenhar(pen, FORMAS.get(nome, []))
        glifos[nome] = pen.glyph()
    fb.setupGlyf(glifos)
    _acabamento(fb)
    return fb.font


def fonte_cff():
    """TTFont OpenType com contornos CFF."""

    fb = FontBuilder(1000, isTTF=False)
    fb.setupGlyphOrder(ORDEM)
    tracos = {}
    for nome in ORDEM:
        pen = T2CharStringPen(1000, None)
        _desenhar(pen, FORMAS.get(nome, []))
        tracos[nome] = pen.getCharString()
    fb.setupCFF("Teste-Regular", {"FullName": "Teste Regular"}, tracos, {})
    _acabamento(fb)
    return fb.font


def _bytes(ttfont):
    buffer = io.BytesIO()
    ttfont.save(buffer)
    return buffer.getvalue()


def bytes_truetype():
    return _bytes(fonte_truetype())


def bytes_opentype_cff():
    return _bytes(fonte_cff())


def bytes_cff_cru():
    return fonte_cff().getTableData("CFF ")


# --------------------------------------------------------------------------
# Escrita do PDF
# --------------------------------------------------------------------------

def _tounicode():
    linhas = [
        "/CIDInit /ProcSet findresource begin 12 dict begin begincmap",
        "/CMapName /Adobe-Identity-UCS def /CMapType 2 def",
        "1 begincodespacerange <0000> <FFFF> endcodespacerange",
        f"{len(PUA_DE)} beginbfchar",
    ]
    for cid, texto in PUA_DE.items():
        linhas.append(f"<{cid:04X}> <{ord(texto):04X}>")
    linhas += ["endbfchar", "endcmap CMapName currentdict /CMap defineresource pop end end"]
    return "\n".join(linhas).encode("ascii")


def _fluxo(dicionario, dados):
    comprimido = zlib.compress(dados)
    cabecalho = f"<< {dicionario} /Filter /FlateDecode /Length {len(comprimido)} >>"
    return cabecalho.encode("ascii") + b"\nstream\n" + comprimido + b"\nendstream"


# Texto das quatro celulas (codigos = CIDs): "AB", "E", "BA", "EAB".
CELULAS = [[(1, 2), (3,)], [(2, 1), (3, 1, 2)]]
TEXTO_CELULAS = [["AB", "E"], ["BA", "EAB"]]


def _conteudo():
    x0, y0, larg, alt = 100, 600, 150, 40
    partes = ["0.5 w"]

    for i in range(3):                      # linhas horizontais
        y = y0 + i * alt
        partes.append(f"{x0} {y} m {x0 + 2 * larg} {y} l S")
    for j in range(3):                      # linhas verticais
        x = x0 + j * larg
        partes.append(f"{x} {y0} m {x} {y0 + 2 * alt} l S")

    for linha in range(2):
        for coluna in range(2):
            codigos = CELULAS[linha][coluna]
            hexa = "".join(f"{c:04X}" for c in codigos)
            x = x0 + coluna * larg + 10
            y = y0 + (1 - linha) * alt + 14
            partes.append(f"BT /F1 14 Tf {x} {y} Td <{hexa}> Tj ET")

    return "\n".join(partes).encode("ascii")


def montar_pdf(caminho, formato, com_tounicode, nome_fonte="AAAAAA+Teste"):
    """
    Grava um PDF de uma pagina com a tabela 2x2.

    formato: "truetype", "opentype" ou "cff".
    com_tounicode: True -> codigos viram PUA; False -> "(cid:N)".
    """

    if formato == "truetype":
        dados_fonte = bytes_truetype()
        arquivo = "/FontFile2"
        extra = f"/Length1 {len(dados_fonte)}"
        subtipo_cid = "CIDFontType2"
        fluxo_fonte = _fluxo(extra, dados_fonte)
    elif formato == "opentype":
        dados_fonte = bytes_opentype_cff()
        arquivo = "/FontFile3"
        subtipo_cid = "CIDFontType0"
        fluxo_fonte = _fluxo("/Subtype /OpenType", dados_fonte)
    elif formato == "cff":
        dados_fonte = bytes_cff_cru()
        arquivo = "/FontFile3"
        subtipo_cid = "CIDFontType0"
        fluxo_fonte = _fluxo("/Subtype /CIDFontType0C", dados_fonte)
    else:
        raise ValueError(formato)

    conteudo = _conteudo()
    objetos = {}

    objetos[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objetos[2] = b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"
    objetos[3] = (
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>"
    )
    objetos[4] = _fluxo("", conteudo)

    tounicode = " /ToUnicode 8 0 R" if com_tounicode else ""
    objetos[5] = (
        f"<< /Type /Font /Subtype /Type0 /BaseFont /{nome_fonte} "
        f"/Encoding /Identity-H /DescendantFonts [6 0 R]{tounicode} >>"
    ).encode("ascii")

    c2g = " /CIDToGIDMap /Identity" if formato == "truetype" else ""
    objetos[6] = (
        f"<< /Type /Font /Subtype /{subtipo_cid} /BaseFont /{nome_fonte} "
        "/CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) "
        f"/Supplement 0 >> /FontDescriptor 7 0 R /DW 1000{c2g} >>"
    ).encode("ascii")
    objetos[7] = (
        f"<< /Type /FontDescriptor /FontName /{nome_fonte} /Flags 4 "
        "/FontBBox [0 0 1000 800] /ItalicAngle 0 /Ascent 800 "
        f"/Descent -200 /CapHeight 700 /StemV 80 {arquivo} 9 0 R >>"
    ).encode("ascii")
    objetos[8] = _fluxo("", _tounicode()) if com_tounicode else b"<< >>"
    objetos[9] = fluxo_fonte

    saida = bytearray(b"%PDF-1.5\n")
    posicoes = {}
    for numero in sorted(objetos):
        posicoes[numero] = len(saida)
        saida += f"{numero} 0 obj\n".encode("ascii")
        saida += objetos[numero]
        saida += b"\nendobj\n"

    inicio_xref = len(saida)
    saida += f"xref\n0 {len(objetos) + 1}\n".encode("ascii")
    saida += b"0000000000 65535 f \n"
    for numero in sorted(objetos):
        saida += f"{posicoes[numero]:010d} 00000 n \n".encode("ascii")
    saida += (
        f"trailer\n<< /Size {len(objetos) + 1} /Root 1 0 R >>\n"
        f"startxref\n{inicio_xref}\n%%EOF\n"
    ).encode("ascii")

    with open(caminho, "wb") as arquivo_pdf:
        arquivo_pdf.write(saida)

    return caminho
