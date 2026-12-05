"""
revisao.py - relatorio de conferencia dos glifos e leitura das decisoes.

Gera dois arquivos em saida/ para cada PDF que tenha glifos PUA a conferir
(sugestoes ou nao identificados):

    NOME_revisao_glifos.xlsx   planilha para a pessoa conferir. A aba
                               CONFERENCIA lista o que NAO foi aplicado
                               (sugestoes e nao identificados). A aba
                               APLICADOS_AUTOMATICAMENTE lista o que foi
                               aplicado por desenho identico, para auditoria.
    NOME_revisao_glifos.json   dados completos (desenho do glifo etc.),
                               lidos por confirmar.py. Nao precisa ser aberto.

A pessoa preenche a planilha e executa confirmar.py. Nada daqui altera
a biblioteca sozinho.
"""

import io
import json
import os
from datetime import datetime

from openpyxl import Workbook, load_workbook
from openpyxl.drawing.image import Image as ImagemExcel
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from glifos import bitmap_para_imagem, bitmap_para_texto
from identificar import CONFERENCIA, CONFIAVEL, NAO_IDENTIFICADO
from normalizar import normalizar_texto

PASTA_SAIDA = "saida"
VERSAO_REVISAO = 1

ROTULO_STATUS = {
    CONFIAVEL: "APLICADO AUTOMATICAMENTE",
    CONFERENCIA: "CONFERIR",
    NAO_IDENTIFICADO: "NAO IDENTIFICADO",
}

COLUNA_ACEITAR = "ACEITAR SUGESTAO 1 (S)"
COLUNA_TEXTO = "TEXTO CONFIRMADO"
COLUNA_ID = "ID"

ALTURA_LINHA_PONTOS = 78


def _caminhos(caminho_pdf, pasta_saida):
    nome_base = normalizar_texto(
        os.path.splitext(os.path.basename(caminho_pdf))[0]
    )
    base = os.path.join(pasta_saida, f"{nome_base}_revisao_glifos")
    return base + ".xlsx", base + ".json"


def _dados_json(analise, caminho_pdf):
    glifos = []

    for r in analise.resultados:
        glifos.append({
            "id": r.id,
            "fonte": r.fonte,
            "codigo": r.codigo_unicode,
            "ocorrencias": r.ocorrencias,
            "paginas": r.paginas,
            "status": r.status,
            "texto": r.texto,
            "motivo": r.motivo,
            "estilo": r.estilo,
            "nome_glifo": r.nome_glifo,
            "assinatura": r.assinatura,
            "bitmap": (
                bitmap_para_texto(r.bitmap) if r.bitmap is not None else ""
            ),
            "candidatos": [
                {
                    "texto": c.texto,
                    "pontuacao": c.pontuacao,
                    "tipo": c.tipo,
                    "estilo": c.estilo,
                    "origem": c.origem,
                }
                for c in r.candidatos
            ],
            "contextos": r.contextos,
        })

    return {
        "versao": VERSAO_REVISAO,
        "pdf": os.path.basename(caminho_pdf),
        "gerado_em": datetime.now().isoformat(timespec="seconds"),
        "glifos": glifos,
    }


def _inserir_imagem(aba, bitmap, linha, coluna):
    if bitmap is None:
        return
    buffer = io.BytesIO()
    bitmap_para_imagem(bitmap).save(buffer, format="PNG")
    buffer.seek(0)
    imagem = ImagemExcel(buffer)
    aba.add_image(imagem, f"{get_column_letter(coluna)}{linha}")
    aba.row_dimensions[linha].height = ALTURA_LINHA_PONTOS


def _cabecalho(aba, titulos):
    aba.append(titulos)
    for celula in aba[1]:
        celula.font = Font(bold=True, color="FFFFFF")
        celula.fill = PatternFill("solid", fgColor="1F4E78")
        celula.alignment = Alignment(
            horizontal="center", vertical="center", wrap_text=True
        )
    aba.freeze_panes = "A2"


def _aba_instrucoes(wb):
    aba = wb.active
    aba.title = "COMO USAR"
    linhas = [
        "COMO CONFERIR OS GLIFOS",
        "",
        "1. Abra a aba CONFERENCIA. Cada linha e um glifo (letra) do PDF "
        "que NAO foi aplicado automaticamente.",
        "2. Olhe a coluna GLIFO (desenho) e o CONTEXTO, onde [?] marca "
        "a letra desconhecida dentro da palavra.",
        "3. Se a SUGESTAO 1 estiver correta, digite S em "
        f"\"{COLUNA_ACEITAR}\".",
        f"4. Se for outra letra, digite-a em \"{COLUNA_TEXTO}\" "
        "(com acento, exatamente como deve sair; ex.: É).",
        "5. Deixe em branco o que voce nao tem certeza. Linhas em branco "
        "nao sao alteradas.",
        "6. Salve a planilha e execute:  python confirmar.py "
        "saida/NOME_revisao_glifos.xlsx",
        "7. Execute main.py de novo no PDF: os glifos confirmados passam "
        "a ser reconhecidos automaticamente, tambem em PDFs futuros.",
        "",
        "Enquanto nao houver confirmacao, o caractere original do PDF "
        "e mantido no texto (nada e adivinhado).",
    ]
    for linha in linhas:
        aba.append([linha])
    aba["A1"].font = Font(bold=True, size=13)
    aba.column_dimensions["A"].width = 120
    for linha in aba.iter_rows(min_row=2):
        linha[0].alignment = Alignment(wrap_text=True, vertical="top")


def _aba_conferencia(wb, pendentes):
    aba = wb.create_sheet("CONFERENCIA")
    _cabecalho(aba, [
        COLUNA_ID, "GLIFO", "FONTE", "CODIGO", "ESTILO", "OCORRENCIAS",
        "PAGINAS", "SITUACAO", "MOTIVO",
        "SUGESTAO 1", "SEMELHANCA 1", "SUGESTAO 2", "SEMELHANCA 2",
        "SUGESTAO 3", "SEMELHANCA 3", "CONTEXTO",
        COLUNA_ACEITAR, COLUNA_TEXTO,
    ])

    entrada = PatternFill("solid", fgColor="FFF2CC")

    for numero, r in enumerate(pendentes, start=2):
        candidatos = list(r.candidatos) + [None] * 3
        linha = [
            r.id, "", r.fonte, r.codigo_unicode, r.estilo, r.ocorrencias,
            ", ".join(str(p) for p in r.paginas),
            ROTULO_STATUS[r.status], r.motivo,
        ]
        for c in candidatos[:3]:
            linha += [c.texto, c.pontuacao] if c else ["", ""]
        linha += [" | ".join(r.contextos), "", ""]
        aba.append(linha)

        _inserir_imagem(aba, r.bitmap, numero, 2)

        for coluna in (17, 18):
            celula = aba.cell(row=numero, column=coluna)
            celula.fill = entrada
            celula.number_format = "@"  # texto: o Excel nao reinterpreta

        for celula in aba[numero]:
            celula.alignment = Alignment(vertical="center", wrap_text=True)

    larguras = {
        1: 30, 2: 17, 3: 30, 4: 10, 5: 10, 6: 12, 7: 10, 8: 18, 9: 42,
        10: 12, 11: 12, 12: 12, 13: 12, 14: 12, 15: 12, 16: 50,
        17: 18, 18: 18,
    }
    for coluna, largura in larguras.items():
        aba.column_dimensions[get_column_letter(coluna)].width = largura


def _aba_aplicados(wb, confiaveis):
    aba = wb.create_sheet("APLICADOS_AUTOMATICAMENTE")
    _cabecalho(aba, [
        COLUNA_ID, "GLIFO", "FONTE", "CODIGO", "TEXTO APLICADO",
        "OCORRENCIAS", "EVIDENCIA", "ORIGEM DA REFERENCIA",
    ])

    for numero, r in enumerate(confiaveis, start=2):
        origem = r.candidatos[0].origem if r.candidatos else ""
        aba.append([
            r.id, "", r.fonte, r.codigo_unicode, r.texto,
            r.ocorrencias, r.motivo, origem,
        ])
        _inserir_imagem(aba, r.bitmap, numero, 2)
        for celula in aba[numero]:
            celula.alignment = Alignment(vertical="center", wrap_text=True)

    for coluna, largura in {
        1: 30, 2: 17, 3: 30, 4: 10, 5: 14, 6: 12, 7: 36, 8: 22,
    }.items():
        aba.column_dimensions[get_column_letter(coluna)].width = largura


def _guardar_planilha_preenchida(caminho_xlsx):
    """
    Se a planilha existente ja tem decisoes preenchidas, renomeia-a antes
    de ser substituida, para que o trabalho de conferencia nunca se perca.
    """

    if not os.path.isfile(caminho_xlsx):
        return None

    try:
        preenchida = bool(ler_decisoes(caminho_xlsx))
    except Exception:
        # Planilha ilegivel (ex.: aberta/corrompida): guarda por seguranca.
        preenchida = True

    if not preenchida:
        return None

    carimbo = datetime.now().strftime("%Y%m%d-%H%M%S")
    base, extensao = os.path.splitext(caminho_xlsx)
    copia = f"{base}_preenchida_{carimbo}{extensao}"
    os.replace(caminho_xlsx, copia)
    return copia


def gravar_revisao(analise, caminho_pdf, pasta_saida=PASTA_SAIDA):
    """
    Grava a planilha e o JSON de revisao.

    Retorna (caminho_xlsx, caminho_json), ou None quando nao ha nada a
    conferir (nenhum glifo PUA desconhecido, ou todos ja aplicados por
    desenho identico). Assim PDFs totalmente resolvidos nao geram
    arquivos novos.
    """

    if not analise.pendentes:
        return None

    os.makedirs(pasta_saida, exist_ok=True)
    caminho_xlsx, caminho_json = _caminhos(caminho_pdf, pasta_saida)

    _guardar_planilha_preenchida(caminho_xlsx)

    with open(caminho_json, "w", encoding="utf-8") as arquivo:
        json.dump(
            _dados_json(analise, caminho_pdf),
            arquivo, ensure_ascii=False, indent=1,
        )

    wb = Workbook()
    _aba_instrucoes(wb)
    _aba_conferencia(wb, analise.pendentes)
    _aba_aplicados(wb, analise.confiaveis)
    wb.save(caminho_xlsx)

    return caminho_xlsx, caminho_json


# --------------------------------------------------------------------------
# Leitura das decisoes
# --------------------------------------------------------------------------

def caminho_json_da_planilha(caminho_xlsx):
    return os.path.splitext(caminho_xlsx)[0] + ".json"


def ler_dados_json(caminho_xlsx):
    """Le o JSON que acompanha a planilha e devolve dict id -> glifo."""

    caminho = caminho_json_da_planilha(caminho_xlsx)

    if not os.path.isfile(caminho):
        raise FileNotFoundError(
            f"Arquivo de dados nao encontrado: {caminho}. "
            "Ele deve estar na mesma pasta da planilha."
        )

    with open(caminho, encoding="utf-8") as arquivo:
        dados = json.load(arquivo)

    if dados.get("versao") != VERSAO_REVISAO:
        raise ValueError(
            f"Versao de revisao nao suportada: {dados.get('versao')}"
        )

    return dados, {g["id"]: g for g in dados["glifos"]}


def ler_decisoes(caminho_xlsx):
    """
    Le a aba CONFERENCIA e devolve a lista de decisoes preenchidas:
    [{"id", "aceitar_sugestao" (bool), "texto" (str ou None)}].

    Linhas sem nada preenchido sao ignoradas.
    """

    wb = load_workbook(caminho_xlsx, data_only=True)

    if "CONFERENCIA" not in wb.sheetnames:
        raise ValueError("A planilha nao tem a aba CONFERENCIA.")

    aba = wb["CONFERENCIA"]
    cabecalho = [c.value for c in aba[1]]

    for obrigatoria in (COLUNA_ID, COLUNA_ACEITAR, COLUNA_TEXTO):
        if obrigatoria not in cabecalho:
            raise ValueError(
                f"Coluna {obrigatoria!r} nao encontrada na aba CONFERENCIA."
            )

    i_id = cabecalho.index(COLUNA_ID)
    i_aceitar = cabecalho.index(COLUNA_ACEITAR)
    i_texto = cabecalho.index(COLUNA_TEXTO)

    decisoes = []

    for linha in aba.iter_rows(min_row=2, values_only=True):
        identificador = linha[i_id]
        aceitar = linha[i_aceitar]
        texto = linha[i_texto]

        aceitar = str(aceitar).strip().upper() if aceitar is not None else ""
        texto = str(texto).strip() if texto is not None else ""

        if not identificador or (not aceitar and not texto):
            continue

        decisoes.append({
            "id": str(identificador),
            "aceitar_sugestao": aceitar in ("S", "SIM"),
            "aceitar_bruto": aceitar,
            "texto": texto or None,
        })

    return decisoes
