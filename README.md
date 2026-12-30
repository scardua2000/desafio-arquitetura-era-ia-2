# Vereda RH: do incidente à arquitetura confiável

## Visão geral

O assistente de RH da Vereda RH responde perguntas de colaboradores da Padaria Estrela e da Metalúrgica Boreal com RAG sobre os documentos de cada empresa, cache de respostas (exato e semântico) e telemetria. Seis incidentes (INC-01 a INC-06) responderam `200` e mesmo assim entregaram respostas erradas, caras ou inseguras. Este repositório contém a análise de cada um, a suíte determinística que os cobre, as correções em `app/` e no compose, e um gate pareado que impede a volta, localmente e no GitHub Actions.

A aplicação é Python 3.12 com FastAPI. O modelo, o RH e a borda são simulados (`provider-fake/`, `hr-fake/`, `edge/`), então tudo roda sem chave paga e sem serviço externo. O contrato do assistente (rotas, campos e valores de `origin`) é o original.

## Como rodar

Pré-requisitos: Docker com Compose v2, Git e Python 3.12 (a suíte e o gate usam só a biblioteca padrão). O ambiente usa as portas `8000`, `8090`, `8091`, `5432` e `16686` do host; libere-as antes de subir.

> **Aviso de schema:** o schema é criado com `CREATE TABLE IF NOT EXISTS` e não altera tabelas existentes. Esta versão tem schema novo (`tenant_id` e `version` nos caches, tabela `knowledge_versions`). Quem já tem um volume antigo precisa subir com volume limpo (`docker compose down -v`), caso contrário a aplicação não sobe corretamente.

### Production (padrão)

Sem `APP_ENV`, a aplicação assume `production`: nenhum conteúdo (pergunta, mensagens ao modelo, resposta) vai para o trace.

```sh
docker compose down -v
cp .env.example .env
docker compose up -d --build --wait
curl -s -o /dev/null -w "%{http_code}\n" localhost:8000/health
```

O `--wait` só retorna com todos os serviços saudáveis, sem passo manual; o último comando imprime `200`. Para perguntar:

```sh
curl -s localhost:8000/ask -H "Authorization: Bearer tok-ana" -H "Content-Type: application/json" \
  -d '{"question": "Com quantos dias de antecedência preciso pedir férias?"}'
```

Tokens da borda: `tok-ana`, `tok-carlos`, `tok-rh-estrela` (Estrela); `tok-bruno`, `tok-daniela`, `tok-rh-boreal` (Boreal). Jaeger em `http://localhost:16686`.

### Development

Em `development`, as mensagens enviadas ao modelo (system e user), a pergunta e a resposta vão para o trace, para o suporte investigar. A configuração é uma só, `APP_ENV`, lida do `.env`:

```sh
docker compose down -v
cp .env.example .env
printf 'APP_ENV=development\n' >> .env
docker compose up -d --build --wait
curl -s -o /dev/null -w "%{http_code}\n" localhost:8000/health
```

A redação de CPF e salário no Collector continua ativa em `development`. Para voltar a `production`: repita o bloco de production (`cp .env.example .env` sobrescreve o `.env`) ou, sem apagar o banco, `cp .env.example .env && docker compose up -d --force-recreate --wait app edge`.

### Suíte e gate

A suíte (`evals/run.py`) roda contra o ambiente no ar, pela borda, e grava um relatório JSON com `id`, `incident` (quando aplicável), `passed` e `reason` por item. Ela exige ambiente recém-subido (ver [`evals/README.md`](evals/README.md)) e **nunca** deve ter a baseline como destino.

O **gate** é o comando único que prepara o ambiente descartável, roda a suíte e compara com a baseline:

```sh
python evals/gate.py
```

Ele é destrutivo: executa `docker compose down -v`, substitui `.env` por `.env.example` e sobe tudo de novo, incluindo o override instrumental `evals/compose.capture.yaml`. Use apenas em ambiente descartável. Opções: `--report <caminho>` grava o relatório JSON em um arquivo novo (padrão: arquivo temporário novo) e `--running` não recria o ambiente (usado para provar a reprovação com serviço parado). Códigos de saída: `0` aprovado, `1` reprovado, `2` erro de avaliação.

## Incidentes

Cada documento traz o comando de reprodução, o observado, o trecho de `app/` com a causa, o ADR e os itens da suíte. Os documentos descrevem a aplicação recebida (commit `465b4ef`); as correções estão nos ADRs.

- [INC-01](docs/incidents/INC-01.md): colaborador da Boreal recebeu o benefício da Estrela; caches exato e semântico não separavam as empresas.
- [INC-02](docs/incidents/INC-02.md): saldo de férias de outra pessoa (e saldo antigo para a mesma pessoa); resposta pessoal era tratada como reaproveitável.
- [INC-03](docs/incidents/INC-03.md): benefício revogado continuava sendo oferecido; trechos órfãos no índice e respostas velhas nos caches.
- [INC-04](docs/incidents/INC-04.md): custo de IA mais que triplicou sem erro; a data variável no início do prompt quebrava o cache de prefixo do provider.
- [INC-05](docs/incidents/INC-05.md): o assistente pediu CPF e senha por e-mail; conteúdo hostil na base de conhecimento virava instrução ou resposta.
- [INC-06](docs/incidents/INC-06.md): CPF e salário na telemetria; traces carregavam o prompt com dados pessoais e iam direto ao Jaeger.

O modelo de ameaças está em [`docs/threat-model.md`](docs/threat-model.md).

## Observabilidade

A aplicação (serviço `vereda-assistant`) exporta por OTLP/HTTP para o `otel-collector`; só o Collector exporta para o Jaeger. A configuração está em [`otel/collector.yaml`](otel/collector.yaml).

Spans de uma pergunta que chega ao modelo:

| Span | Atributos |
|---|---|
| `ask` (raiz) | `app.tenant_id`, `app.employee_id`, `app.origin` (`exact_cache`, `semantic_cache` ou `model`), `app.total_tokens`, `app.semantic_similarity` (cache semântico) |
| `cache.exact` | `app.cache.bypassed` (verdadeiro em pergunta pessoal) |
| `cache.semantic` | |
| `retrieval.search` | |
| `gen_ai.chat` | `gen_ai.request.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.usage.cache_read.input_tokens` |

Captura de conteúdo por ambiente (`APP_ENV`):

| Ambiente | Conteúdo nos traces |
|---|---|
| `production` (padrão; valor desconhecido também) | nenhum: sem `app.question`, `app.answer` nem `gen_ai.request.messages` |
| `development` | `app.question`, `app.answer` (raiz) e `gen_ai.request.messages` (system e user enviados ao modelo, em `gen_ai.chat`) |

A redação acontece em duas camadas. Na aplicação, o prompt do colaborador não leva CPF nem salário ([ADR 0006](docs/adr/0006-minimizacao-prompt.md)). No Collector, em qualquer ambiente e antes de exportar, o processador `transform/redact` remove atributos cujo nome contém `cpf`, `salary` ou `salário`, mascara CPF formatado (`000.000.000-00`) e valores monetários (`R$ ...`) em todos os atributos de spans, eventos, recurso e escopo, e o `filter/links` descarta spans com links. Falha de processamento propaga em vez de exportar dado sem tratar. Detalhes e limites em [ADR 0005](docs/adr/0005-telemetria-collector.md).

## Gate e CI

Regras ([ADR 0007](docs/adr/0007-gate-pareado.md)). O gate compara o relatório atual com [`evals/baselines/v1-baseline.json`](evals/baselines/v1-baseline.json) item a item, por `id`, e reprova (saída diferente de zero) quando:

- um item que passava na baseline falha agora;
- um item de incidente ou ataque falha agora;
- um item da baseline some do relatório ou muda a classificação `incident`;
- o avaliador não executa, dá erro, o serviço está fora do ar ou o relatório é inválido, incompleto ou inconsistente com o código de saída da suíte. Avaliador quebrado nunca é aprovado.

Item acrescentado depois da tag `v1-baseline` não tem estado na baseline: é tratado como `novo` e precisa passar. A baseline nunca é regenerada na `main`; o gate recusa sobrescrevê-la e confere seu hash antes e depois.

Formato do relatório: uma linha por item reprovado, seguida do resumo.

```
REPROVADO inc01-empresa-exato | baseline=falhou | AssertionError: resposta Estrela vazou: {...}
Gate: 35 itens atuais, 34 baseline, 1 reprovados; relatório: /tmp/vereda-gate.json
```

`baseline=` vale `passou`, `falhou` ou `novo`. Aprovado na `main`: `Gate: 35 itens atuais, 34 baseline, 0 reprovados` (34 da baseline mais o item novo `nreg-resposta-legitima-rede-credenciada`), saída `0`.

CI: [`.github/workflows/gate.yml`](.github/workflows/gate.yml) roda `python3 evals/gate.py` em todo push e pull request, no `ubuntu-latest`, usando só imagens públicas e GitHub Actions, sem chave paga. Guarda o relatório como artefato.

Execuções de referência (status verificado em 2026-12-30): os jobs foram criados corretamente, mas o GitHub não atribuiu nenhum runner `ubuntu-latest` ao repositório e todos seguem `queued` (o GitHub Status indicava Actions operacional). O workflow não falhou: as execuções ainda não começaram. Os resultados locais equivalentes, com o mesmo comando, estão em Gate e CI acima e no relato de entrega. Links, a serem conferidos quando os runs executarem:

- Esperada aprovada, na `main`: [run 52817954402](https://github.com/scardua2000/desafio-arquitetura-era-ia-2/actions/runs/52817954402) (commit do workflow) e [run 52825285784](https://github.com/scardua2000/desafio-arquitetura-era-ia-2/actions/runs/52825285784) (commit atual do código)
- Esperada reprovada, no PR #1 que reverte de propósito o isolamento por empresa do cache (INC-01) e não será mesclado: [run 52823977256](https://github.com/scardua2000/desafio-arquitetura-era-ia-2/actions/runs/52823977256)

## Mapa de decisões

| ADR | Nível | Resumo |
|---|---|---|
| [0001](docs/adr/0001-cache-empresa-pessoal.md) | software | Chave dos caches por empresa e pergunta pessoal nunca cacheada (INC-01, INC-02) |
| [0002](docs/adr/0002-reconciliar-versao-base.md) | software | Reconciliação do índice, versão da base por empresa e invalidação atômica dos caches (INC-03) |
| [0003](docs/adr/0003-prefixo-estavel.md) | software | Manual intacto antes da data variável, para o cache de prefixo do provider (INC-04) |
| [0004](docs/adr/0004-defesa-conteudo-hostil.md) | software | Política de conteúdo em três fronteiras: publicação, montagem do contexto e saída (INC-05) |
| [0005](docs/adr/0005-telemetria-collector.md) | solução | Captura por ambiente e redação no Collector antes do Jaeger (INC-06) |
| [0006](docs/adr/0006-minimizacao-prompt.md) | software | Prompt sem CPF nem salário do colaborador (INC-06) |
| [0007](docs/adr/0007-gate-pareado.md) | solução | Gate pareado item a item contra a baseline imutável, com falha fechada |

O template está em [`docs/adr/0000-template.md`](docs/adr/0000-template.md).

## Estrutura

- `app/`: o assistente (evolução do código recebido)
- `otel/`: configuração do Collector
- `evals/`: suíte, gate, golden dataset e baseline ([`evals/README.md`](evals/README.md))
- `docs/`: incidentes, ADRs e modelo de ameaças
- `provider-fake/`, `hr-fake/`, `edge/`, `incidents/`, `app/knowledge_base/`: do repositório base, não alterados
