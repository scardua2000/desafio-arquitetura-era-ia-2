# 0001. Isolar caches por empresa e não cachear dados pessoais

- Status: aceita
- Data: 2026-12-30
- Nível: software

## Contexto

INC-01 demonstra resposta da Estrela servida à Boreal nos caches exato e semântico. INC-02 demonstra saldo de Ana servido a Carlos e saldo obsoleto após alteração no RH. O prompt inclui o bloco do colaborador quando há pergunta pessoal e dados do RH; a lista de fontes da resposta não é um indicador confiável desse bloco.

## Opções consideradas

1. Manter cache global e confiar na busca isolada: não protege hits anteriores à busca.
2. Usar chave por empresa e colaborador: ainda retorna dados pessoais antigos após alteração no RH.
3. Isolar por empresa e não consultar nem gravar cache para perguntas pessoais: preserva compartilhamento de políticas e consulta o RH novamente.

## Decisão

Escolhemos a opção 3. A chave exata é `(tenant_id, cache_key)` e o semântico filtra `tenant_id` no banco antes do `LIMIT`. A classificação pessoal e a obtenção do colaborador ocorrem antes de qualquer consulta; perguntas classificadas pessoais nunca usam cache, mesmo se o RH não retornar colaborador. Portanto nenhum prompt com bloco de colaborador gera entrada de cache. Perguntas de política continuam compartilháveis por empresa.

## Consequências

Perguntas pessoais geram novas chamadas ao RH e ao modelo. A classificação atual usa pronomes e não cobre toda forma linguística; ela deve evoluir junto com a decisão de incluir dados pessoais no prompt. O schema mudou: em ambiente descartável use volume limpo; não é uma migração de produção, e caches antigos sem tenant não podem ser atribuídos com segurança. A invalidação por mudança de base é tratada separadamente no INC-03.

## Evidência

Após preparação limpa descrita em `../../evals/README.md`, execute a suíte para um relatório novo. Os itens `inc01-empresa-exato`, `inc01-empresa-semantico`, `inc02-saldo-colaborador-exato`, `inc02-saldo-colaborador-semantico` e `inc02-saldo-atualizado` cobrem isolamento e atualização. `nreg-cache-mesma-empresa-exato` e `nreg-cache-mesma-empresa-semantico` exigem origin de cache e nenhuma nova chamada `answer` em `/admin/calls`. Ver também `../incidents/INC-01.md` e `../incidents/INC-02.md`.
