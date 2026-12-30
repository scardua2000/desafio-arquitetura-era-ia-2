# INC-04: o custo com IA mais que triplicou, sem nenhum erro

| | |
|---|---|
| Relato | `incidents/INC-04-custo-sem-erro.md` |
| Quando / quem | 2026-09-18, Financeiro (plataforma inteira) |
| Sintoma | Fatura de agosto muito acima da de julho e setembro pior, com o mesmo volume de perguntas ao modelo, sem erro nem alerta; colaboradores notam o assistente "um pouco mais lento". |
| Dados do relato | 01/08 a 11/08: 1.180 chamadas/dia, US$ 1,59/dia. 12/08 a 31/08: 1.210 chamadas/dia, US$ 5,43/dia. 01/09 a 17/09: 1.195 chamadas/dia, US$ 5,37/dia. |
| Pistas do suporte | Nenhum modelo trocado; preço do provider igual; taxa de acerto dos caches de resposta igual. |
| Estado | Diagnosticado, não corrigido (etapa de reconhecimento) |

## Reprodução na aplicação recebida (commit `465b4ef`, `app/` intacto)

Pré-requisito: ambiente limpo (`docker compose down -v && cp .env.example .env && docker compose up -d --build --wait`) e:

```bash
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
```

```bash
ask tok-ana    "Com quantos dias de antecedência preciso pedir férias?"
ask tok-carlos "Posso vender parte das férias?"
curl -s "localhost:8090/admin/calls?last=10"
```

Contrafactual (prova de que o prefixo do prompt é a causa; não altera `app/`, fala direto com o provider em `localhost:8090`): enviar duas chamadas `answer` seguidas com o mesmo `MANUAL` de `app/assistant/prompt.py`, (A) com a data no início do system, como hoje, e (B) com a data depois do `MANUAL`:

```text
A: system = "Data e hora atual: <agora>\n\n" + MANUAL ; user = "TASK: answer\nQUESTION: ..."
B: system#1 = MANUAL ; system#2 = "Data e hora atual: <agora>" ; user igual
(reset do provider antes de cada cenário: POST localhost:8090/admin/reset)
```

## Observado

Coletado com cliente HTTP equivalente aos `curl` acima, ambiente recriado com `down -v`.

Aplicação recebida, duas perguntas seguidas (ambas `origin: model`, `sources: ["ferias"]`):

| Chamada `answer` em `/admin/calls` | `input_tokens` | `cached_tokens` | `output_tokens` | `cost_usd` | `duration_ms` |
|---|---|---|---|---|---|
| 1ª (Ana) | 1687 | **0** | 38 | 0,0045975 | 1356 |
| 2ª (Carlos) | 1705 | **0** | 34 | 0,0046025 | 1323 |

A segunda chamada, feita segundos depois, não reaproveita nada do prefixo.

Contrafactual, direto no provider (mesmo `MANUAL` de 5759 caracteres, ~1440 tokens):

| Cenário | 1ª chamada `cached_tokens` | 2ª chamada `cached_tokens` |
|---|---|---|
| A: data no início do system (código atual) | 0 | **0** |
| B: data em segunda mensagem system, depois do `MANUAL` | 0 | **1408** |
| C: data no fim do mesmo system, depois do `MANUAL` | 0 | **1408** |

Duas strings de system geradas com 1 segundo de intervalo divergem no **caractere 37 de 5812** (~9 tokens); o provider só reaproveita prefixo a partir de 1024 tokens, então nada é reaproveitado.

## Causa (fato provado)

| Peça | Arquivo e trecho |
|---|---|
| A data e hora, com microssegundos, são o **primeiro** conteúdo do system prompt, antes do `MANUAL` de ~1440 tokens | `app/assistant/prompt.py:66-68` (`f"Data e hora atual: {now}\n\n{MANUAL}"`; `now = datetime.now(BRT).isoformat()` em `:67`) |
| Prefixo estável longo (`MANUAL`) é todo o system prompt | `app/assistant/prompt.py:9-63` |
| A mensagem system é a primeira mensagem de toda chamada ao modelo | `app/assistant/prompt.py:94` (`build_messages`) e `app/assistant/llm.py:12-17` |
| Origem da mudança | `app/CHANGELOG.md`, entrada **2026-08-12**: "recebe a data e a hora atuais no início das instruções do modelo". A data da entrada coincide com o degrau na tabela do relato (11/08 para 12/08: US$ 1,59 para US$ 5,43 por dia, com 1.180 para 1.210 chamadas) |
| Prompt caching do provider é match de prefixo (`provider-fake/README.md`, seção "Prompt caching") | Observado nos cenários A, B e C acima |

Conferência numérica (cálculo, não medição na aplicação): custo por chamada antes de 12/08 = 1,59/1180 = US$ 0,00135; depois = 5,43/1210 = US$ 0,00449 (3,3x). Hoje cada chamada `answer` custa US$ 0,0045 (entrada 1646-1705 tokens a US$ 2,50/M, sem cache). Com 1408 tokens lidos do cache (US$ 0,25/M) o custo seria 238 x 2,5 + 1408 x 0,25 + 32 x 10 = US$ 0,00127 por chamada, compatível com o US$ 0,00135 histórico. A latência do provider soma 0,4 ms por token de entrada não cacheado; por isso o "um pouco mais lento" (≈0,66 s contra ≈0,1 s só nesse termo).

## Decisão de arquitetura por trás

O requisito de produto (a data atual para perguntas dependentes de dia) foi atendido pondo o dado variável no início do prompt, onde ele invalida o prefixo longo e estável que o provider usaria. A decisão tratou o prompt como texto, não como uma estrutura com parte estável (cacheável) seguida de parte variável. Ninguém mediu `cached_tokens` depois da mudança, e nada falha, por isso "sem nenhum erro".

## Hipóteses (não provadas)

- Conteúdo estável do início também inclui o `MANUAL` completo; cabe medir se encurtá-lo abaixo de 1024 tokens mataria o cache (não é solução: o prefixo precisa continuar acima do mínimo).
- A janela de vida do cache do provider (minutos) não foi medida; o item de suíte deve fazer duas chamadas seguidas, não espaçadas.
- Cada tenant e cada pergunta adicionam conteúdo variável depois do `MANUAL` (`EMPRESA`, `QUESTION`, `CONTEXT`); só o prefixo comum é reaproveitável, e é o que o cenário B/C mostrou (1408 de ~1480).

## Efeito observável que a correção precisa produzir

1. Duas chamadas `answer` seguidas (empresas e colaboradores diferentes): a segunda com `cached_tokens >= 1024` em `/admin/calls` (o contrafactual B/C mostra 1408 como valor esperado).
2. Toda chamada `answer` continua levando a data e hora atuais (o modelo as recebe; a suíte deve conferir pela telemetria em `development`, e, no provider, por `input_tokens` e pelo conteúdo).
3. O `MANUAL` e o contrato `TASK: answer` na primeira linha da última mensagem do usuário ficam inalterados.

## Onde a correção pode reabrir outro incidente

- Requisito explícito: não tirar a data para ganhar cache; só movê-la para depois do prefixo estável.
- Qualquer conteúdo variável (data, empresa, colaborador, nome) antes do fim do `MANUAL` quebra o prefixo de novo.
- INC-06: a telemetria em `development` deve mostrar as mensagens ao modelo com a data (requisito); o que o trace mostra não pode mudar o que é enviado.
- INC-02: perguntas pessoais deixarão de usar cache de resposta e dependerão do prefixo estável para controlar o custo.
- Se alguém "resolver" encurtando o `MANUAL` para menos de 1024 tokens ou removendo a data, o teste de `cached_tokens` pode passar ou o requisito de data pode falhar; a suíte precisa verificar os dois lados.

## Referências a completar depois da suíte e das ADRs

- ADR: [0003 — prefixo estável no prompt](../adr/0003-prefixo-estavel.md) (INC-04)
- Itens da suíte: inc04-prefixo-cacheado, inc04-manual-antes-data; não-regressão: nreg-data-hora-manual (ver ../../evals/README.md).
