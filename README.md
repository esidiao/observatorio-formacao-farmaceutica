# Observatório Nacional da Formação Farmacêutica

Site estático data-driven com indicadores de acesso territorial, qualidade e cobertura assistencial da formação farmacêutica nos 27 estados brasileiros.

## Estrutura

```
/etl            Scripts ETL (Python): ingestão, cálculo de índices, pipeline
/data           Dados versionados: nacional.json, _proveniencia.json
/site           Gerador estático (Python/Jinja2) + templates + assets
/site/dist      Site gerado — NÃO versionar (gerado pelo build)
/tests          Portão de qualidade (GO) + integridade
/.github/workflows/ci.yml   CI: valida → constrói → publica
```

## Rodar localmente

### Pré-requisitos

```bash
pip install jinja2 pandas
```

### Gerar o site

```bash
python site/build.py
```

O site é gerado em `site/dist/`. Abra `site/dist/index.html` no browser.

### Portão de qualidade (GO)

```bash
python etl/indices_observatorio.py --autoteste
# Deve imprimir [PASSOU] com ICT 0.840 / IAF 29.0 / ICON 11.3
```

### Todos os testes

```bash
python tests/test_validacao.py      # integridade dos dados publicados
python tests/test_check_fontes.py   # verificador de frescor (rede mockada)
python tests/test_censo2025_adaptador.py   # tradução do Censo 2025 (tabelas sintéticas)
# ou: python -m pytest tests/ -v
```

## Atualizar dados (quando o INEP publica novo Censo)

```bash
# 1. Baixar microdados do Censo em https://www.gov.br/inep/pt-br/acesso-a-informacao/dados-abertos/microdados
# 2. Rodar o pipeline:
python etl/pipeline.py --censo caminho/MICRODADOS_CADASTRO_CURSOS_AAAA.CSV
```

### Série histórica por UF (`data/serie_uf.json`)

Alimenta a página `serie.html` e a seção "Evolução" de cada UF. Usa a mesma definição de indicador do
restante do ETL, e o último ponto coincide com o publicado (`tests/test_validacao.py` confere). Precisa de
um par `MICRODADOS_CADASTRO_CURSOS_AAAA.CSV` + `MICRODADOS_ED_SUP_IES_AAAA.CSV` por ano, num único diretório
(2015–2024 do INEP; 2025 pelo adaptador abaixo):

```bash
python etl/serie_uf.py --dir <diretório com um par por ano>
```

Ao carregar um Censo novo, acrescente o par do ano e rode de novo: o gerador recusa séries com anos faltando.

### Censo 2025 em diante (layout novo do INEP)

A partir da edição 2025 o INEP deixou de publicar `MICRODADOS_CADASTRO_CURSOS_AAAA.CSV` e passou a
publicar **sete tabelas** (`ces2025_microdados_tabela_{curso,ies,aluno,docente,local_oferta,...}.csv`),
com colunas renomeadas, o arquivo `microdados_censo_educacao_superior_2025.zip` (sem o "da" que existia
até 2024) e **sem as linhas de polo EaD na tabela de cursos**. O ETL continua consumindo o layout
antigo; `etl/censo2025_adaptador.py` o reconstrói e **aborta** se qualquer conferência não fechar
(matrículas, vagas, cursos, FEM+MASC=ING):

```bash
python etl/censo2025_adaptador.py --origem <dir 'dados' do Censo 2025>     --saida <dir> --rotulo FARMACIA
export OBS_CENSO_ANO=2025 OBS_CENSO_DIR=<dir>
python etl/municipios_etl.py --csv <dir>/MICRODADOS_CADASTRO_CURSOS_2025.CSV
python etl/pipeline.py --forcar --permitir-divergencia --censo <dir>/MICRODADOS_CADASTRO_CURSOS_2025.CSV
python etl/historico.py --anterior data/nacional_2024.json      # deltas do site
python etl/serie_historica.py --so-ano 2025 --csv <dir>/MICRODADOS_CADASTRO_CURSOS_2025.CSV
```

`vagas_avaliadas` (parte do IAF) é calculada na ingestão a partir de `etl/enade_cursos.csv`. A cada novo
ciclo do ENADE de Farmácia, regenere a lista com `python etl/enade_cursos.py --cpc CPC_<ano>.xlsx`.

Atualize `data/_proveniencia.json` (`versao_censo`, `fontes.censo`) **antes** do pipeline: o
`empacotar` copia os metadados de lá. Guarde o `nacional.json` do ciclo anterior como
`data/nacional_AAAA.json` antes de rodar (é a base dos deltas).

Armadilhas da edição 2025, todas tratadas e testadas (`tests/test_censo2025_adaptador.py`):
1. **Separador de milhar dentro da célula** (`"9.731"` = 9.731) em colunas de recorte; lido como
   número vira 9,731 sem erro algum.
2. **Supressão** (`-`) de células ≤ 3 por local de oferta: nos polos EaD atinge quase todos os
   recortes de perfil. É NaN, nunca 0. `censo_perfil.py` usa só as linhas com o recorte divulgado:
   % mulheres inclui ~87% dos ingressantes de polo (viés medido em Farmácia: 74,6% contra 73,5%
   exato, +1,1 p.p.); % cor/raça e % financiamento ficam restritos ao presencial, pois nenhum polo
   tem esses recortes inteiros.
3. **`TP_MODALIDADE_ENSINO` mudou de sentido**: é o formato de oferta (Decreto 12.456/2025), com
   a categoria **3 = Semipresencial**. Em 2015–2024 só existiram os códigos 1 e 2; tratar o 3 como EaD (ou ignorá-lo) conta/perde
   semipresencial como EaD. Os campos `vagas_semipresencial` e `n_cursos_semipresencial` são
   próprios e `pct_ead` segue sendo só EaD.
4. **`QT_VAGA_TOTAL` inclui vagas remanescentes** que alguns cursos declaram em milhares
   (2.000 remanescentes contra 100 novas); variações de vagas por UF/IES podem vir daí.

O pipeline roda, nesta ordem: ingestão → índices → empacotamento → **enriquecimento**
(`censo_perfil`, `modalidade_split`, `docentes_cpc`, `cpc_dimensoes`) → **conferência de
riqueza** → validação. Só publica se tudo passar.

As fontes externas não versionadas são localizadas por variável de ambiente, com
padrão apontando para o Google Drive do autor:

```bash
export OBS_CENSO_DIR=/caminho/para/microdados/dados   # diretório do CSV do Censo
export OBS_CPC_XLSX=/caminho/para/CPC_2023.xlsx       # planilha CPC do INEP
```

### Reprodutibilidade do `data/nacional.json`

O pipeline regenera **todos os 51 campos por UF** a partir das fontes. Conferido em
2026: rodar o pipeline completo sobre o Censo 2024 reproduz o publicado sem
divergência de valor em nenhuma UF.

Até 2026 isso não era verdade: 20 campos vinham de trabalho que nunca foi versionado,
e reprocessar do zero os apagava. `etl/complementos.py` fecha essa lacuna — cada
derivação foi reconstituída por engenharia reversa e conferida contra o publicado
(540/540 valores, 27 UFs × 20 campos). Rodado sem `--aplicar`, ele refaz essa
conferência, então uma mudança de layout nas fontes aparece como divergência em vez
de virar número errado publicado.

`conferir_riqueza()` segue como rede de segurança: compara o JSON gerado com o do
último commit e **aborta a publicação** se algum campo sumir. Nenhum teste do projeto
checa presença de campo, então sem ela o site poderia ir ao ar sem metade dos
indicadores com tudo verde. Se ela disparar, restaure com `git checkout HEAD -- data/`
e investigue antes de insistir.

**A ordem do enriquecimento importa:** `complementos.py` roda primeiro porque produz
`vagas_presencial`, `vagas_ead` e `n_cursos_presencial`, que `modalidade_split.py`
depois consome. Invertida, aquele script grava `None` em `por_modalidade` sem reclamar.

## Como o cron funciona

O arquivo `.github/workflows/ci.yml` define:

- **Push/PR**: sempre roda portão GO + testes + build
- **Segunda às 06h UTC** (`schedule`): roda `pipeline.py --check-only` e abre issue se detecta edição nova
- **`workflow_dispatch`**: permite disparar manualmente com opção de forçar re-extração

## Verificação de frescor das fontes

`pipeline.py --check-only` sonda as fontes cujo arquivo segue padrão anual de URL e
distingue **três estados** por edição:

| Estado | Significado | Efeito |
|--------|-------------|--------|
| 200 / 206 | edição publicada | abre issue de re-extração |
| 404 | confirmadamente não publicada | segue em silêncio |
| erro de rede | **indeterminado** | emite `::warning::` no resumo da execução |

A distinção é o ponto sensível: tratar falha de rede como "sem novidade" silencia o
alerta por completo, e foi o que aconteceu em duas versões anteriores.
`tests/test_check_fontes.py` trava esse comportamento.

A sondagem usa `GET` com `Range: bytes=0-0`, não `HEAD` — o host do INEP derruba
cerca de 1 em 3 requisições `HEAD`, enquanto o `GET` com faixa respondeu de forma
consistente.

| Fonte | Verificação | Como |
|-------|-------------|------|
| Censo da Educação Superior | ✅ automática | série anual: `microdados_censo_da_educacao_superior_{ano}.zip` |
| ENADE (microdados) | ✅ automática | série anual: `microdados_enade_{ano}.zip` |
| Farmácia Popular | ✅ automática | competência (`AAAAMM`) da série no Portal de Dados Abertos do SUS |
| e-MEC | ❌ manual | sem API pública nem URL de arquivo estável; portal renderizado por JavaScript |

Duas estratégias, conforme como a fonte versiona:

- **Série anual** (Censo, ENADE) — procura a edição seguinte à registrada em
  `_proveniencia.json`.
- **Competência** (Farmácia Popular) — o arquivo é uma série mensal; compara a
  competência registrada com as disponíveis, alertando quando há período mais recente
  ou quando o período em uso foi retificado.

Sobre a Farmácia Popular: o portal `dados.gov.br` passou a exigir chave de API registrada
(401 sem credencial), mas o **mesmo conjunto é espelhado sem autenticação** no Portal de
Dados Abertos do SUS, com granularidade municipal (`co_ibge`, `no_municipio`, `sg_uf`).
Nenhuma credencial é necessária.

**Não use `Last-Modified` para esta fonte.** O arquivo recebe um período novo por mês, então
o cabeçalho muda sempre — inclusive quando a competência que o site consome não mudou nada.
Comparar essa data com a extração produz alerta toda semana sobre um dado que o site nem usa.
`etl/farmacia_popular.py` deriva `municipios_fp` de forma reproduzível e registra a
competência na proveniência; rode-o com `--aplicar` ao adotar um período novo.

Adotar uma competência mais recente é decisão **editorial**, não automática: o ICON pareia
municípios atendidos (Farmácia Popular) com municípios que têm curso (Censo), e adiantar só
o numerador amplia a defasagem entre os dois.

### Como o ICON entra na série histórica

Verificado em 54/54 pares UF-ano: em `data/historico.json` o ICON de **cada** ano é o
`municipios_fp` **atual** dividido pelo `municipios_oferta` **daquele** ano. A Farmácia
Popular entra como retrato do presente, não como série.

Consequência a ter em mente ao ler o site: a seta de variação do ICON reflete a mudança no
**denominador** — quantos municípios passaram a ter curso — e não uma variação de cobertura
assistencial entre os anos.

Por isso `etl/farmacia_popular.py --aplicar` recalcula o `historico.json` junto com o
`nacional.json`. Sem isso o cartão exibiria um ICON e a tooltip do delta outro, se
contradizendo na mesma tela.

O e-MEC segue em `FONTES_SEM_SONDAGEM` e é **impresso a cada execução**, para que a lacuna
apareça no relatório em vez de passar por normalidade.

## Princípio inegociável

Nenhum dado é estimado ou inventado. Indicador sem fonte para uma UF → `null`, exibido como "sem dados" (cinza `#C9CDD2`). Todo número carrega proveniência (fonte + data de extração). O portão GO testa as fórmulas contra valores canônicos sintéticos antes de qualquer publicação.

## Indicadores

| Índice | Fórmula | Direção |
|--------|---------|---------|
| ICT | ½·(vagas_capital/vagas_total) + ½·(1 − mun_oferta/mun_total) | ↓ melhor |
| IAF | 100·média(Q, V, E) — Q=qualidade ENADE, V=vagas dos cursos com Conceito Enade/vagas totais, E=1−ICT | ↑ melhor |
| ICON | mun_com_Farmácia_Popular / mun_com_oferta_formativa | ↑ melhor |
| E | 1 − ICT | ↑ melhor |
| HHI | Σ(s_i²) para cada IES | ↓ mais disperso |

## Fontes

1. **Censo Educação Superior (INEP)** — vagas/cursos/IES/município: gov.br/inep
2. **Microdados ENADE/IDD (INEP)** — CC/ENADE/IDD por curso: mesma página
3. **Farmácia Popular (Min. Saúde)** — municípios credenciados: dados.gov.br
4. **e-MEC** — vagas autorizadas (cenário duplo): emec.mec.gov.br

## Design System

Cores: `--navy #16304F` · `--blue #2E5496` · `--gold #B07D22` · sem dados `#C9CDD2`  
Escalas divergentes: sempre **RdBu** (nunca RdYlGn — regra colorblind)  
`lang="pt-BR"` · justificação + hifenização · contraste WCAG AA
