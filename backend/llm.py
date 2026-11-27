"""LLM access layer. Only this module (and mock_llm) talk to a language model.

Everything else calls `get_llm().generate_json(prompt, Schema, task=..., data=...)` and receives a
validated Pydantic object. The prompt is the ONLY thing Gemini sees; `task` and `data` exist so the
offline mock provider can produce deterministic output without parsing prompts.

Reliability (important on shared/free Gemini capacity):
* every request has a hard timeout (GEMINI_TIMEOUT_SECONDS);
* several API keys can be configured (GEMINI_API_KEY + GEMINI_API_KEYS_FALLBACK); a key that is
  rate-limited, out of quota or rejected is skipped for a while and the next key is used;
* a model that times out, returns 503/504 or is retired (404) is put on a cooldown and the call
  moves down GEMINI_FALLBACK_MODELS immediately;
* a background health loop re-probes cooled-down models so the primary comes back automatically.

This is the GENERATION side of the RAG pipeline. Retrieval never happens here.
"""
from __future__ import annotations

import asyncio
import logging
import random
import re
import time
from typing import Any, Optional, Type, TypeVar

from fastapi import HTTPException, status
from pydantic import BaseModel

from .config import settings

log = logging.getLogger("gapfinder.llm")
T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    """A model call failed after retries or returned unusable output."""


class LLMUnavailable(LLMError):
    """No provider is configured (missing API key)."""


def _status_code(exc: Exception) -> Optional[int]:
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    try:
        return int(code) if code is not None else None
    except (TypeError, ValueError):
        return None


def _is_congestion(exc: Exception) -> bool:
    """Overloaded / slow: 503, 504, client timeouts, 'high demand'."""
    if _status_code(exc) in (503, 504):
        return True
    if "timeout" in type(exc).__name__.lower() or isinstance(exc, (asyncio.TimeoutError, TimeoutError)):
        return True
    msg = str(exc).lower()
    return any(k in msg for k in ("deadline", "timeout", "timed out", "high demand", "overloaded", "unavailable"))


def _model_gone(exc: Exception) -> bool:
    """404 / 'no longer available' -> this key cannot use the model at all."""
    msg = str(exc).lower()
    return _status_code(exc) == 404 or "no longer available" in msg


def _key_rejected(exc: Exception) -> bool:
    """401/403 or an explicit invalid-key message: the key itself is the problem."""
    msg = str(exc).lower()
    return _status_code(exc) in (401, 403) or "api key not valid" in msg or "api_key_invalid" in msg or "permission_denied" in msg


def _quota_hit(exc: Exception) -> bool:
    msg = str(exc).lower()
    return _status_code(exc) == 429 or "resource_exhausted" in msg or "quota" in msg


def _strip_fences(text: str) -> str:
    text = text.strip()
    m = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, flags=re.S)
    return m.group(1) if m else text


def _mask(key: str) -> str:
    return f"key#{key[-4:]}" if len(key) >= 8 else "key"


class GeminiLLM:
    name = "gemini"

    def __init__(self) -> None:
        if not settings.GEMINI_API_KEYS:
            raise LLMUnavailable("GEMINI_API_KEY is not set")
        from google import genai  # imported lazily so mock mode needs no network
        from google.genai import types

        self._types = types
        opts = types.HttpOptions(timeout=int(settings.GEMINI_TIMEOUT_SECONDS * 1000))
        self._keys = list(settings.GEMINI_API_KEYS)
        self._clients = [genai.Client(api_key=k, http_options=opts) for k in self._keys]
        self._sem = asyncio.Semaphore(settings.LLM_CONCURRENCY)
        self.model = settings.GEMINI_MODEL
        self.last_model = settings.GEMINI_MODEL
        self.last_key = 0
        self._cooldown_until: dict[str, float] = {}
        self._cooldown_reason: dict[str, str] = {}
        self._key_cooldown_until: dict[int, float] = {}
        self._key_cooldown_reason: dict[int, str] = {}

    # ---- model selection ---------------------------------------------------------------------

    def _model_chain(self) -> list[str]:
        chain = [self.model]
        for m in settings.GEMINI_FALLBACK_MODELS:
            if m and m not in chain:
                chain.append(m)
        return chain

    def _pick_model(self, exclude: set[str]) -> Optional[str]:
        """First model not yet tried in this call, preferring ones that are not cooling down."""
        now = time.time()
        candidates = [m for m in self._model_chain() if m not in exclude]
        if not candidates:
            return None
        available = [m for m in candidates if self._cooldown_until.get(m, 0.0) <= now]
        return (available or candidates)[0]

    def _trip(self, model: str, reason: str, seconds: Optional[float] = None) -> None:
        secs = seconds if seconds is not None else settings.GEMINI_COOLDOWN_SECONDS
        self._cooldown_until[model] = time.time() + secs
        self._cooldown_reason[model] = reason[:160]
        log.warning("Model %s put on cooldown for %.0fs: %s", model, secs, reason[:160])

    def _clear(self, model: str) -> None:
        if self._cooldown_until.pop(model, None) is not None:
            self._cooldown_reason.pop(model, None)
            log.info("Model %s is responsive again; cooldown cleared", model)

    # ---- key selection -----------------------------------------------------------------------

    def _pick_key(self, exclude: set[int]) -> Optional[int]:
        now = time.time()
        candidates = [i for i in range(len(self._keys)) if i not in exclude]
        if not candidates:
            return None
        available = [i for i in candidates if self._key_cooldown_until.get(i, 0.0) <= now]
        return (available or candidates)[0]

    def _trip_key(self, idx: int, reason: str, seconds: float) -> None:
        self._key_cooldown_until[idx] = time.time() + seconds
        self._key_cooldown_reason[idx] = reason[:160]
        log.warning("API %s skipped for %.0fs: %s", _mask(self._keys[idx]), seconds, reason[:160])

    def status(self) -> dict[str, Any]:
        now = time.time()
        return {
            "provider": "gemini",
            "primary": self.model,
            "last_used": self.last_model,
            "chain": self._model_chain(),
            "cooldown": {
                m: {"seconds_left": int(t - now), "reason": self._cooldown_reason.get(m, "")}
                for m, t in self._cooldown_until.items()
                if t > now
            },
            "keys": {
                "configured": len(self._keys),
                "last_used": _mask(self._keys[self.last_key]),
                "cooldown": {
                    _mask(self._keys[i]): {"seconds_left": int(t - now), "reason": self._key_cooldown_reason.get(i, "")}
                    for i, t in self._key_cooldown_until.items()
                    if t > now
                },
            },
        }

    # ---- request plumbing --------------------------------------------------------------------

    def _config(self, schema: Optional[Type[BaseModel]], temperature: float, model: str, timeout_s: Optional[float] = None):
        types = self._types
        kwargs: dict[str, Any] = {"temperature": temperature}
        if schema is not None:
            kwargs["response_mime_type"] = "application/json"
            kwargs["response_schema"] = schema
        if model.startswith("gemini-2.5"):
            if settings.GEMINI_THINKING_BUDGET >= 0:  # token budget; 0 = fastest
                kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=settings.GEMINI_THINKING_BUDGET)
        elif model.startswith("gemini-") and settings.GEMINI_THINKING_LEVEL:
            kwargs["thinking_config"] = types.ThinkingConfig(thinking_level=settings.GEMINI_THINKING_LEVEL)
        if timeout_s:
            kwargs["http_options"] = types.HttpOptions(timeout=int(timeout_s * 1000))
        return types.GenerateContentConfig(**kwargs)

    async def _call(self, prompt: str, schema: Optional[Type[BaseModel]], temperature: float) -> Any:
        errors: list[str] = []
        for pass_no in range(2):
            tried_models: set[str] = set()
            while True:
                async with self._sem:
                    # Choose the model only now, once we hold a slot: a model that another request just
                    # found to be congested is skipped instead of waited on.
                    model = self._pick_model(tried_models)
                    if model is None:
                        break
                    tried_models.add(model)
                    config = self._config(schema, temperature, model)
                    tried_keys: set[int] = set()
                    next_model = False
                    while not next_model:
                        key_idx = self._pick_key(tried_keys)
                        if key_idx is None:
                            break  # every key failed for this model -> try the next model
                        tried_keys.add(key_idx)
                        try:
                            resp = await self._clients[key_idx].aio.models.generate_content(model=model, contents=prompt, config=config)
                            self.last_model = model
                            self.last_key = key_idx
                            self._clear(model)
                            if model != self.model:
                                log.info("Answered with fallback model %s (primary %s cooling down)", model, self.model)
                            return resp
                        except Exception as exc:  # noqa: BLE001 - classified below
                            short = f"{type(exc).__name__}: {str(exc)}".replace("\n", " ")[:200]
                            errors.append(f"{model}/{_mask(self._keys[key_idx])}: {short}")
                            if _model_gone(exc):
                                self._trip(model, short, seconds=6 * 3600)
                                next_model = True
                            elif _key_rejected(exc):
                                self._trip_key(key_idx, short, seconds=6 * 3600)  # try the next key
                            elif _quota_hit(exc):
                                if len(self._keys) > 1:
                                    self._trip_key(key_idx, short, seconds=90)  # rate limit / quota -> next key
                                else:
                                    wait = 4 + random.random() * 3
                                    log.warning("%s rate-limited; retrying in %.1fs", model, wait)
                                    await asyncio.sleep(wait)
                                    tried_keys.discard(key_idx)  # one retry on the same key
                                    if errors.count(errors[-1]) > 1:
                                        next_model = True
                            elif _is_congestion(exc):
                                self._trip(model, short)
                                next_model = True
                            else:
                                log.warning("%s failed: %s", model, short)
                                next_model = True
            if pass_no == 0:
                await asyncio.sleep(2)
        raise LLMError("Gemini request failed on every configured model and key. " + " | ".join(errors[-3:]))

    async def generate_json(
        self,
        prompt: str,
        schema: Type[T],
        *,
        task: str = "",
        data: Optional[dict] = None,
        temperature: float = 0.3,
    ) -> T:
        resp = await self._call(prompt, schema, temperature)
        parsed = getattr(resp, "parsed", None)
        if isinstance(parsed, schema):
            return parsed
        text = getattr(resp, "text", "") or ""
        try:
            return schema.model_validate_json(_strip_fences(text))
        except Exception as exc:  # noqa: BLE001
            raise LLMError(f"Model returned invalid JSON for {task or schema.__name__}: {exc}") from exc

    async def generate_text(
        self, prompt: str, *, task: str = "", data: Optional[dict] = None, temperature: float = 0.3
    ) -> str:
        resp = await self._call(prompt, None, temperature)
        return (getattr(resp, "text", "") or "").strip()

    # ---- background health -------------------------------------------------------------------

    async def probe(self, model: str, timeout_s: float = 25.0) -> bool:
        """Tiny request to see whether a model answers quickly. Trips or clears its cooldown."""
        t0 = time.time()
        key_idx = self._pick_key(set()) or 0
        try:
            async with self._sem:
                await self._clients[key_idx].aio.models.generate_content(
                    model=model, contents="Reply with the single word: ready", config=self._config(None, 0.0, model, timeout_s)
                )
            self._clear(model)
            log.info("Probe %s ok in %.1fs", model, time.time() - t0)
            return True
        except Exception as exc:  # noqa: BLE001
            short = f"{type(exc).__name__}: {str(exc)}".replace("\n", " ")[:200]
            if _key_rejected(exc):
                self._trip_key(key_idx, short, seconds=6 * 3600)
            else:
                self._trip(model, short, seconds=6 * 3600 if _model_gone(exc) else None)
            return False

    async def probe_keys(self) -> dict[str, bool]:
        """Startup check: can each configured key reach the API at all? (cheap model-list call)"""
        results: dict[str, bool] = {}
        for i, client in enumerate(self._clients):
            try:
                pager = await client.aio.models.list(config={"page_size": 1})
                async for _ in pager:
                    break
                results[_mask(self._keys[i])] = True
            except Exception as exc:  # noqa: BLE001
                short = f"{type(exc).__name__}: {str(exc)}".replace("\n", " ")[:200]
                results[_mask(self._keys[i])] = False
                if _key_rejected(exc) or _status_code(exc) == 400:
                    self._trip_key(i, short, seconds=6 * 3600)
                log.warning("API %s failed the startup check: %s", _mask(self._keys[i]), short)
        return results

    async def health_loop(self) -> None:
        """At startup and then every cooldown period: probe the primary (and any cooled-down model)."""
        first = True
        while True:
            try:
                if first and len(self._keys) > 1:
                    await self.probe_keys()
                now = time.time()
                for m in self._model_chain():
                    if first and m == self.model or self._cooldown_until.get(m, 0.0) > now:
                        await self.probe(m)
            except Exception as exc:  # noqa: BLE001
                log.warning("Health loop error: %s", exc)
            first = False
            await asyncio.sleep(settings.GEMINI_COOLDOWN_SECONDS)


_llm_singleton = None


def get_llm():
    """Return the configured provider (Gemini, or the offline mock when LLM_PROVIDER=mock)."""
    global _llm_singleton
    if _llm_singleton is None:
        if settings.LLM_PROVIDER == "mock":
            from .mock_llm import MockLLM

            _llm_singleton = MockLLM()
        else:
            _llm_singleton = GeminiLLM()
    return _llm_singleton


def require_llm():
    """FastAPI-friendly accessor: turns a missing key into a clear 503 instead of a crash."""
    try:
        return get_llm()
    except LLMUnavailable as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            f"Quiz generation is not configured on this server ({exc}). Add GEMINI_API_KEY to the server environment.",
        ) from exc


def llm_http_error(exc: Exception) -> HTTPException:
    log.error("LLM failure: %s", exc)
    return HTTPException(status.HTTP_502_BAD_GATEWAY, f"The question generator did not respond: {exc}")
