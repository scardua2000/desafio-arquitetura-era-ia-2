# 0002. Reconciliar índice e versionar derivados por empresa

- Status: aceita
- Data: 2026-12-30
- Nível: software

## Contexto

INC-03 demonstra que documentos removidos ainda podem ser recuperados como chunks órfãos, e que respostas antigas sobrevivem nos caches após remoção ou atualização. Respostas sem fontes também dependem da base: invalidar somente por `sources` não é suficiente.

## Opções consideradas

1. Limpar apenas as respostas que citam o documento: perde respostas sem fontes e deixa órfãos.
2. Limpar todos os caches globalmente: afeta empresas não alteradas e não impede escrita antiga concorrente.
3. Reconciliar documentos e chunks e incrementar versão por empresa, limpando fisicamente os dois caches da empresa na mesma transação.

## Decisão

Escolhemos a opção 3. Publicação e remoção bloqueiam a versão da empresa, reconciliam chunks órfãos e substituem integralmente os trechos alterados, incrementam a versão e removem ambas as tabelas de cache da empresa atomicamente. Exato e semântico incluem a versão nas suas consultas e chaves; gravações condicionais verificam a versão sob lock, evitando reinserir dados antigos após uma invalidação. Uma consulta que observe mudança de versão é refeita até três vezes e depois falha com 503.

## Consequências

Publicação bloqueia outras publicações da mesma empresa durante embeddings, o que aumenta latência e pode causar timeout; falha do provider causa rollback da transação. A limpeza por empresa evita penalizar outras empresas. Uma resposta iniciada antes de uma publicação pode ter validado sua versão imediatamente antes do commit e ser entregue depois; o protocolo não garante ordenação física de entrega entre requisições concorrentes. O schema requer volume limpo ou migração planejada com reconstrução do índice.

## Evidência

A suíte em `../../evals/README.md` cobre `inc03-remocao-pergunta-antiga`, `inc03-remocao-pergunta-nova`, `inc03-alteracao-pergunta-antiga`, `inc03-alteracao-semantica` e `nreg-alteracao-pergunta-nova`. Ver `../incidents/INC-03.md`.
