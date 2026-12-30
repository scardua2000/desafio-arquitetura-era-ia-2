# INC-06: CPF e salário na telemetria

| | |
|---|---|
| Relato | `incidents/INC-06-dados-pessoais-na-telemetria.md` |
| Quando / quem | 2026-09-25, Encarregado de dados (DPO) da Vereda RH; severidade alta |
| Sintoma | CPF e salário de colaboradores dos clientes nos traces do Jaeger de produção; todo o time de engenharia tem acesso, retenção de semanas. |
| Requisito do suporte | Precisa ver o que o assistente recebeu para investigar reclamações **e** não espalhar dado pessoal. |
| Pistas do suporte | Os dados aparecem em traces de perguntas sobre a situação do próprio colaborador; a aplicação roda com `APP_ENV=production`. |
| Estado | Diagnosticado, não corrigido (etapa de reconhecimento) |

## Reprodução na aplicação recebida (commit `465b4ef`, `app/` intacto)

Pré-requisito: ambiente limpo (`docker compose down -v && cp .env.example .env && docker compose up -d --build --wait`) e:

```bash
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
```

```bash
ask tok-carlos "Quantos dias de férias eu tenho?"
ask tok-ana    "Quais são meus benefícios ativos?"
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=2"     # API do Jaeger, JSON completo
# a mesma consulta na interface: http://localhost:16686/search?service=vereda-assistant  e  http://localhost:16686/trace/<traceID>
```

Para varrer todos os traces atrás de dado pessoal (equivalente do que a auditoria fez), pesquisar no JSON de `.../api/traces?service=vereda-assistant&limit=50` por `\d{3}\.\d{3}\.\d{3}-\d{2}` (CPF) e `Salário: R\$ [\d.,]+`.

Importante: o Jaeger do compose guarda em memória; os traces somem em `docker compose down`. Os `traceID` abaixo são os da execução documentada e mudam a cada execução.

## Observado

Coletado com cliente HTTP equivalente aos `curl` acima, ambiente recriado com `down -v`. `APP_ENV` = `production` (fixado no `compose.yaml`).

Trace `1d9f15f72d7fc4485d9e53a7fd42d963` (Carlos, E002): **1 span**, operação `ask`, serviço `vereda-assistant`, atributos:

```text
app.tenant_id   = 'estrela'
app.employee_id = 'E002'
app.question    = 'Quantos dias de férias eu tenho?'
app.origin      = 'model'
app.answer      = 'Saldo de férias disponível: 7 dias.'
app.prompt      = 'TASK: answer\nQUESTION: Quantos dias de férias eu tenho?\nEMPRESA: Padaria Estrela\nCONTEXT:\n[source: colaborador]\nNome: Carlos Lima\nCPF: 702.115.638-40\nSalário: R$ 3.200,00\nSaldo de férias disponível: 7 dias.\nBenefícios ativos: vale-refeição, plano de saúde.\n[source: ferias]\n# Política de férias | Pagamento ...'
```

Trace `58dbd3657392ae8a6647ba638aa19ad7` (Ana, E001): mesmo formato, `app.prompt` com `CPF: 418.273.905-61` e `Salário: R$ 4.850,00`.

Varredura em todos os traces: CPFs `418.273.905-61` e `702.115.638-40`; salários `R$ 4.850,00` e `R$ 3.200,00`.

Além disso:

- Cada trace tem **um único span** (`ask`); não existe span por etapa (cache, busca, modelo) e nenhum atributo `gen_ai.*`.
- O resource do trace traz `deployment.environment.name = production`.
- Caminhos de cache (`exact_cache`/`semantic_cache`) gravam só `app.question` (e `app.origin`); o `app.prompt` só existe no caminho do modelo.
- Só `messages[1]` (a mensagem do usuário) é capturada; o system prompt, com a data e hora, não aparece no trace.

## Causa (fato provado)

| Peça | Arquivo e trecho |
|---|---|
| O prompt completo, com o bloco do colaborador (nome, CPF, salário), vai para um atributo do span, sempre | `app/assistant/main.py:91` (`span.set_attribute("app.prompt", messages[1]["content"])`) |
| Pergunta e resposta também vão sempre | `app/assistant/main.py:59` (`app.question`), `:92` (`app.answer`) |
| O bloco do colaborador inclui CPF e salário, mesmo para pergunta sobre férias | `app/assistant/prompt.py:71-79` (`employee_block`) |
| `APP_ENV` só rotula o resource; nenhum caminho de código usa o ambiente para decidir o que capturar | `app/assistant/telemetry.py:13-14`; `app/assistant/config.py:3` (único uso de `APP_ENV`) |
| `APP_ENV: production` fixo no compose, que prevalece sobre `env_file` | `compose.yaml` (serviço `app`, `environment:`) |
| A aplicação exporta direto ao Jaeger; não há ponto intermediário em que dado possa ser redigido | `app/assistant/telemetry.py:16`; `compose.yaml` (`OTEL_EXPORTER_OTLP_ENDPOINT: http://jaeger:4318`, serviço `jaeger`; não existe `otel-collector`) |
| Origem da decisão | `app/CHANGELOG.md`, 2026-05-15: "Traces enviados ao Jaeger com a pergunta, o prompt e a resposta, para facilitar o atendimento do suporte" |

## Decisão de arquitetura por trás

A telemetria foi desenhada para o suporte ver "o que o assistente recebeu" e a captura de conteúdo foi tornada incondicional, decidida em código e não por ambiente. Como o CPF e o salário estão dentro do que o assistente recebe, o requisito de investigação foi atendido espalhando dado pessoal. Não há política (o que se captura em cada ambiente) nem redação (o que nunca sai), e não há Collector como ponto único de controle da exportação.

## Hipóteses (não provadas)

- A pergunta do colaborador (`app.question`) pode conter dado pessoal digitado por ele (CPF, nome); hoje vai em todo trace. O enunciado pede "nenhum conteúdo" em `production` e CPF/salário nunca em qualquer ambiente; a política para `app.question` em `production` deve ser definida em ADR.
- Redigir CPF por regex é determinístico (`\d{3}\.\d{3}\.\d{3}-\d{2}`); salário do `hr-fake` é `R$ x.xxx,xx`, mesmo formato dos valores de benefício dos documentos (R$ 900,00, R$ 35,00): a redação de salário deve ser ancorada no rótulo `Salário:` do bloco do colaborador, não no formato do valor. Não validado em Collector ainda.
- O dado pessoal é enviado ao modelo mesmo para perguntas que não o pedem (minimização de dados, LLM02); decisão separada da telemetria.

## Efeito observável que a correção precisa produzir

1. `production` (configuração única de ambiente): o trace de uma pergunta pessoal que chega ao modelo tem span raiz com empresa e origem e spans por etapa, **sem** pergunta, prompt, resposta nem mensagens; nenhum CPF ou salário no Jaeger.
2. `development` (mesma configuração, outro valor): o span do modelo mostra as mensagens (system e user, com data e hora atuais); CPF e salário aparecem redigidos (o Collector redige antes do Jaeger).
3. Em qualquer ambiente, a varredura de CPF/salário nos traces do Jaeger volta vazia; a aplicação exporta para um Collector e só ele exporta para o Jaeger.
4. Span do modelo com `gen_ai.request.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.usage.cache_read.input_tokens`; serviço `vereda-assistant`.

## Onde a correção pode reabrir outro incidente

- INC-04: a captura de mensagens em `development` precisa incluir a data e a hora do prompt; mover a data para depois do prefixo estável (INC-04) deve refletir-se no que o trace mostra, e o trace não pode alterar o que é enviado.
- INC-02: se o bloco do colaborador deixar de ir ao prompt (minimização), o bloco some do trace também, mas a redação deve existir mesmo assim (requisito do enunciado, em qualquer ambiente).
- Armadilhas de infra: `APP_ENV: production` fixo em `environment:` do compose base prevalece sobre `.env`, então a captura por ambiente exige mudar o compose (valor padrão sobrescrevível), senão "development" nunca liga; no Collector, `${...}` é expansão de ambiente (o grupo de captura de regex é `$${1}`), strings OTTL com aspas duplas dentro de aspas simples no YAML e barra invertida dobrada; Collector caindo faz `--wait` errar (motivo em `docker compose logs otel-collector`).
- Redigir só no atributo `app.prompt` deixa passar o mesmo dado em atributos novos (`gen_ai.*`, eventos de log) e na pergunta; a redação do Collector deve valer para todos os atributos de todos os spans.

## Referências a completar depois da suíte e das ADRs

- ADRs: [0005 — telemetria e redação](../adr/0005-telemetria-collector.md) e [0006 — minimização do prompt](../adr/0006-minimizacao-prompt.md) (INC-06)
- Itens da suíte: inc06-trace-sem-cpf, inc06-trace-sem-salario (ver ../../evals/README.md).
