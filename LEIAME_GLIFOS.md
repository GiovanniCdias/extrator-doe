# Identificação automática de glifos PUA

Quando um PDF do Diário Oficial traz uma fonte nova, os códigos PUA
(`\ue01b`, `\ue05a`...) deixam de bater com os mapas fixos de `extrair.py`.
Os códigos mudam de PDF para PDF; **o desenho do glifo não muda**. Por isso
o programa compara desenhos, não códigos.

## Uso normal

```
python main.py entrada/2026.01.22.DOE.pdf
```

O `main.py` agora também:

1. detecta os pares (fonte, código PUA) sem mapeamento;
2. extrai o desenho de cada glifo da fonte embutida no PDF;
3. compara com a biblioteca de glifos confirmados (`mapas/biblioteca_glifos.json`);
4. classifica cada glifo:

| Situação | Critério | O que acontece |
|---|---|---|
| **Aplicado automaticamente** | desenho **idêntico** a um único texto confirmado, mesmo estilo (regular/negrito), sem contradição | texto corrigido |
| **Conferir** | desenho parecido (≥ 85%), ambíguo ou só idêntico em outro estilo | **nada aplicado**; vai para a planilha |
| **Não identificado** | nenhum glifo confirmado parecido | **nada aplicado**; vai para a planilha |

Semelhança visual **nunca** é aplicada sozinha. Sem identificação confiável,
o caractere original do PDF é mantido no texto.

## Conferindo o que sobrou

Se houver pendências, é criada `saida/NOME_revisao_glifos.xlsx` (e um `.json`
de apoio, que não precisa ser aberto):

1. Abra a aba **CONFERENCIA**. Veja o desenho do glifo e o **CONTEXTO**
   (`F[?]RIAS` = a letra desconhecida dentro da palavra).
2. Sugestão 1 correta? Digite `S` em **ACEITAR SUGESTAO 1 (S)**.
   Outra letra? Digite-a em **TEXTO CONFIRMADO** (ex.: `É`). Em dúvida: deixe em branco.
3. Salve e execute:

```
python confirmar.py saida/NOME_revisao_glifos.xlsx
```

4. Rode `main.py` de novo. O glifo confirmado passa a ser reconhecido
   automaticamente, **inclusive em PDFs futuros**.

Se você rodar `main.py` antes de confirmar, a planilha preenchida é guardada
como `..._preenchida_AAAAMMDD-HHMMSS.xlsx` (nada se perde).

## Arquivos novos

| Arquivo | Função |
|---|---|
| `glifos.py` | lê fontes embutidas (TrueType, OpenType, CFF); localiza o glifo de cada código PUA ou `(cid:N)`; assinatura e bitmap |
| `biblioteca.py` | biblioteca persistente de glifos confirmados |
| `identificar.py` | detecção, comparação e classificação |
| `revisao.py` | planilha de conferência e leitura das decisões |
| `confirmar.py` | incorpora glifos confirmados à biblioteca |
| `semear.py` | (re)cria a biblioteca a partir dos mapas fixos de `extrair.py` |
| `testes/` | testes automatizados e baseline dos PDFs já validados |

`extrair.py` e `main.py` foram alterados com mudanças mínimas; os mapas fixos
continuam com prioridade.

## Testes

```
python -m unittest discover -s testes -v
```

## Fontes e códigos suportados

- Fontes compostas (Type0/CID) com programa embutido em **TrueType**
  (`FontFile2`), **OpenType** (com contornos CFF ou TrueType) ou **CFF cru**
  (`FontFile3`).
- Códigos PUA (`\ue01b`...) **e** códigos `(cid:N)`. Estes últimos aparecem
  quando a fonte não tem ToUnicode. Na planilha de revisão o código aparece
  como `CID:N` e o contexto mostra `[?]` como nos demais. O tratamento é o
  mesmo: só desenho idêntico a um glifo confirmado é aplicado sozinho.

## Limites conhecidos

- Fontes Type1 (`FontFile`), Type3, CFF2 e fontes simples (não Type0)
  continuam como "não identificado", e o texto original é preservado.
- O desenho de uma mesma letra costuma ser diferente em TrueType e em CFF
  (curvas quadráticas x cúbicas). Por isso, uma fonte CFF nova normalmente
  vai para conferência até ser confirmada **uma vez**; depois disso é
  reconhecida automaticamente.
- `(cid:N)` é lido como CID da fonte composta. Em fonte simples, `N` seria
  código de caractere, não CID, e por isso esses casos não são tentados.
- O caminho de CFF com charset CID (CID-keyed) é coberto por teste com
  objeto simulado, não por um PDF real. Se aparecer um PDF assim,
  confira os resultados na planilha.
- Se uma fonte nova tiver estilo diferente de regular/negrito, o glifo vai
  para conferência até ser confirmado uma vez nesse estilo.
