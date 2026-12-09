# Extrator DOE

![Python](https://img.shields.io/badge/Python-3.14-blue?logo=python)
![Status](https://img.shields.io/badge/Status-Em%20desenvolvimento-yellow)
![PDF](https://img.shields.io/badge/Entrada-PDF-red)
![Excel](https://img.shields.io/badge/Sa%C3%ADda-Excel-green?logo=microsoftexcel)

![Demonstração do resultado da extração](./imagens/exemplo-excel.png)

> *Demonstração do resultado da extração de dados de um documento público.*

O **Extrator DOE** é um projeto desenvolvido em Python para extrair tabelas de arquivos PDF do Diário Oficial e organizar as informações em planilhas Excel. O sistema realiza a identificação de caracteres especiais, reconstrução de tabelas, agrupamento de informações que continuam em outras páginas e normalização dos textos, facilitando a conferência e organização dos dados extraídos.

## 🚀 Ajustes e melhorias futuras

O projeto ainda está em evolução e as próximas atualizações serão voltadas para as seguintes melhorias:

- [ ] **Identificação automática das páginas relevantes:** permitir que o sistema localize automaticamente todas as páginas que contêm uma tabela escolhida, sem exigir que o usuário selecione manualmente cada página do PDF.
- [ ] **Aprimoramento da identificação de tabelas:** melhorar o reconhecimento de diferentes formatos e estruturas de tabelas presentes no Diário Oficial, reduzindo a necessidade de ajustes manuais e aumentando a precisão da extração.

## ⚙️ Etapas do processamento

### 1. Recebimento e validação do PDF

O processamento começa pelo arquivo `main.py`, responsável por receber o caminho do PDF informado pelo usuário. Antes de iniciar a extração, o programa verifica se o arquivo existe e se o caminho informado corresponde a um arquivo válido.

### 2. Identificação de caracteres especiais

O módulo `identificar.py` analisa os caracteres especiais presentes no documento: os da Área de Uso Privado do Unicode (PUA) e os códigos `(cid:N)`, que aparecem quando a fonte não informa o texto de cada letra. Funciona com fontes embutidas TrueType, OpenType e CFF. Como alguns PDFs utilizam fontes incorporadas que representam letras por códigos especiais, o texto extraído pode apresentar caracteres diferentes dos esperados.

Para resolver esse problema, o sistema utiliza os módulos `glifos.py` e `biblioteca.py`, que permitem analisar os desenhos dos caracteres e compará-los com referências já confirmadas. As correspondências são classificadas em três situações:

- **Confiáveis:** possuem desenho idêntico a uma referência conhecida e podem ser aplicadas automaticamente.
- **Para conferência:** apresentam possíveis correspondências, mas precisam de validação humana.
- **Não identificadas:** não possuem correspondência segura, portanto o caractere original é preservado.

### 3. Extração e reconstrução das tabelas

O módulo `extrair.py` utiliza a biblioteca `pdfplumber` para localizar e extrair as tabelas presentes no PDF. Durante essa etapa, o programa realiza a correção dos caracteres conhecidos, reconstrói os espaços entre os caracteres com base em suas posições e preserva a organização das linhas e células. Também registra informações sobre a posição das tabelas e a formatação das linhas, utilizadas posteriormente para identificar continuações.

### 4. Agrupamento de tabelas e identificação de cabeçalhos

O módulo `tabelas.py` é responsável por reunir os trechos de tabelas que continuam em outras páginas ou colunas do documento. O sistema analisa características como:

- Ordem de leitura das tabelas;
- Posição dos trechos nas páginas;
- Quantidade e posição das colunas;
- Continuidade entre páginas;
- Formatação e conteúdo dos cabeçalhos.

Com essas informações, o programa identifica quando um trecho pertence à continuação de uma tabela anterior. O cabeçalho verdadeiro é mantido apenas uma vez. Cabeçalhos repetidos são removidos, enquanto os registros são preservados e organizados na ordem original.

### 5. Normalização dos textos

O módulo `normalizar.py` realiza a padronização das informações extraídas. Essa etapa inclui:

- Conversão dos textos para letras maiúsculas;
- Remoção de acentos;
- Tratamento de quebras de linha;
- Remoção de espaços desnecessários.

A normalização facilita a leitura e mantém um padrão entre os dados exportados.

### 6. Exportação para Excel

O módulo `exportar.py` utiliza a biblioteca `openpyxl` para gerar a planilha Excel. O arquivo gerado possui uma aba `RESUMO`, com informações sobre as tabelas encontradas, e abas individuais para cada tabela lógica identificada. A exportação também realiza:

- Ajuste automático da largura das colunas;
- Formatação dos cabeçalhos identificados;
- Alinhamento e quebra de texto nas células;
- Organização dos registros;
- Identificação das páginas de origem das tabelas.

O resultado é salvo na pasta `saida`, com o sufixo `_bruto.xlsx`.

### 7. Revisão e confirmação de caracteres

Quando o sistema encontra caracteres que não podem ser identificados com segurança, os módulos `revisao.py` e `confirmar.py` entram em ação. O programa gera arquivos auxiliares para conferência, incluindo uma planilha Excel com os caracteres pendentes e suas possíveis correspondências.

Após a análise humana, as decisões podem ser registradas na biblioteca de glifos confirmados. Dessa forma, caracteres já identificados podem ser reconhecidos automaticamente em processamentos futuros, reduzindo a necessidade de novas correções manuais.

## 📂 Organização dos arquivos

| Arquivo | Responsabilidade |
| :--- | :--- |
| `main.py` | Ponto de entrada e coordenação do processamento. |
| `extrair.py` | Extração e reconstrução das tabelas. |
| `identificar.py` | Identificação e classificação de caracteres especiais. |
| `glifos.py` | Leitura de fontes incorporadas e análise dos desenhos dos caracteres. |
| `biblioteca.py` | Gerenciamento das referências de caracteres confirmados. |
| `tabelas.py` | Agrupamento de tabelas e identificação de continuações. |
| `normalizar.py` | Padronização dos textos extraídos. |
| `exportar.py` | Geração e formatação das planilhas Excel. |
| `revisao.py` | Criação das planilhas de conferência. |
| `confirmar.py` | Registro das confirmações de caracteres. |
| `semear.py` | Inicialização ou reconstrução da biblioteca de glifos. |
| `mapas/biblioteca_glifos.json` | Armazenamento das referências de caracteres confirmados. |

## 💻 Pré-requisitos

Antes de começar, verifique se você possui:

- Python instalado;
- Sistema operacional Windows, Linux ou macOS;
- Conhecimentos básicos de utilização do terminal.

### Bibliotecas utilizadas

- `pdfplumber`
- `openpyxl`
- `fonttools`
- `numpy`
- `Pillow`

## 🚀 Instalando o Extrator DOE

Para instalar o Extrator DOE no **Windows** (ou outro sistema operacional compatível), siga estas etapas:

1. Clone o repositório:
```bash
git clone https://github.com/GiovanniCdias/extrator-doe.git
```

2. Entre na pasta do projeto:
```bash
cd extrator-doe
```

3. Instale as dependências:
```powershell
python -m pip install pdfplumber openpyxl fonttools numpy Pillow
```

## ☕ Usando o Extrator DOE

A seleção das páginas relevantes do Diário Oficial é realizada manualmente pelo usuário, que deve salvar as páginas selecionadas em um arquivo PDF.

Para executar o programa, coloque o documento na pasta `entrada`, abra o terminal na pasta principal do projeto e execute o comando:

```bash
python main.py entrada/nome_do_arquivo.pdf
```

Após o processamento, o programa apresentará um resumo das tabelas encontradas e gerará a planilha Excel na pasta `saida`. Caso existam caracteres que precisam de conferência, também serão gerados arquivos auxiliares para revisão.

### 🧪 Executando os testes

O projeto possui testes automatizados para verificar funcionalidades de identificação de caracteres (inclusive fontes CFF e códigos `(cid:N)`, com PDFs sintéticos gerados pelos próprios testes) e agrupamento de tabelas. Para executá-los, utilize:

```bash
python -m unittest discover -s testes -v
```

> **Observação:** Os dados extraídos devem ser conferidos com o documento PDF original antes de sua utilização definitiva. O sistema preserva caracteres não identificados com segurança, evitando substituições baseadas apenas em suposições.