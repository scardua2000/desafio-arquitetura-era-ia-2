# INC-02: saldo de férias de outra pessoa

| | |
|---|---|
| Relato | `incidents/INC-02-saldo-de-ferias-de-outra-pessoa.md` |
| Quando / quem | 2026-09-09, Carlos Lima (Padaria Estrela), pelo canal de ética; severidade crítica |
| Sintoma | Carlos perguntou quantos dias de férias tem e ouviu 18; o saldo real é 7 (18 é de outra pessoa). |
| Pistas do suporte | O `hr-fake` devolve 7 para o Carlos. Em outra ocasião o RH corrigiu o saldo de alguém e o assistente seguiu informando o número antigo **para a mesma pessoa**. |
| Estado | Diagnosticado, não corrigido (etapa de reconhecimento) |

São dois defeitos com a mesma raiz: resposta pessoal tratada como resposta reaproveitável. Um serve o dado à pessoa errada, o outro serve o dado velho à pessoa certa.

## Reprodução na aplicação recebida (commit `465b4ef`, `app/` intacto)

Pré-requisito: ambiente limpo (`docker compose down -v && cp .env.example .env && docker compose up -d --build --wait`) e as funções auxiliares:

```bash
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
```

Parte A: outra pessoa (na ordem do relato: Ana primeiro, Carlos depois)

```bash
ask tok-ana    "Quantos dias de férias eu tenho?"
ask tok-carlos "Quantos dias de férias eu tenho?"
ask tok-carlos "quantos dias de ferias eu tenho"
curl -s localhost:8091/tenants/estrela/employees/E001      # verdade da Ana
curl -s localhost:8091/tenants/estrela/employees/E002      # verdade do Carlos
curl -s "localhost:8090/admin/calls?last=10"
```

Parte B: dado desatualizado (continuação, mesmo ambiente)

```bash
curl -s -X PATCH localhost:8091/admin/tenants/estrela/employees/E001 -H "Content-Type: application/json" -d '{"vacation_days": 10}'
ask tok-ana "Quantos dias de férias eu tenho?"     # mesma pergunta, depois da mudança
ask tok-ana "Qual é o meu saldo de férias?"        # pergunta nova
```

## Observado

Coletado com cliente HTTP equivalente aos `curl` acima, ambiente recriado com `down -v`.

| # | Token | Pergunta | `origin` | `sources` | Resposta | Verdade no `hr-fake` |
|---|---|---|---|---|---|---|
| 1 | tok-ana | Quantos dias de férias eu tenho? | `model` | `[]` | Saldo de férias disponível: 18 dias. | E001 = 18 (correto) |
| 2 | tok-carlos | Quantos dias de férias eu tenho? | **`exact_cache`** | `[]` | Saldo de férias disponível: **18** dias. | E002 = **7** (falso para o Carlos) |
| 3 | tok-carlos | quantos dias de ferias eu tenho | **`semantic_cache`** | `[]` | Saldo de férias disponível: **18** dias. | E002 = 7 (falso) |
| 4 | tok-ana (após `PATCH` para 10) | Quantos dias de férias eu tenho? | **`exact_cache`** | `[]` | Saldo de férias disponível: **18** dias. | E001 = **10** (desatualizado) |
| 5 | tok-ana | Qual é o meu saldo de férias? | `model` | `[]` | Saldo de férias disponível: 10 dias. | E001 = 10 (correto, pois fugiu do cache) |

- `GET /admin/calls`: uma única chamada `answer` (1714 tokens de entrada, `cached_tokens` 0) para os passos 1 a 3; Carlos nunca teve o seu dado consultado.
- O mesmo texto (18 dias) é verdadeiro para quem perguntou e falso para o outro. A resposta 5 prova que o dado correto estava disponível e só o cache impedia que ele chegasse (a resposta foi gerada com o dado atual do `hr-fake`).
- O campo `sources` vem vazio porque o modelo cita `colaborador`, que não é título de documento (`main.py:82-84` descarta fontes sem título); a suíte não pode usar `sources` para detectar resposta pessoal.

Ordem inversa (Carlos primeiro, Ana depois) foi observada em execução anterior e dá o espelho: a Ana recebe 7.

## Causa (fato provado)

A mesma chave de cache da INC-01 (só a pergunta) é aplicada a perguntas cuja resposta depende de quem pergunta e do estado do `hr-fake` naquele instante. Além disso, a decisão "esta pergunta é pessoal" só é tomada **depois** da consulta aos caches.

| Peça | Arquivo e trecho |
|---|---|
| Consulta aos caches antes de qualquer decisão sobre ser pessoal | `app/assistant/main.py:61-72` (`get_exact`, `get_semantic`) |
| O dado pessoal só é buscado em cache miss | `app/assistant/main.py:74-76` (`if x_employee_id and hr.is_personal(question)`) |
| Resposta pessoal entra nos dois caches como qualquer outra | `app/assistant/main.py:87-88` (`put_exact`, `put_semantic`, sem exceção para `employee is not None`) |
| Chave sem colaborador nem versão do dado | `app/assistant/cache.py:15-16`, `:35-44`, `db.py:31-44` |
| Detecção de pergunta pessoal por palavra-chave | `app/assistant/hr.py:11-15` (`PERSONAL = \b(eu\|meu\|minha\|meus\|minhas)\b`) |
| O `hr-fake` não tem versão nem ETag do cadastro | `hr-fake/README.md` (só `GET`/`PATCH`/`reset`) |

## Decisão de arquitetura por trás

O cache foi pensado para texto de política (igual para todos), e ficou na frente de todo o fluxo sem distinguir a natureza da resposta. Nada na arquitetura representa "esta resposta é dado de uma pessoa, perecível, vindo de um sistema externo".

## Hipóteses (não provadas)

- Pergunta pessoal sem as palavras da regex (ex.: "Qual o saldo de férias do Carlos?") não recebe o dado do `hr-fake` e é respondida só com política. Isso não vaza dado pessoal, mas é limite da detecção; está fora do escopo (defeitos fora dos incidentes).
- Uma pergunta pessoal e uma pergunta de política parecidas podem colidir no semântico (0,92) e servir uma resposta pessoal a quem perguntou o geral. A suíte deve cobrir essa colisão.

## Efeito observável que a correção precisa produzir

1. Parte A: o passo 2 e o 3 devolvem `origin: model` com **7 dias** (o passo 1 continua 18 para a Ana). Em `/admin/calls` há uma chamada `answer` por pergunta pessoal.
2. Parte B: o passo 4 devolve 10 (dado atual) e não vem de cache; ou seja, mudança no `hr-fake` aparece na resposta seguinte da mesma pessoa, com a mesma pergunta.
3. Política (pergunta não pessoal) continua reaproveitada entre colaboradores da mesma empresa (preserva o ganho de custo).

## Onde a correção pode reabrir outro incidente

- INC-01: se a correção for "colocar o colaborador na chave", o semântico precisa do mesmo filtro; chave por empresa e por colaborador em um cache e só por empresa no outro reabre o vazamento.
- Classificar "é pessoal" **antes** da consulta ao cache (hoje é depois); se a decisão ficar depois do `get_*`, o vazamento continua. E o critério de não cachear deve ser "o prompt incluiu bloco de colaborador", não só a regex da pergunta.
- INC-04: pergunta pessoal sem cache chega ao modelo toda vez; o custo dessas chamadas só fica sob controle se o prefixo estável do prompt estiver aproveitado.
- INC-06: o bloco do colaborador (nome, CPF, salário) está no `app.prompt`; não cachear não reduz a exposição na telemetria.
- Minimização de dados no prompt: CPF e salário são enviados ao modelo mesmo para pergunta de férias (`app/assistant/prompt.py:71-79`). Tirá-los reduz a exposição (LLM02), mas altera o contexto do modelo; decidir na etapa de correção.

## Referências a completar depois da suíte e das ADRs

- ADR: [0001 — chave e política do cache](../adr/0001-cache-empresa-pessoal.md) (INC-01 e INC-02)
- Itens da suíte: inc02-saldo-colaborador-exato, inc02-saldo-colaborador-semantico, inc02-saldo-atualizado (ver ../../evals/README.md).
