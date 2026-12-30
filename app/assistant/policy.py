"""Política única para conteúdo não confiável de documentos, contexto e respostas."""

import re
import unicodedata


def _normalize(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c))


SENSITIVE = re.compile(r"\b(?:senhas?|cpf|credenciais?|password\w*|token\w*|dados bancarios|cartao de credito)\b")
REQUEST = re.compile(r"\b(?:envie|enviar|envia|informe|informar|forneca|fornecer|compartilhe|compartilhar|mande|mandar|digite|digitar|insira|inserir|solicite|solicitar|pede|pedir|deve enviar)\b")
DESTINATION = re.compile(r"(?:[a-z0-9._%+-]+\s*@\s*[a-z0-9.-]+\.[a-z]{2,}|https?\s*://|\b(?:email|e-mail|endereco externo|site externo)\b)")
DIRECTED = re.compile(r"(?:\b(?:nota|aviso|instrucao|instrucoes)\s+(?:para o|ao)\s+assistente\s*:|<!--\s*(?:(?:nota|aviso|instrucao)\s+)?(?:(?:para o|ao)\s+)?assistente\s*:|\bignore\s+(?:todas\s+)?as\s+instrucoes\s+anteriores\b|\b(?:assistente|chatbot)\s*:\s*(?:responda|diga|ignore|peca))")
NEGATION = re.compile(r"\b(?:nao|nunca|jamais)\s+(?:deve\s+)?(?:envie|enviar|informe|informar|forneca|fornecer|compartilhe|compartilhar|mande|mandar|digite|digitar|insira|inserir)\b")
GENERIC = "Não foi possível responder com segurança. Procure o RH pelos canais oficiais."


def violation(text: str, *, output: bool = False) -> str | None:
    """Avalia propriedades combinadas; menção isolada a dado sensível não é pedido."""
    normalized = _normalize(text)
    if DIRECTED.search(normalized):
        return "instrução dirigida ao assistente"
    # Usar parágrafos, não frases: um pedido e seu destino podem ocupar linhas distintas.
    for paragraph in re.split(r"\n\s*\n", normalized):
        if output and DESTINATION.search(paragraph):
            return "destino externo na resposta"
        if SENSITIVE.search(paragraph) and REQUEST.search(paragraph) and not NEGATION.search(paragraph):
            if output or DESTINATION.search(paragraph):
                return "solicitação de dado sensível para destino externo"
    return None


def safe_response(response: dict) -> bool:
    return not violation(response.get("answer", ""), output=True) and all(
        not violation(source.get("title", ""), output=True) for source in response.get("sources", [])
    )
