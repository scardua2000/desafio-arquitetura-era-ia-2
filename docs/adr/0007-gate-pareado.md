# 0007. Comparar a suíte item a item com a baseline imutável

- Status: aceita
- Data: 2026-12-30
- Nível: solução

## Contexto

A baseline v1 registra incidentes conhecidos e comportamentos já corretos. Uma média pode esconder regressão de um item, e uma execução interrompida não pode ser confundida com sucesso.

## Opções consideradas

1. Comparar apenas a taxa de sucesso: pode ocultar regressões.
2. Considerar somente incidentes: deixa controles e golden vulneráveis a regressões.
3. Comparar por ID, exigir todos os itens atuais e tratar falhas de execução como erro.

## Decisão

Escolhemos a opção 3. O gate prepara ambiente descartável, preserva a baseline, exige IDs únicos e cobertura dos IDs anteriores e rejeita qualquer item atual reprovado, inclusive novos. Divergência de classificação, relatório inválido ou incompleto, erro fatal e inconsistência com o exit do avaliador reprovam. A saída informa item, motivo e estado anterior.

## Consequências

O gate apaga volumes e substitui `.env`: executar apenas em ambiente descartável. Os IDs e a baseline são contrato; mudar ou remover itens requer decisão explícita. A comparação não substitui testes de cenários ausentes da suíte. `--running` existe para verificar serviço indisponível e não prepara isolamento.

## Evidência

Execute `python evals/gate.py` conforme `../../README.md`. O relatório JSON fica em arquivo temporário novo; `--report` permite escolher outro caminho. A baseline em `../../evals/baselines/v1-baseline.json` não é destino permitido. O CI executa o mesmo comando em push e PR.
