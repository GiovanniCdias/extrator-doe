
"""
normalizar.py - padronização do texto extraído.

Converte textos para MAIÚSCULAS, remove acentos
e trata quebras de linha.
"""

import re
import unicodedata


def normalizar_texto(valor):
    """Normaliza textos sem alterar valores que não sejam strings."""

    if not isinstance(valor, str):
        return valor

    # Remove acentos.
    texto = unicodedata.normalize("NFD", valor)

    texto = "".join(
        caractere
        for caractere in texto
        if unicodedata.category(caractere) != "Mn"
    )

    # Junta palavras separadas por hífen no final da linha.
    # Exemplo: MATRI-\nCULA -> MATRICULA
    texto = re.sub(r"-\s*\r?\n\s*", "", texto)

    # Substitui quebras de linha e tabulações por espaços.
    texto = re.sub(r"[\r\n\t]+", " ", texto)

    # Remove espaços duplicados.
    texto = re.sub(r"\s+", " ", texto).strip()

    # Converte para maiúsculas.
    return texto.upper()
