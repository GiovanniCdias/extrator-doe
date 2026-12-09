"""
main.py - ponto de entrada do programa.

Nesta etapa (2) ele mostra um resumo das tabelas brutas extraídas e grava
o resultado bruto em saida/NOME_bruto.xlsx, para conferirmos com o PDF.

Tabelas que continuam em outra página (ou coluna) são unidas em uma só
(tabelas.py), com o cabeçalho verdadeiro identificado e sem duplicação.

Caracteres PUA ainda sem mapeamento são identificados pelo desenho do glifo
(identificar.py). Só correspondências idênticas são aplicadas; o restante
vai para a planilha saida/NOME_revisao_glifos.xlsx, para conferência.

Uso:
    python main.py entrada/doe_2026-11-12.pdf
"""

import os
import sys

from exportar import salvar_bruto_xlsx
from extrair import (
    FONTES_DE_SIMBOLOS,
    MAPAS_POR_FONTE,
    contar_paginas,
    extrair_tabelas_brutas,
)
from identificar import analisar_pdf_seguro
from revisao import gravar_revisao
from tabelas import agrupar_tabelas


def main():
    # Valida os argumentos ANTES de tentar abrir qualquer coisa
    if len(sys.argv) < 2:
        print("Uso: python main.py entrada/arquivo.pdf")
        sys.exit(1)

    caminho_pdf = sys.argv[1]

    # Mensagem amigável se o arquivo não existir (evita aquele erro longo)
    if not os.path.isfile(caminho_pdf):
        print(f"Arquivo não encontrado: {caminho_pdf}")
        print("Dica: lembre do prefixo da pasta, ex.: entrada/arquivo.pdf")
        sys.exit(1)

    # Identifica glifos desconhecidos (PUA e CID) ANTES de extrair as tabelas.
    analise = analisar_pdf_seguro(
        caminho_pdf,
        MAPAS_POR_FONTE,
        fontes_ignoradas=FONTES_DE_SIMBOLOS,
    )

    tabelas = extrair_tabelas_brutas(caminho_pdf, analise)
    total_paginas = contar_paginas(caminho_pdf)

    print(f"Arquivo: {caminho_pdf}")
    print(f"Páginas: {total_paginas} | Tabelas encontradas: {len(tabelas)}\n")

    total_linhas = 0
    for t in tabelas:
        n_linhas = len(t.linhas)
        # Colunas da primeira linha (todas deveriam ter o mesmo número)
        n_colunas = len(t.linhas[0]) if t.linhas else 0
        total_linhas += n_linhas

        # Arredonda as coordenadas só para ficar legível na tela
        x0, topo, x1, base = (round(v) for v in t.bbox)

        print(f"Página {t.pagina} | tabela {t.indice}")
        print(f"   linhas: {n_linhas} | colunas: {n_colunas}")
        print(f"   posição (x0, topo, x1, base): ({x0}, {topo}, {x1}, {base})")
        # repr() mostra os \n dentro das células, importante para depurar
        print(f"   primeira linha: {t.linhas[0]!r}")
        print(f"   última linha:   {t.linhas[-1]!r}")

        # NOVO: sinaliza quando o texto do PDF não é confiável
        if t.texto_confiavel:
            print("   texto: OK (legível)")
        else:
            for aviso in t.avisos:
                print(f"   ATENÇÃO: {aviso}")
        print()

    # NOVO: páginas sem nenhuma tabela são avisadas, nunca ignoradas em silêncio
    paginas_com_tabela = {t.pagina for t in tabelas}
    sem_tabela = [p for p in range(1, total_paginas + 1) if p not in paginas_com_tabela]
    if sem_tabela:
        print(f"Páginas SEM tabela detectada: {sem_tabela}")

    print(f"Total de linhas (cabeçalhos incluídos): {total_linhas}")

    # Une os pedaços de tabelas que continuam em outra página/coluna.
    logicas = agrupar_tabelas(tabelas)
    imprimir_resumo_tabelas(logicas, total_linhas)

    # Grava o resultado na pasta "saida"
    caminho_xlsx = salvar_bruto_xlsx(tabelas, caminho_pdf, logicas)
    print(f"\nArquivo gerado: {caminho_xlsx}")

    imprimir_resumo_glifos(analise, caminho_pdf)


def imprimir_resumo_tabelas(logicas, total_linhas_extraidas):
    """Mostra como os pedaços foram unidos em tabelas (e o que mudou)."""

    print(f"\nTabelas após unir continuações: {len(logicas)}")

    total_gravadas = 0
    for t in logicas:
        total_gravadas += len(t.linhas)
        cabecalho = "sim" if t.tem_cabecalho else "NÃO identificado"
        print(
            f"   {t.nome_aba}: páginas {t.paginas} | "
            f"linhas: {len(t.linhas)} | cabeçalho: {cabecalho}"
        )
        for nota in t.observacoes:
            print(f"      - {nota}")

    removidos = sum(t.cabecalhos_repetidos_removidos for t in logicas)
    print(
        f"Linhas gravadas no Excel: {total_gravadas} "
        f"(extraídas {total_linhas_extraidas} - cabeçalhos repetidos "
        f"removidos {removidos})"
    )
    if total_gravadas + removidos != total_linhas_extraidas:
        print("ATENÇÃO: a contagem de linhas não fecha. Verifique.")


def imprimir_resumo_glifos(analise, caminho_pdf):
    """Resume a identificação automática de glifos desconhecidos e grava a revisão."""

    if analise.erro:
        print(
            "\nATENÇÃO: a identificação automática de glifos falhou "
            f"({analise.erro}). O texto original foi preservado."
        )
        return

    if not analise.resultados:
        return

    print(f"\nGlifos desconhecidos sem mapeamento fixo: {len(analise.resultados)}")
    print(
        "   aplicados automaticamente (desenho idêntico): "
        f"{len(analise.confiaveis)}"
    )
    print(
        "   para conferência (nada foi aplicado):         "
        f"{len(analise.para_conferencia)}"
    )
    print(
        "   não identificados (caractere original mantido): "
        f"{len(analise.nao_identificados)}"
    )

    for r in analise.pendentes:
        sugestao = (
            f" | sugestão: {r.candidatos[0].texto!r} "
            f"({r.candidatos[0].pontuacao:.0%})"
            if r.candidatos else ""
        )
        contexto = f" | ex.: {r.contextos[0]}" if r.contextos else ""
        print(
            f"   - {r.fonte} {r.codigo_unicode} "
            f"({r.ocorrencias}x){sugestao}{contexto}"
        )

    arquivos = gravar_revisao(analise, caminho_pdf)
    if arquivos:
        print(f"\nPlanilha de revisão de glifos: {arquivos[0]}")
        print(
            "Confirme os glifos pendentes e execute: "
            "python confirmar.py <planilha acima>"
        )


if __name__ == "__main__":
    main()
