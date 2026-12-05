"""
semear.py - cria a biblioteca de glifos a partir dos mapas ja confirmados.

Os mapas de extrair.py (MAPAS_POR_FONTE) foram validados a mao e estao
ligados ao nome exato de cada fonte. Este programa procura, nos PDFs
informados, as fontes com esses nomes, desenha cada glifo mapeado e
grava a referencia na biblioteca (mapas/biblioteca_glifos.json).

E seguro executar de novo: referencias repetidas sao ignoradas.

Uso:
    python semear.py                       (usa todos os PDFs de entrada/)
    python semear.py entrada/arquivo.pdf   (usa apenas o PDF informado)
"""

import glob
import os
import sys

import pdfplumber

from biblioteca import Biblioteca, referencia_de_desenho
from extrair import MAPAS_POR_FONTE
from glifos import carregar_fontes_embutidas, desenhar_glifo, localizar_glifo


def semear_de_pdf(caminho_pdf, biblioteca, mapas=None):
    """
    Adiciona a biblioteca os glifos mapeados que existem no PDF.

    Retorna um dict com contagens: adicionadas, duplicadas, conflitos,
    ignoradas (codigos do mapa que nao existem neste PDF).
    """

    mapas = MAPAS_POR_FONTE if mapas is None else mapas
    contagem = {
        "adicionadas": 0,
        "duplicadas": 0,
        "conflitos": 0,
        "ignoradas": 0,
    }

    nome_pdf = os.path.basename(caminho_pdf)

    with pdfplumber.open(caminho_pdf) as pdf:
        fontes, conflitos_fonte = carregar_fontes_embutidas(pdf)

    for nome_fonte, mapa in mapas.items():
        fonte = fontes.get(nome_fonte)

        if fonte is None or nome_fonte in conflitos_fonte:
            continue

        for codigo, texto in mapa.items():
            nome_glifo, motivo = localizar_glifo(
                fonte, codigo, aceitar_somente_cmap=True
            )

            if motivo:
                contagem["ignoradas"] += 1
                continue

            desenho = desenhar_glifo(fonte.ttf, nome_glifo)

            if desenho.vazio:
                contagem["ignoradas"] += 1
                continue

            referencia = referencia_de_desenho(
                texto=texto,
                nome_fonte=nome_fonte,
                desenho=desenho,
                origem="mapa_inicial",
                codigo=f"U+{ord(codigo):04X}",
                pdf=nome_pdf,
            )

            resultado = biblioteca.adicionar(referencia)
            chave = {
                "adicionada": "adicionadas",
                "duplicada": "duplicadas",
                "conflito": "conflitos",
            }[resultado]
            contagem[chave] += 1

            if resultado == "conflito":
                print(
                    f"   CONFLITO: {nome_fonte} U+{ord(codigo):04X} "
                    f"({texto!r}) tem o mesmo desenho de outra "
                    "referencia com texto diferente."
                )

    return contagem


def main():
    if len(sys.argv) > 1:
        pdfs = sys.argv[1:]
    else:
        pdfs = sorted(glob.glob(os.path.join("entrada", "*.pdf")))

    if not pdfs:
        print("Nenhum PDF encontrado. Informe: python semear.py arquivo.pdf")
        sys.exit(1)

    biblioteca = Biblioteca.carregar()
    antes = len(biblioteca)

    for caminho in pdfs:
        if not os.path.isfile(caminho):
            print(f"Arquivo nao encontrado: {caminho}")
            continue

        contagem = semear_de_pdf(caminho, biblioteca)
        print(
            f"{caminho}: +{contagem['adicionadas']} novas, "
            f"{contagem['duplicadas']} ja existentes, "
            f"{contagem['conflitos']} conflitos"
        )

    biblioteca.salvar()
    print(f"\nBiblioteca: {antes} -> {len(biblioteca)} referencias")


if __name__ == "__main__":
    main()
