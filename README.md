# Radar dos Técnicos

Dashboard para comparar técnicos do futebol brasileiro por resultados em contexto.
Site: https://fredericosampaiobarros-cpu.github.io/radar-dos-tecnicos/

**O que o site é:** um índice de *resultados acima ou abaixo do esperado* (Score Radar),
com identidade de técnicos auditada, mata-matas e títulos com fonte.
**O que ainda não é:** uma avaliação completa do trabalho do técnico. Elenco, finanças,
estilo de jogo e desenvolvimento de atletas não têm dados auditados.

## Como o repositório está organizado

| Pasta / arquivo | Para que serve |
|---|---|
| `index.html` | O site publicado. É gerado automaticamente — não edite à mão. |
| `site/template.html` | Aparência e funcionamento do site (o build injeta os dados aqui). |
| `pipeline/` | Scripts Python: identidade, Elo, confrontos, score, coleta, testes. |
| `data/base/` | Histórico preservado da versão 3.0 (8.181 partidas), sem números de documento. |
| `data/manual/` | Curadoria editável, sempre com fonte ou justificativa (veja abaixo). |
| `data/coleta/` | O que a atualização diária coletou (jogos novos, técnicos da API). |
| `data/gerado/` | A base final usada pelo site, para conferência. |
| `relatorios/` | Auditoria legível: ranking, identidade, clubes unificados, confrontos, títulos, cobertura. |
| `.github/workflows/atualizar.yml` | Atualização diária gratuita. |

## Arquivos que você pode editar (data/manual)

- `tecnicos_aliases.csv` — juntar duas grafias da mesma pessoa (ex.: erro de digitação). Coluna `evidencia` obrigatória.
- `clubes_aliases.csv` — juntar cadastros do mesmo clube, com o motivo.
- `titulos.csv` — campeão de cada edição e a fonte externa usada para conferir.
- `partidas_manuais.csv` — cadastrar um jogo que falta (exige `fonte_url`).
- `tecnicos_partidas.csv` — informar o técnico de um jogo específico (exige `fonte_url`).
- `vinculos.csv` — contratações e saídas confirmadas por fonte.
- `evidencias.csv` — livro de evidências: respaldo, carta branca, salários atrasados, promessas de reforço, motivo de demissão. Cada linha com data, fonte e grau (A oficial, B declaração ou reportagem com fonte, C bastidor). Aparece na ficha do técnico.
- `elenco_clubes.csv`, `financas_clubes.csv` — valor de elenco, folha e receita por clube e temporada. Quando preenchidos, aparecem na chegada de cada trabalho com a posição do clube no ranking da temporada.

Ao salvar qualquer um desses arquivos no GitHub, a atualização roda sozinha e republica o site.

## O framework no site

Cada ficha tem a **nota do framework (prévia)**, com os pesos do documento de método e a cobertura de pesos realmente calculada, e a seção **Trabalhos: expectativa x realidade**: chegada (como o clube vinha, momento da temporada, antecessor), de onde o técnico veio, entrega (casa/fora, pontos corridos/copas, evolução por fases, mata-mata), três comparações (Elo, clube antes, antecessor e sucessor) e o que aconteceu depois da saída. Código em `pipeline/trabalhos.py`.

## Rodar no computador (opcional)

```
pip install pypdf
python pipeline/build.py
python pipeline/testes.py
```

Veja `PUBLICAR.md` para o passo a passo de publicação.
