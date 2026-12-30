# 0006. Minimizar dados do colaborador no prompt

- Status: aceita
- Data: 2026-12-30
- Nível: software

## Contexto

INC-06 identificou CPF e salário no contexto enviado ao modelo para perguntas sobre férias e benefícios. Os dados não são necessários para as respostas pessoais atuais, mas ampliam exposição ao provider e à observabilidade.

## Opções consideradas

1. Manter o bloco integral e depender apenas de redação de traces.
2. Omitir CPF e salário do prompt, mantendo os dados úteis para férias e benefícios.

## Decisão

Escolhemos a opção 2: o bloco contém nome, saldo de férias e benefícios, mas não CPF ou salário. A redação no Collector permanece como defesa adicional, não substituto da minimização.

## Consequências

A aplicação não responde perguntas que exijam esses dados pessoais a partir do contexto atual; uma futura funcionalidade precisará de decisão explícita e controles próprios. Nome e demais dados continuam sensíveis e requerem proteção. A classificação pessoal baseada em pronomes permanece limitada.

## Evidência

A suíte em `../../evals/README.md` preserva o golden e testa `inc02-saldo-colaborador-exato`, `inc02-saldo-colaborador-semantico`, `inc02-saldo-atualizado`, `inc06-trace-sem-cpf` e `inc06-trace-sem-salario`. Ver `../incidents/INC-06.md`.
