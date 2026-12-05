"""
biblioteca.py - biblioteca persistente de glifos confirmados.

Cada referencia associa o DESENHO de um glifo (e nao o codigo PUA, que
muda de PDF para PDF) ao texto que ele representa. Assim, uma letra
confirmada uma vez pode ser reconhecida em qualquer PDF futuro cuja
fonte desenhe o mesmo glifo.

So entram aqui mapeamentos CONFIRMADOS:
    - "mapa_inicial": os mapas ja validados em extrair.py;
    - "humano": os confirmados por uma pessoa em confirmar.py.

Nada e gravado automaticamente a partir de sugestoes.
"""

import json
import os
from dataclasses import dataclass
from datetime import date

from glifos import bitmap_para_texto, estilo_da_fonte, texto_para_bitmap

VERSAO = 1

CAMINHO_PADRAO = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "mapas",
    "biblioteca_glifos.json",
)

ORIGENS_VALIDAS = ("mapa_inicial", "humano")


@dataclass
class Referencia:
    """Um glifo confirmado."""

    texto: str
    estilo: str
    assinatura: str
    bitmap: str  # bitmap serializado (ver glifos.bitmap_para_texto)
    origem: str
    fonte: str = ""
    codigo: str = ""
    pdf: str = ""
    data: str = ""

    def bitmap_matriz(self):
        return texto_para_bitmap(self.bitmap)

    def para_dict(self):
        return {
            "texto": self.texto,
            "estilo": self.estilo,
            "assinatura": self.assinatura,
            "bitmap": self.bitmap,
            "origem": self.origem,
            "fonte": self.fonte,
            "codigo": self.codigo,
            "pdf": self.pdf,
            "data": self.data,
        }


class Biblioteca:
    """Conjunto de referencias com busca por assinatura exata."""

    def __init__(self, referencias=None):
        self.referencias = list(referencias or [])

    # -- persistencia -----------------------------------------------------

    @classmethod
    def carregar(cls, caminho=None):
        """Carrega a biblioteca; arquivo inexistente gera biblioteca vazia."""

        caminho = caminho or CAMINHO_PADRAO

        if not os.path.isfile(caminho):
            return cls()

        with open(caminho, encoding="utf-8") as arquivo:
            dados = json.load(arquivo)

        if dados.get("versao") != VERSAO:
            raise ValueError(
                f"Versao de biblioteca nao suportada: {dados.get('versao')}"
            )

        return cls(Referencia(**item) for item in dados["referencias"])

    def salvar(self, caminho=None):
        """Grava a biblioteca de forma ordenada e legivel."""

        caminho = caminho or CAMINHO_PADRAO
        os.makedirs(os.path.dirname(caminho), exist_ok=True)

        ordenadas = sorted(
            self.referencias,
            key=lambda r: (r.estilo, r.texto, r.assinatura),
        )

        dados = {
            "versao": VERSAO,
            "referencias": [r.para_dict() for r in ordenadas],
        }

        # Escreve em arquivo temporario e troca no final, para nunca
        # deixar a biblioteca pela metade se algo falhar.
        temporario = caminho + ".tmp"
        with open(temporario, "w", encoding="utf-8") as arquivo:
            json.dump(dados, arquivo, ensure_ascii=False, indent=1)
        os.replace(temporario, caminho)

    # -- consulta ---------------------------------------------------------

    def __len__(self):
        return len(self.referencias)

    def buscar_exata(self, assinatura):
        """Referencias com exatamente o mesmo desenho."""

        return [r for r in self.referencias if r.assinatura == assinatura]

    # -- inclusao ---------------------------------------------------------

    def adicionar(self, referencia):
        """
        Inclui uma referencia confirmada.

        Retorna "adicionada", "duplicada" ou "conflito". Um conflito
        (mesmo desenho e estilo, texto diferente) nunca sobrescreve a
        referencia existente.
        """

        if referencia.origem not in ORIGENS_VALIDAS:
            raise ValueError(f"Origem invalida: {referencia.origem!r}")

        if not referencia.data:
            referencia.data = date.today().isoformat()

        for existente in self.buscar_exata(referencia.assinatura):
            if existente.estilo != referencia.estilo:
                continue
            if existente.texto == referencia.texto:
                return "duplicada"
            return "conflito"

        self.referencias.append(referencia)
        return "adicionada"


def referencia_de_desenho(
    texto, nome_fonte, desenho, origem, codigo="", pdf=""
):
    """Monta uma Referencia a partir de um DesenhoGlifo."""

    return Referencia(
        texto=texto,
        estilo=estilo_da_fonte(nome_fonte),
        assinatura=desenho.assinatura,
        bitmap=bitmap_para_texto(desenho.bitmap),
        origem=origem,
        fonte=nome_fonte,
        codigo=codigo,
        pdf=pdf,
    )
