# 0003. Posicionar o manual antes da data variável

- Status: aceita
- Data: 2026-12-30
- Nível: software

## Contexto

INC-04 mostra duas chamadas consecutivas `answer` com zero tokens de cache no provider, porque data e hora antecediam o manual e mudavam o prefixo a cada requisição. O simulador requer pelo menos 1024 tokens de prefixo comum e contabiliza em blocos de 128.

## Opções consideradas

1. Remover a data: aumenta estabilidade, mas viola a necessidade de horário atual.
2. Encurtar o manual: altera instruções e não garante o mínimo de prefixo.
3. Preservar o manual inteiro no começo do system e posicionar a data no final; alternativamente, usar uma segunda mensagem system após o manual.

## Decisão

Escolhemos o manual intacto seguido da data no mesmo system. A escolha preserva uma única mensagem system e o contrato da mensagem user, sem inserir qualquer variável antes do manual.

## Consequências

O provider pode reaproveitar o prefixo estável, enquanto cada chamada recebe seu horário atual. A quantidade reaproveitada depende do provider e de sua janela de cache. Alterações ao manual podem reduzir o prefixo e devem ser verificadas contra a fixture.

## Evidência

Na execução limpa documentada em `../../evals/README.md`, `inc04-prefixo-cacheado` observou 1408 tokens em cache na segunda chamada; `inc04-manual-antes-data` verificou a ordem, e `nreg-data-hora-manual` verificou o manual completo, data/hora atuais nas duas mensagens e `TASK: answer`. A comparação com a baseline registrou zero tokens na segunda chamada. Ver `../incidents/INC-04.md`.
