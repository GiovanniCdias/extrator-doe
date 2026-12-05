"""
confirmar.py - incorpora a biblioteca os glifos confirmados por uma pessoa.

Le a planilha de revisao (saida/NOME_revisao_glifos.xlsx) preenchida
na aba CONFERENCIA e grava cada glifo confirmado na biblioteca
(mapas/biblioteca_glifos.json), para que seja reconhecido
automaticamente em PDFs futuros.

Somente linhas preenchidas sao consideradas. Nada e inferido:
    - "S" em ACEITAR SUGESTAO 1  -> confirma a sugestao 1;
    - texto em TEXTO CONFIRMADO  -> confirma esse texto (tem prioridade).

Um glifo que conflita com uma referencia existente (mesmo desenho e
estilo, texto diferente) NAO sobrescreve nada: e apenas informado.

Uso:
    python confirmar.py saida/2026.01.22.DOE_revisao_glifos.xlsx
"""

import os
import sys
import unicodedata

from biblioteca import Biblioteca, Referencia
from revisao import ler_decisoes, ler_dados_json

TAMANHO_MAXIMO_TEXTO = 3  # permite ligaduras como "fi" e "ffi"


def validar_texto(texto):
    """Retorna None se o texto for aceitavel, ou a mensagem do problema."""

    if not texto:
        return "texto vazio"

    if len(texto) > TAMANHO_MAXIMO_TEXTO:
        return (
            f"texto com mais de {TAMANHO_MAXIMO_TEXTO} caracteres: {texto!r}"
        )

    for letra in texto:
        categoria = unicodedata.category(letra)
        if categoria.startswith("C") or categoria.startswith("Z"):
            return f"texto com espaco ou caractere de controle: {texto!r}"

    return None


def confirmar_decisoes(decisoes, glifos, nome_pdf, biblioteca):
    """
    Aplica as decisoes a biblioteca (em memoria).

    Retorna dict com listas: adicionadas, duplicadas, conflitos, erros.
    Cada item e uma frase pronta para exibir.
    """

    resumo = {"adicionadas": [], "duplicadas": [], "conflitos": [], "erros": []}

    for decisao in decisoes:
        glifo = glifos.get(decisao["id"])

        if glifo is None:
            resumo["erros"].append(
                f"{decisao['id']}: nao existe no arquivo de dados."
            )
            continue

        if (
            decisao["aceitar_bruto"]
            and not decisao["aceitar_sugestao"]
            and not decisao["texto"]
        ):
            resumo["erros"].append(
                f"{decisao['id']}: valor {decisao['aceitar_bruto']!r} em "
                "ACEITAR SUGESTAO 1 nao reconhecido (use S ou deixe em "
                "branco). Linha ignorada."
            )
            continue

        texto = decisao["texto"]

        if texto is None and decisao["aceitar_sugestao"]:
            if not glifo["candidatos"]:
                resumo["erros"].append(
                    f"{decisao['id']}: nao ha sugestao para aceitar; "
                    "digite o texto em TEXTO CONFIRMADO."
                )
                continue
            texto = glifo["candidatos"][0]["texto"]

        problema = validar_texto(texto)
        if problema:
            resumo["erros"].append(f"{decisao['id']}: {problema}.")
            continue

        if not glifo["assinatura"] or not glifo["bitmap"]:
            resumo["erros"].append(
                f"{decisao['id']}: glifo sem desenho registrado "
                f"({glifo['motivo']})."
            )
            continue

        referencia = Referencia(
            texto=texto,
            estilo=glifo["estilo"],
            assinatura=glifo["assinatura"],
            bitmap=glifo["bitmap"],
            origem="humano",
            fonte=glifo["fonte"],
            codigo=glifo["codigo"],
            pdf=nome_pdf,
        )

        resultado = biblioteca.adicionar(referencia)
        descricao = f"{decisao['id']} -> {texto!r}"

        if resultado == "adicionada":
            resumo["adicionadas"].append(descricao)
        elif resultado == "duplicada":
            resumo["duplicadas"].append(descricao)
        else:
            resumo["conflitos"].append(
                f"{descricao}: ja existe referencia com o mesmo desenho "
                "e texto diferente. Nada foi alterado."
            )

    return resumo


def main():
    if len(sys.argv) != 2:
        print("Uso: python confirmar.py saida/NOME_revisao_glifos.xlsx")
        sys.exit(1)

    caminho_xlsx = sys.argv[1]

    if not os.path.isfile(caminho_xlsx):
        print(f"Arquivo nao encontrado: {caminho_xlsx}")
        sys.exit(1)

    try:
        dados, glifos = ler_dados_json(caminho_xlsx)
        decisoes = ler_decisoes(caminho_xlsx)
    except (FileNotFoundError, ValueError) as erro:
        print(f"Erro: {erro}")
        sys.exit(1)

    if not decisoes:
        print(
            "Nenhuma linha preenchida na aba CONFERENCIA. "
            "Nada foi alterado."
        )
        return

    biblioteca = Biblioteca.carregar()
    antes = len(biblioteca)

    resumo = confirmar_decisoes(decisoes, glifos, dados["pdf"], biblioteca)

    for titulo, chave in (
        ("Adicionadas", "adicionadas"),
        ("Ja existentes", "duplicadas"),
        ("CONFLITOS", "conflitos"),
        ("ERROS", "erros"),
    ):
        if resumo[chave]:
            print(f"{titulo}:")
            for linha in resumo[chave]:
                print(f"   {linha}")

    if resumo["adicionadas"]:
        biblioteca.salvar()
        print(f"\nBiblioteca: {antes} -> {len(biblioteca)} referencias")
        print(
            "Execute main.py novamente no PDF para aplicar os glifos "
            "confirmados."
        )
    else:
        print("\nNenhuma referencia nova. Biblioteca mantida.")


if __name__ == "__main__":
    main()
