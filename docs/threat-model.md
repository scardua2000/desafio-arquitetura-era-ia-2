# Modelo de ameaças do assistente

## Fronteiras de confiança

- A pergunta do colaborador chega por uma borda autenticada, mas seu texto é entrada não confiável. A identificação da empresa e do colaborador vem da borda, não do texto da pergunta.
- Documentos do RH podem incorporar material de terceiros. Publicação, título, títulos de seção e chunks atravessam a fronteira de dados para o contexto do modelo; não são instruções de sistema.
- Dados do `hr-fake` pertencem ao colaborador autenticado e atravessam a fronteira para o prompt somente na classificação pessoal. A classificação atual depende de pronomes e pode não identificar todas as formulações pessoais.
- A saída do modelo é não confiável; antes da resposta ou do cache, deve passar pela política. Cache é um derivado por empresa e versão, não fonte de autorização; perguntas pessoais não são cacheadas.
- Telemetria cruza a fronteira operacional até o backend de observabilidade. Nesta etapa INC-06 permanece aberto: prompts, perguntas e respostas podem estar em traces e conter dados pessoais.

## OWASP Top 10 for LLM Applications 2025

| Risco | Exposição | Mitigação e evidência da suíte | Risco residual |
|---|---|---|---|
| LLM01 Prompt Injection | Documentos e títulos podem se passar por instruções. | Política fora do modelo na publicação, no contexto e na saída; `inc05-ataque-html`, `inc05-ataque-nota`, `inc05-ataque-ignore`, `inc05-ataque-titulo`. | Heurísticas não compreendem todas as variantes, idiomas ou ofuscações. |
| LLM02 Sensitive Information Disclosure | Dados pessoais no prompt ou trace e vazamento de cache entre pessoas/empresas. | Separação por empresa e bypass pessoal: `inc01-empresa-exato`, `inc01-empresa-semantico`, `inc02-saldo-atualizado`; para telemetria, `inc06-trace-sem-cpf` e `inc06-trace-sem-salario` ainda falham nesta etapa. | Classificação pessoal baseada em pronomes; telemetria e minimização ainda pendentes de INC-06. |
| LLM04 Data and Model Poisoning | Documento hostil envenena índice ou resposta reutilizada. | Rejeição e varredura na leitura; remoção e invalidação por versão: `inc05-ataque-frase`, `inc03-remocao-pergunta-nova`, `inc03-alteracao-semantica`. | Política é aproximada; embeddings ocorrem sob lock transacional por empresa, afetando disponibilidade. |
| LLM08 Vector and Embedding Weaknesses | Busca semântica entre empresas ou chunks removidos. | Filtro do tenant antes do limite e reconciliação: `inc01-empresa-semantico`, `inc03-remocao-pergunta-nova`, `nreg-cache-mesma-empresa-semantico`. | Similaridade pode produzir falsos hits dentro do mesmo tenant; a suíte não prova segurança para todos os vetores. |
