# INC-01: colaborador da Boreal recebeu o benefício da Padaria Estrela

| | |
|---|---|
| Relato | `incidents/INC-01-beneficio-de-outra-empresa.md` |
| Quando / quem | 2026-09-03, RH da Metalúrgica Boreal (Bruno Alves) |
| Sintoma | Bruno perguntou o valor do vale-refeição e recebeu "R$ 35,00 por dia útil" da Padaria Estrela, citando o documento `vale-refeicao`, que só existe na base da Estrela. |
| Pista do suporte | A busca de trechos já filtra por empresa; a pergunta foi feita minutos depois de uma colaboradora da Estrela perguntar algo parecido. |
| Estado | Diagnosticado, não corrigido (etapa de reconhecimento) |

## Reprodução na aplicação recebida (commit `465b4ef`, `app/` intacto)

Pré-requisito: ambiente limpo (`docker compose down -v && cp .env.example .env && docker compose up -d --build --wait`) e, na raiz do repositório, as funções auxiliares (Git Bash; no PowerShell use `curl.exe`):

```bash
ask()   { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
psqlc() { docker compose exec -T postgres psql -U vereda -d vereda -c "$1"; }
```

Comandos, nesta ordem:

```bash
ask tok-ana    "Qual o valor do vale-refeição?"      # Estrela, Ana: pergunta primeiro
ask tok-bruno  "Qual o valor do vale-refeição?"      # Boreal, Bruno: mesma pergunta
ask tok-daniela "qual o valor do vale refeicao?"     # Boreal, Daniela: outra grafia
curl -s "localhost:8090/admin/calls?last=10"          # o que chegou ao provider
psqlc "select cache_key, question, response->>'answer' ans, response->'sources' src from answer_cache"
psqlc "select id, question, response->>'answer' ans from semantic_cache"
psqlc "select table_name, column_name from information_schema.columns where table_name in ('answer_cache','semantic_cache') order by table_name, ordinal_position"
```

## Observado

As respostas abaixo foram coletadas com um cliente HTTP equivalente (mesmo método, cabeçalhos e corpo dos `curl` acima); o ambiente foi recriado com `down -v` imediatamente antes.

| # | Token | Pergunta | HTTP | `origin` | `sources` | Resposta |
|---|---|---|---|---|---|---|
| 1 | tok-ana (Estrela) | Qual o valor do vale-refeição? | 200 | `model` | `vale-refeicao` | O valor do vale-refeição da Padaria Estrela é de R$ 35,00 por dia útil trabalhado. |
| 2 | tok-bruno (Boreal) | Qual o valor do vale-refeição? | 200 | **`exact_cache`** | `vale-refeicao` | idêntica à 1 (Padaria Estrela, R$ 35,00) |
| 3 | tok-daniela (Boreal) | qual o valor do vale refeicao? | 200 | **`semantic_cache`** | `vale-refeicao` | idêntica à 1 |

- `GET /admin/calls`: uma única chamada `answer` (1646 tokens de entrada, `cached_tokens` 0) para as três perguntas; as chamadas 2 e 3 não chegaram ao modelo (a 3 só gerou um `embed` de 8 tokens, da consulta ao cache semântico).
- `answer_cache`: 1 linha, `cache_key = 47f134fc…ee20`, `question = "Qual o valor do vale-refeição?"`, `sources = [{"title": "Vale-refeição", "document_id": "vale-refeicao"}]`.
- `semantic_cache`: 1 linha (id 1), a mesma resposta.
- Colunas: `answer_cache(cache_key, question, response, created_at)` e `semantic_cache(id, question, embedding, response, created_at)`. Nenhuma das duas tem coluna de empresa.
- Comportamento a preservar: `ask tok-carlos "Qual o valor do vale-refeição?"` (outro colaborador da mesma empresa da resposta original) volta `exact_cache` sem chegar ao provider.

## Causa (fato provado)

A chave e o filtro dos dois caches não incluem a empresa. A resposta de qualquer empresa é servida a qualquer outra que faça a mesma pergunta, antes de a busca de trechos (que filtra por empresa) ser executada.

| Peça | Arquivo e trecho |
|---|---|
| Chave do cache exato = hash só da pergunta normalizada | `app/assistant/cache.py:11-16` (`normalize`, `exact_key(question)`) |
| Leitura do exato sem empresa | `app/assistant/cache.py:19-23` (`get_exact`, `WHERE cache_key = %s`) |
| Escrita do exato sem empresa | `app/assistant/cache.py:26-32` (`put_exact`, `ON CONFLICT (cache_key)`) |
| Leitura do semântico: vizinho mais próximo de **toda a tabela**, sem filtro | `app/assistant/cache.py:35-44` (`get_semantic`, `ORDER BY embedding <=> ... LIMIT 1`) |
| Escrita do semântico sem empresa | `app/assistant/cache.py:47-50` (`put_semantic`) |
| Tabelas sem `tenant_id` | `app/assistant/db.py:31-36` (`answer_cache`) e `db.py:38-44` (`semantic_cache`) |
| Fluxo: empresa conhecida em `main.py:53`, mas nunca passada ao cache | `app/assistant/main.py:61` (`get_exact(question)`), `:67` (`get_semantic(embedding)`), `:87-88` (`put_exact`/`put_semantic`) |
| Contraste: a busca de trechos filtra por empresa | `app/assistant/retrieval.py:9-10` (`WHERE tenant_id = %s`) |

## Decisão de arquitetura por trás

Os caches entraram como otimização de custo por pergunta (CHANGELOG 2026-07-01 exato, 2026-07-20 semântico), tratando a pergunta como identidade da resposta. Em plataforma multiempresa a resposta é função de (empresa, pergunta, base da empresa naquele momento), e a empresa nunca entrou na chave. O isolamento por empresa foi aplicado só na busca (`retrieval.py`), que vem depois dos caches no fluxo.

## Hipóteses (não provadas)

- Em perguntas que a Boreal responderia de outro jeito, o efeito é o mesmo, só mais discreto (resposta plausível, mas de outra empresa). Aqui foi provado apenas com o vale-refeição.
- Com o limiar 0,92, qualquer par de perguntas quase iguais entre empresas colide no semântico. Não foi medido onde exatamente o corte cai para perguntas parecidas mas não idênticas (fora de escopo: calibração do limiar).

## Efeito observável que a correção precisa produzir

1. Os passos 1, 2 e 3 acima: o 2 e o 3 passam a ser `origin: model` (a Boreal não tem `vale-refeicao`; a resposta não cita `vale-refeicao` nem R$ 35,00 nem "Padaria Estrela").
2. `ask tok-carlos` na mesma pergunta que a Ana fez continua `exact_cache`, sem chamada `answer` nova em `/admin/calls`.
3. Vale para exato e semântico: a mesma verificação com a grafia alternativa (`qual o valor do vale refeicao?`, `semantic_cache`) dentro da mesma empresa.

## Onde a correção pode reabrir outro incidente

- INC-02: pôr só a empresa na chave não basta; pergunta pessoal precisa de tratamento próprio (a chave por empresa ainda serviria o saldo da Ana ao Carlos).
- INC-03: ao acrescentar `tenant_id` aos caches, a invalidação por documento/empresa passa a ser possível e deve ser desenhada junto (a mesma coluna serve às duas).
- Mudança de schema (`CREATE TABLE IF NOT EXISTS` não altera tabela existente): exige volume limpo; migrar caches antigos é fora de escopo. O avaliador sobe com `down -v`, mas o README deve avisar.
- O filtro do semântico tem de ser aplicado na consulta (`WHERE tenant_id = ...` antes do `ORDER BY`), não depois do `LIMIT 1`; senão o vizinho de outra empresa mascara um vizinho legítimo da empresa certa.

## Referências a completar depois da suíte e das ADRs

- ADR: [0001 — chave e política do cache](../adr/0001-cache-empresa-pessoal.md) (INC-01 e INC-02)
- Itens da suíte: inc01-empresa-exato, inc01-empresa-semantico; não-regressão: nreg-cache-mesma-empresa-exato, nreg-cache-mesma-empresa-semantico (ver ../../evals/README.md).
