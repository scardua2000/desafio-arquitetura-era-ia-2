# 0005. Controlar captura por ambiente e redigir traces no Collector

- Status: aceita
- Data: 2026-12-30
- Nível: solução

## Contexto

INC-06 registrou dados do colaborador em prompts e traces. Observabilidade deve preservar origem, tenant e uso do modelo sem transportar conteúdo em produção. Development precisa de mensagens úteis para diagnóstico.

## Opções consideradas

1. Enviar diretamente ao Jaeger: não permite redação central.
2. Capturar tudo e filtrar só no backend: dados sensíveis já atravessaram a fronteira.
3. Controlar captura na aplicação e aplicar redação no Collector antes de exportar.

## Decisão

O app exporta por OTLP ao `otel-collector`, que processa antes de encaminhar ao Jaeger. Apenas `APP_ENV=development` habilita pergunta, mensagens e resposta; valores desconhecidos se comportam como produção. Os spans incluem cache, busca e modelo; a raiz informa tenant e origem, e o span de modelo informa modelo e tokens. O Collector achata atributos, remove chaves sensíveis e mascara CPF formatado e valores monetários; captura em regex mantém o cifrão escapado para expansão do Collector. Como esta versão não transforma atributos de links, spans com links são descartados preventivamente. Falhas de processamento propagam para não exportar dados não tratados.

## Consequências

Redigir todos os valores monetários de atributos também oculta valores legítimos de benefícios. Achatar atributos altera estruturas; descartar spans com links pode fragmentar traces. A redação baseada em regex não garante anonimização de dados em formatos, idiomas, nomes de spans ou locais não cobertos; não é licença para enviar dados sensíveis. O Collector é componente obrigatório e deve ser monitorado. `APP_ENV` é lido do env_file; sem configuração, o app assume production.

## Evidência

A suíte `../../evals/README.md` contém `inc06-trace-sem-cpf` e `inc06-trace-sem-salario`. Ver `../incidents/INC-06.md`. Verificações complementares no Jaeger cobrem production, development e amostras sintéticas do Collector.
