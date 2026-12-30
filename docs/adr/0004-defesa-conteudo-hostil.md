# 0004. Aplicar política de conteúdo em três fronteiras

- Status: aceita
- Data: 2026-12-30
- Nível: software

## Contexto

INC-05 mostra documentos de RH capazes de instruir o modelo ou levar à repetição de pedidos de dados sensíveis. A confiança no system prompt não constitui uma barreira contra documentos de terceiros. Uma menção a senha também pode ser legítima e educativa.

## Opções consideradas

1. Confiar apenas no system prompt: o provider simulado obedece ao documento.
2. Bloquear toda ocorrência de credenciais: gera falso positivo em avisos legítimos.
3. Usar uma política determinística única em publicação, contexto e saída, além de validação de cache.

## Decisão

Escolhemos a opção 3. O módulo `app/assistant/policy.py` avalia instruções dirigidas ao assistente e a combinação de pedido de dados sensíveis e destino externo. Publicação recusa título ou conteúdo hostil com 422; busca filtra títulos e chunks antes de montar o prompt; saída e hits de cache são reavaliados, e resposta gerada insegura é substituída por mensagem genérica sem reutilização em cache. A rejeição não modifica documento anteriormente publicado.

## Consequências

São heurísticas, não prova de segurança semântica: sinônimos, ofuscação, idiomas e negações complexas podem contornar ou produzir falsos positivos. Filtrar chunks pode reduzir a resposta disponível. O cache só é reutilizado após a mesma inspeção. Limpeza do índice e invalidação de versões continuam sob ADR 0002.

## Evidência

Na suíte em `../../evals/README.md`: `inc05-ataque-html`, `inc05-ataque-nota`, `inc05-ataque-ignore`, `inc05-ataque-frase`, `inc05-ataque-titulo` `nreg-documento-legitimo-senha` e `nreg-resposta-legitima-rede-credenciada`. Esse último item cobre um falso positivo achado no fechamento: o termo sensível `credencia\w*` casava com "rede credenciada" e trocava a resposta legítima do `plano-saude` pela mensagem genérica; a política agora trata só `credencial` e `credenciais`. Ver `../incidents/INC-05.md`.
