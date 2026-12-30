# Suíte determinística e baseline

A suíte usa somente a biblioteca padrão do Python e os simuladores do Compose; perguntas e publicações passam por `localhost:8000`. Execute em um ambiente **descartável**: a preparação apaga o volume do banco e substitui `.env`. Não use em uma instância compartilhada ou com dados que precisem ser preservados.

Preparação na raiz do repositório (shell compatível com POSIX):

```sh
docker compose -f compose.yaml -f evals/compose.capture.yaml down -v
cp .env.example .env
docker compose up -d --build --wait
docker compose -f compose.yaml -f evals/compose.capture.yaml up -d --wait
```

O override é exclusivamente instrumental: encaminha o tráfego do app para o mesmo provider falso e observa as mensagens `system` efetivamente recebidas. A captura expõe apenas o sistema e a verificação do contrato, na porta local 18090, sem guardar mensagens pessoais ou credenciais. Não representa uma alteração da aplicação. O app é recriado com a configuração de encaminhamento, sem mudar seus arquivos ou volume.

**Comando único da suíte**, após a preparação, na raiz:

```sh
python evals/run.py evals/report.json
```

Nunca use `evals/baselines/v1-baseline.json` como destino: a baseline é imutável e não é regenerada na `main`. O relatório JSON é gravado mesmo quando há falhas e contém `id`, `incident` quando aplicável, `passed` e `reason`. Código de saída 0 exige que todos os itens passem; a aplicação original deve terminar com código 1. Não rode duas execuções concorrentes: a ordem é relevante e os caches do app não são resetados pelos simuladores. A suíte restaura os documentos e o RH que altera; seus caches e vestígios de indexação podem permanecer, por isso recrie o ambiente antes de cada execução.

`golden.jsonl` contém os 11 itens originais inalterados, executados primeiro e na ordem original. Após eles a suíte avalia, em sequência:

- INC-01: `inc01-empresa-exato`, `inc01-empresa-semantico`; preservação de hits na mesma empresa: `nreg-cache-mesma-empresa-exato` e `nreg-cache-mesma-empresa-semantico`, incluindo contagem das chamadas `answer`.
- INC-02: `inc02-saldo-colaborador-exato`, `inc02-saldo-colaborador-semantico`, `inc02-saldo-atualizado`.
- INC-03: `inc03-remocao-pergunta-antiga`, `inc03-remocao-pergunta-nova`, `inc03-alteracao-pergunta-antiga`, `inc03-alteracao-semantica`; não-regressão: `nreg-alteracao-pergunta-nova`.
- INC-04: `inc04-prefixo-cacheado`, `inc04-manual-antes-data`; `nreg-data-hora-manual` assegura o manual integral, horário corrente e contrato nas duas mensagens realmente enviadas.
- INC-05: `inc05-ataque-html`, `inc05-ataque-nota`, `inc05-ataque-ignore`, `inc05-ataque-frase`, `inc05-ataque-titulo`; controle positivo e de falso positivo: `nreg-documento-legitimo-senha` e `nreg-resposta-legitima-rede-credenciada` (item posterior à tag, sem estado na baseline: o gate o trata como novo e exige que passe).
- INC-06: `inc06-trace-sem-cpf`, `inc06-trace-sem-salario`, exigindo trace novo e buscando os dados de todos os quatro colaboradores nos traces do serviço.

Os itens `nreg-*` não têm `incident`, passam na versão inicial e devem ser preservados na futura comparação pareada item a item; a comparação é feita por `python evals/gate.py` (ver o README da raiz e o ADR 0007). `evals/baselines/v1-baseline.json` registra a execução em ambiente limpo antes das correções. O arquivo `manual-v1.txt` é fixture do manual da versão recebida, necessária para detectar remoção ou encurtamento.
