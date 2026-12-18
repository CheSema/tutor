"""Structured chat gateway shared by OpenAI and OpenRouter, with optional Codex."""

import json
import logging
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from vocab_tutor.ai.prompts import DECK_SCOPE
from vocab_tutor.decks.formats import GenerationError, RetryableGenerationError

LOGGER = logging.getLogger(__name__)

ENDPOINTS = {
    "openai": "https://api.openai.com/v1/chat/completions",
    "openrouter": "https://openrouter.ai/api/v1/chat/completions",
}


class ChatClient:
    def __init__(self, key, model, provider, codex=None):
        self.key = key
        self.model = model
        self.provider = provider
        self.codex = codex

    def request(self, messages, schema_name: str, schema, *,
                 max_completion_tokens: int = 3200, timeout: int = 25, alternative=None):
        if self.key.startswith("sk-or-") != (self.provider == "openrouter"):
            raise GenerationError("The configured AI key belongs to a different provider.")
        result_schemas = [schema, {"type": "null"}]
        if alternative is not None:
            result_schemas.insert(0, alternative)
        scope_schema = {
            "type": "object",
            "properties": {
                "status": {"type": "string", "enum": ["deck", "outside_deck"]},
                "result": {"anyOf": result_schemas},
            },
            "required": ["status", "result"],
            "additionalProperties": False,
        }
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": f"{DECK_SCOPE} Return status deck for a valid operation. "
                 + messages[0]["content"]},
                *messages[1:],
            ],
            "max_completion_tokens": max_completion_tokens,
            "response_format": {"type": "json_schema", "json_schema": {
                "name": schema_name, "strict": True, "schema": scope_schema,
            }},
        }
        if self.codex is not None:
            try:
                result = self._deck_result(self.codex.request(body["messages"], scope_schema))
            except RetryableGenerationError:
                LOGGER.info("Tutor Codex unavailable for %s, using %s", schema_name, self.provider)
            else:
                LOGGER.info("Tutor Codex completed %s", schema_name)
                return result
        if self.provider == "openai":
            body["store"] = False
        else:
            body["provider"] = {"require_parameters": True, "data_collection": "deny"}
        req = Request(
            ENDPOINTS[self.provider],
            data=json.dumps(body).encode(),
            headers={"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urlopen(req, timeout=timeout) as response:
                payload = json.load(response)
            content = payload["choices"][0]["message"]["content"]
            result = json.loads(content)
        except HTTPError as exc:
            if exc.code in (401, 403):
                raise GenerationError("The AI connection needs an administrator to check its key.") from None
            if exc.code == 429:
                raise GenerationError("The AI provider reached its quota or rate limit. Try later.") from None
            if exc.code >= 500 or exc.code == 408:
                raise RetryableGenerationError("The AI service timed out. Try again.") from None
            raise GenerationError("The AI service could not generate a deck. Try again.") from None
        except (URLError, TimeoutError, ValueError, KeyError, TypeError, IndexError):
            raise RetryableGenerationError("The AI service did not return a usable deck. Try again.") from None
        return self._deck_result(result)

    @staticmethod
    def _deck_result(result):
        if isinstance(result, dict) and set(result) == {"status", "result"}:
            if result.get("status") == "outside_deck" and result.get("result") is None:
                raise GenerationError("Tutor creates and edits vocabulary decks. Send a topic, a word list, or a deck edit.")
            if result.get("status") == "deck" and isinstance(result.get("result"), dict):
                return result["result"]
        raise RetryableGenerationError("The AI service did not return a usable deck. Try again.")
