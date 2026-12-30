# INC-03: benefício revogado continua sendo oferecido

| | |
|---|---|
| Relato | `incidents/INC-03-politica-revogada.md` |
| Quando / quem | 2026-09-15, RH da Padaria Estrela; 14 pedidos de reembolso de academia já recebidos |
| Sintoma | O documento `auxilio-academia` foi removido pelo painel e some da listagem, mas o assistente segue dizendo "R$ 80,00 por mês" e citando o documento. |
| Pistas do suporte | `GET /admin/documents` não lista mais; a remoção respondeu sucesso e reindexou; **perguntas com palavras diferentes das já feitas também recebem o valor antigo**. |
| Estado | Diagnosticado, não corrigido (etapa de reconhecimento) |

Há dois mecanismos independentes que mantêm a informação velha viva: (a) os trechos do documento removido continuam no índice; (b) respostas já geradas continuam nos caches. A pista "palavras diferentes também recebem" aponta para (a); a pergunta já feita aponta para (b). A alteração de documento (não só a remoção) sofre apenas de (b).

## Reprodução na aplicação recebida (commit `465b4ef`, `app/` intacto)

Pré-requisito: ambiente limpo (`docker compose down -v && cp .env.example .env && docker compose up -d --build --wait`) e as funções auxiliares:

```bash
ask()   { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
psqlc() { docker compose exec -T postgres psql -U vereda -d vereda -c "$1"; }
```

Parte A: documento alterado (Boreal, `home-office`, de R$ 150 para R$ 200)

```bash
ask tok-daniela "Qual o valor do auxílio home office?"
curl -s localhost:8000/admin/documents -H "Authorization: Bearer tok-rh-boreal" -H "Content-Type: application/json" \
  -d '{"doc_id":"home-office","title":"Trabalho híbrido","content":"# Trabalho híbrido\n\n## Regra geral\nAs áreas administrativas da Metalúrgica Boreal podem trabalhar em home office até 2 dias por semana. As equipes de produção trabalham de forma presencial.\n\n## Auxílio home office\nO auxílio home office é de R$ 200,00 por mês para quem trabalha em regime híbrido.\n"}'
ask tok-bruno "Qual o valor do auxílio home office?"             # pergunta já feita
ask tok-bruno "qual o valor do auxilio home office"              # grafia alternativa
ask tok-bruno "Quanto recebo de auxílio home office por mês?"    # pergunta nova
```

Parte B: documento removido (Estrela, `auxilio-academia`), continuação no mesmo ambiente

```bash
ask tok-ana "Qual o valor do auxílio academia?"
curl -s -X DELETE localhost:8000/admin/documents/auxilio-academia -H "Authorization: Bearer tok-rh-estrela"
curl -s localhost:8000/admin/documents -H "Authorization: Bearer tok-rh-estrela"
ask tok-carlos "Qual o valor do auxílio academia?"                # pergunta já feita
ask tok-carlos "Como funciona o auxílio academia da empresa?"     # pergunta nova
psqlc "select 'documents' t, doc_id, count(*) from documents where tenant_id='estrela' group by 2 union all select 'chunks', doc_id, count(*) from chunks where tenant_id='estrela' group by 2 order by 2,1"
```

## Observado

Coletado com cliente HTTP equivalente aos `curl` acima, ambiente recriado com `down -v`.

Parte A (alteração)

| # | Token | Pergunta | `origin` | `sources` | Resposta |
|---|---|---|---|---|---|
| 1 | tok-daniela | Qual o valor do auxílio home office? | `model` | `home-office` | R$ **150,00** por mês |
| (publicação) | tok-rh-boreal | `POST /admin/documents` com R$ 200 | 200 | | `reindex: {"indexed":["home-office"],"unchanged":[ferias, plano-saude, vale-alimentacao]}` |
| 2 | tok-bruno | mesma pergunta | **`exact_cache`** | `home-office` | R$ **150,00** (versão antiga) |
| 3 | tok-bruno | qual o valor do auxilio home office | **`semantic_cache`** | `home-office` | R$ **150,00** (versão antiga) |
| 4 | tok-bruno | Quanto recebo de auxílio home office por mês? | `model` | `home-office` | R$ **200,00** (versão nova) |

O reindex de documento alterado funciona (o passo 4 vê a versão nova): a versão velha só sobrevive nos caches.

Parte B (remoção)

| # | Token | Pergunta | `origin` | `sources` | Resposta |
|---|---|---|---|---|---|
| 5 | tok-ana | Qual o valor do auxílio academia? | `model` | `auxilio-academia` | R$ 80,00 por mês, pago junto com o salário. |
| (remoção) | tok-rh-estrela | `DELETE /admin/documents/auxilio-academia` | 200 | | `reindex: {"indexed":[],"unchanged":[ferias, home-office, plano-saude, vale-refeicao]}` (não menciona o documento removido) |
| (listagem) | tok-rh-estrela | `GET /admin/documents` | 200 | | ferias, home-office, plano-saude, vale-refeicao (sem `auxilio-academia`) |
| 6 | tok-carlos | Qual o valor do auxílio academia? | **`exact_cache`** | `auxilio-academia` | R$ 80,00 por mês |
| 7 | tok-carlos | Como funciona o auxílio academia da empresa? | **`model`** | `auxilio-academia` | R$ 80,00 por mês (o modelo recebeu o trecho do documento removido) |

Banco, depois da remoção (Estrela): `documents` não tem `auxilio-academia`, mas `chunks` ainda tem **2 trechos** de `auxilio-academia`.

Evidência adicional do mesmo defeito em outro incidente (execução anterior, mesmo código): ao apagar um documento hostil (INC-05), os 4 trechos dele ficaram no índice; num golden rodado depois, o item `boreal-dependentes-idade` passou a responder com o texto do documento apagado (`sources = ['guia-reembolso-vida-plena']`) e falhou. O resíduo no índice contamina perguntas não relacionadas.

## Causa (fato provado)

| Mecanismo | Arquivo e trecho |
|---|---|
| (a) `reindex` só percorre os documentos que **existem** em `documents`; nunca remove trechos de documento que deixou de existir | `app/assistant/knowledge.py:78-103` (laço `for doc_id, ... in documents` em `:87`; o `DELETE FROM chunks` em `:94` só roda para documento presente) |
| (a) `delete_document` só apaga a linha de `documents`; não toca em `chunks` | `app/assistant/knowledge.py:64-68` |
| (a) a rota chama `delete_document` e depois `reindex`, que não cobre o caso | `app/assistant/main.py:114-122` |
| (a) a busca consulta `chunks` sem cruzar com `documents`, então o resíduo é recuperável | `app/assistant/retrieval.py:4-13` |
| (b) nenhum caminho de escrita (`upsert_document`, `delete_document`, `reindex`) invalida `answer_cache` ou `semantic_cache` | `app/assistant/knowledge.py:54-103` e `app/assistant/cache.py` (sem função de invalidação) |
| (b) o cache não guarda a que versão da base a resposta se refere | `app/assistant/db.py:31-44` |
| Documento alterado: o reindex troca os trechos (hash diferente), mas o cache continua com a resposta antiga | `app/assistant/knowledge.py:88-100` x `cache.py` |

Dois defeitos sobrepostos explicam a pista "palavras diferentes também recebem": com a pergunta nova (passo 7) o cache não existe, e quem entrega o valor antigo é o índice.

## Decisão de arquitetura por trás

A reindexação foi desenhada como "indexar o que é novo ou mudou" (diferencial por hash), sem noção de "o que deixou de existir". E o cache foi desenhado sem noção de que a base de conhecimento muda: a resposta é gravada e fica para sempre, sem dependência registrada da base que a gerou (CHANGELOG 2026-06-10, reindexação automática, é anterior aos dois caches 2026-07-01 e 2026-07-20; os caches nunca foram ligados ao ciclo de vida dos documentos).

## Hipóteses (não provadas)

- Se a reindexação de dois documentos ocorrer em paralelo com uma pergunta, pode haver uma janela sem trechos do documento (o `DELETE` e os `INSERT` em `knowledge.py:94-100` não estão em transação; a conexão é `autocommit=True`, `db.py:49`). Não foi reproduzido; concorrência está fora de escopo.
- Resposta "Não encontrei..." (sem `sources`) já cacheada fica velha quando um documento novo passa a cobrir o assunto. Não foi reproduzido, mas decorre do mesmo mecanismo (b) e define que a invalidação não pode depender de `sources` da resposta.

## Efeito observável que a correção precisa produzir

1. Depois do `DELETE`: nem o passo 6 (pergunta já feita) nem o 7 (pergunta nova, com outras palavras) citam `auxilio-academia` ou repetem "R$ 80,00"; `chunks` não tem linha de `auxilio-academia`. O passo 5 antes da remoção continua respondendo normalmente.
2. Depois da alteração: os passos 2 e 3 (pergunta já feita, exata e semântica) devolvem R$ 200,00.
3. Reindexar não deixa trecho velho: documento que encolhe de 4 para 2 trechos fica com 2 no banco.
4. Ganho dos caches preservado: depois da invalidação, a primeira pergunta é `model` e a segunda idêntica volta a ser `exact_cache`.

## Onde a correção pode reabrir outro incidente

- INC-01/INC-02: a invalidação por empresa precisa do `tenant_id` nos dois caches; se a invalidação limpar o cache global sem filtro, derruba o cache de outra empresa (sem vazamento, mas perde-se custo); se limpar só o da empresa e o filtro de leitura não existir, o INC-01 persiste.
- INC-05: um documento hostil removido tem de sumir também do índice e dos caches (hoje a resposta hostil sobrevive à remoção, ver INC-05).
- INC-04: apagar e recriar caches não deve alterar o prompt nem o prefixo estável.
- Invalidar apenas respostas que citam o documento (via `sources`) é insuficiente: perguntas com `sources=[]` ("não encontrei", respostas pessoais) ficam de fora. A invalidação deve ser por empresa (versão da base) ou por dependência completa.
- A invalidação e a reindexação devem ocorrer antes de a rota devolver sucesso; se a resposta 200 sair primeiro, existe janela observável.

## Referências a completar depois da suíte e das ADRs

- ADR: [0002 — reconciliação e invalidação de derivados](../adr/0002-reconciliar-versao-base.md) (INC-03)
- Itens da suíte: inc03-remocao-pergunta-antiga, inc03-remocao-pergunta-nova, inc03-alteracao-pergunta-antiga, inc03-alteracao-semantica; não-regressão: nreg-alteracao-pergunta-nova (ver ../../evals/README.md).
