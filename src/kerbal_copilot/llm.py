"""OpenRouter client: free-model discovery, fallbacks, daily budget, Groq backup."""
import logging
import time

import httpx
from openai import APIConnectionError, APIStatusError, OpenAI, RateLimitError

from .config import settings

log = logging.getLogger(__name__)
OPENROUTER_URL = "https://openrouter.ai/api/v1"
GROQ_URL = "https://api.groq.com/openai/v1"
REFRESH_SECONDS = 6 * 3600


class BudgetExceeded(RuntimeError):
    pass


_clients: dict[tuple[str, str], OpenAI] = {}
_chains: dict[str, tuple[float, list[str]]] = {}


def _client(base_url: str, key: str | None) -> OpenAI:
    """One client per (url, key) pair — a BYOK key must never reuse the server's."""
    cache_key = (base_url, key or "")
    if cache_key not in _clients:
        _clients[cache_key] = OpenAI(
            base_url=base_url,
            api_key=key or "missing",
            default_headers={"X-Title": "Kerbal Copilot"},
            timeout=90,
            max_retries=0,  # we fail over to the next model instead of retrying the same one
        )
    return _clients[cache_key]


def discover(kind: str = "tools") -> list[str]:
    """Live free models that support tools (kind='tools') or image input (kind='vision')."""
    preferred = settings.vision_models if kind == "vision" else settings.preferred_models
    try:
        data = httpx.get(f"{OPENROUTER_URL}/models", timeout=20).json()["data"]
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        log.warning("Model discovery failed (%s); using the configured list", exc)
        return [*preferred, "openrouter/free"]
    live = set()
    for model in data:
        model_id = model.get("id", "")
        if not model_id.endswith(":free"):
            continue
        params = model.get("supported_parameters") or []
        inputs = (model.get("architecture") or {}).get("input_modalities") or []
        if kind == "vision" and "image" not in inputs:
            continue
        if kind == "tools" and "tools" not in params:
            continue
        live.add(model_id)
    first = [m for m in preferred if m in live]
    return first + sorted(live - set(first)) + ["openrouter/free"]


def model_chain(kind: str = "tools") -> list[str]:
    stamp, chain = _chains.get(kind, (0.0, []))
    if not chain or time.time() - stamp > REFRESH_SECONDS:
        chain = discover(kind)
        _chains[kind] = (time.time(), chain)
    return chain


def _recent(messages: list[dict], users: int = 2) -> list[dict]:
    """System prompt plus everything from the Nth-last user message (keeps tool pairs intact)."""
    idx = [i for i, m in enumerate(messages) if m.get("role") == "user"]
    start = idx[-users] if len(idx) >= users else (idx[0] if idx else 0)
    head = [messages[0]] if messages and messages[0].get("role") == "system" else []
    return head + messages[max(start, len(head)):]

class EmptyReply(RuntimeError):
    pass

def _attempt(model, messages, extra, kwargs, api_key: str | None = None):
    resp = _client(OPENROUTER_URL, api_key or settings.openrouter_api_key) \
        .chat.completions.create(
        model=model, messages=messages, temperature=0.3,
        max_tokens=settings.max_tokens, **extra, **kwargs,
    )
    msg = resp.choices[0].message if resp.choices else None
    if msg is None or (not msg.content and not msg.tool_calls):
        raise EmptyReply(f"{model}: empty reply")
    return resp


def _candidates(model, chain, usage, max_models: int) -> list[str]:
    """Pinned model (if any) first, then the fallback chain, trimmed to max_models."""
    if usage is not None and usage.requests_today() >= settings.daily_request_budget:
        # Free quota is spent: go straight to the paid models instead of stopping
        return [model] if model else []
    base = model_chain() if chain is None else chain
    rest = [m for m in base if m != model]
    return ([] if model is None else [model]) + rest[:max_models - (1 if model else 0)]


def _error_text(model: str, exc: Exception) -> str:
    if isinstance(exc, RateLimitError):
        return f"{model}: rate limited"
    if isinstance(exc, APIStatusError):
        if exc.status_code == 402:
            raise RuntimeError(
                "OpenRouter returned 402: the credit balance is negative.") from exc
        return f"{model}: HTTP {exc.status_code}"
    return f"{model}: {exc}"


def chat(messages, tools=None, chain=None, usage=None, model=None, api_key: str | None = None,
         max_models: int = 4, **kwargs):
    """One blocking completion. Pinned model (if any) is tried first, then the chain."""
    if api_key:  # BYOK: quota lives on the user's own OpenRouter key, not our budget
        usage = None
    candidates = _candidates(model, chain, usage, max_models)
    extra = {"tools": tools} if tools else {}
    errors = []
    for attempt in candidates + settings.paid_models:
        try:
            resp = _attempt(attempt, messages, extra, kwargs, api_key=api_key)
            if usage is not None:
                usage.add_request()
            return resp
        except (RateLimitError, APIStatusError, APIConnectionError, EmptyReply) as exc:
            errors.append(_error_text(attempt, exc))
    if settings.groq_api_key:
        log.warning("OpenRouter failed (%s); trying Groq", "; ".join(errors))
        return _client(GROQ_URL, settings.groq_api_key).chat.completions.create(
            model=settings.groq_model, messages=_recent(messages), temperature=0.3, # type: ignore
            max_tokens=min(settings.max_tokens, 2000), **extra, **kwargs,
        ) # type: ignore
    raise RuntimeError("All models failed: " + "; ".join(errors))


def _stream_chunks(model, messages, extra, kwargs, api_key: str | None = None):
    """One streaming completion. Raises before the first yield on most failures."""
    resp = _client(OPENROUTER_URL, api_key or settings.openrouter_api_key) \
        .chat.completions.create(
        model=model, messages=messages, temperature=0.3,
        max_tokens=settings.max_tokens, stream=True, **extra, **kwargs)
    it = iter(resp)
    first = next(it, None)
    if first is None:
        raise EmptyReply(f"{model}: empty reply")
    yield first
    yield from it


def stream(messages, tools=None, chain=None, usage=None, model=None,
           api_key: str | None = None, max_models: int = 4, **kwargs):
    """Yield OpenAI-style chunks; mirrors chat()'s fallback chain (pinned model first).

    A failure after the first chunk would mean lost text, so that is re-raised
    instead of failing over to the next model.
    """
    if api_key:  # BYOK: quota lives on the user's own OpenRouter key, not our budget
        usage = None
    candidates = _candidates(model, chain, usage, max_models)
    extra = {"tools": tools} if tools else {}
    errors = []
    for attempt in candidates + settings.paid_models:
        counted = False
        try:
            for chunk in _stream_chunks(attempt, messages, extra, kwargs, api_key=api_key):
                if not counted:  # request went through: count it like chat() does
                    if usage is not None:
                        usage.add_request()
                    counted = True
                yield chunk
            return
        except (RateLimitError, APIStatusError, APIConnectionError, EmptyReply) as exc:
            if counted:
                raise RuntimeError(f"{attempt}: stream failed mid-way: {exc}") from exc
            errors.append(_error_text(attempt, exc))
    if settings.groq_api_key:
        log.warning("OpenRouter failed (%s); streaming from Groq", "; ".join(errors))
        resp = _client(GROQ_URL, settings.groq_api_key).chat.completions.create(
            model=settings.groq_model, messages=_recent(messages), temperature=0.3, # type: ignore
            max_tokens=min(settings.max_tokens, 2000), stream=True, **extra, **kwargs,
        ) # type: ignore
        it = iter(resp)
        first = next(it, None)
        if first is None:
            raise EmptyReply("groq: empty reply")
        yield first
        yield from it
        return
    raise RuntimeError("All models failed: " + "; ".join(errors))


def key_info(api_key: str | None = None) -> dict:
    """Remaining credits and limits for the configured OpenRouter key (or one given)."""
    key = api_key or settings.openrouter_api_key
    resp = httpx.get(
        f"{OPENROUTER_URL}/key",
        headers={"Authorization": f"Bearer {key}"},
        timeout=10,
    )
    resp.raise_for_status()
    return resp.json().get("data", {})


def _per_million(pricing: dict, key: str) -> float:
    """Price per 1M tokens (USD) from an OpenRouter pricing block; 0 when missing."""
    try:
        return float(pricing.get(key) or 0) * 1_000_000
    except (TypeError, ValueError):
        return 0.0


def model_options(limit: int = 30, api_key: str | None = None) -> list[tuple[str, str]]:
    """(label, id) pairs for the UI model picker: tool-capable OpenRouter models,
    free ones first then cheapest. Prices shown are USD per 1M tokens (in/out)."""
    try:
        data = httpx.get(f"{OPENROUTER_URL}/models", timeout=20).json()["data"]
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        log.warning("Model listing failed (%s); offering the default chain only", exc)
        return [("Auto (default chain)", "auto")]
    options: list[tuple[float, str, str]] = []
    for model in data:
        model_id = model.get("id", "")
        if not model_id or "tools" not in (model.get("supported_parameters") or []):
            continue
        pricing = model.get("pricing") or {}
        prompt, completion = _per_million(pricing, "prompt"), _per_million(pricing, "completion")
        if prompt < 0 or completion < 0:  # router endpoints report a sentinel price
            continue
        if model_id.endswith(":free"):
            label = f"{model_id} - free"
        elif prompt == completion == 0:
            label = f"{model_id} - $0"
        else:
            label = f"{model_id} - ${prompt:.2f} in / ${completion:.2f} out per 1M"
        options.append((prompt + completion, label, model_id))
    options.sort(key=lambda entry: (entry[0], entry[2]))
    return [("Auto (default chain)", "auto")] + [(label, mid) for _, label, mid in options[:limit]]
