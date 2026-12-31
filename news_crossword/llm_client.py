"""Unified multi-provider LLM client with automatic .env loading and JSON parsing."""
from __future__ import annotations

import http.client
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Verified active production model defaults (December 2026)
PROVIDER_DEFAULTS: Dict[str, Dict[str, str]] = {
    "gemini": {
        "env_key": "GEMINI_API_KEY",
        "creator_model": "gemini-3-flash-preview",
        "player_model": "gemini-3.5-flash-lite",
        "optimizer_model": "gemini-3-flash-preview",
    },
    "openai": {
        "env_key": "OPENAI_API_KEY",
        "creator_model": "gpt-6.1-terra",
        "player_model": "gpt-6-luna",
        "optimizer_model": "gpt-6.1-terra",
        "base_url": "https://api.openai.com/v1",
    },
    "anthropic": {
        "env_key": "ANTHROPIC_API_KEY",
        "creator_model": "claude-sonnet-5-6",
        "player_model": "claude-haiku-5-5",
        "optimizer_model": "claude-sonnet-5-6",
    },
    "openrouter": {
        "env_key": "OPENROUTER_API_KEY",
        "creator_model": "prime-intellect/intellect-4:free",
        "player_model": "openrouter/free",
        "optimizer_model": "prime-intellect/intellect-4:free",
        "base_url": "https://openrouter.ai/api/v1",
    },
    "groq": {
        "env_key": "GROQ_API_KEY",
        "creator_model": "openai/gpt-oss-120b",
        "player_model": "openai/gpt-oss-20b",
        "optimizer_model": "openai/gpt-oss-120b",
        "base_url": "https://api.groq.com/openai/v1",
    },
}

PROVIDER_PRIORITY = ("gemini", "openai", "anthropic", "openrouter", "groq")
ROLES = ("creator", "player", "optimizer")


def load_dotenv(env_path: Optional[Path] = None) -> None:
    """Load key=value pairs from .env into os.environ without overwriting existing vars."""
    candidates = [env_path] if env_path else [Path.cwd() / ".env", Path(__file__).resolve().parent.parent / ".env"]
    for path in candidates:
        if path and path.is_file():
            for raw_line in path.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if k and k not in os.environ:
                    os.environ[k] = v
            break


@dataclass
class LLMUsage:
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0


@dataclass(frozen=True)
class RoleEndpoint:
    provider: str
    api_key: str
    model: str
    base_url: str = ""
    fallback_models: Tuple[str, ...] = ()


def extract_json_object(text: str) -> Any:
    """Parse a JSON object or array from raw LLM text, tolerating code fences and truncated arrays."""
    cleaned = text.strip()
    if not cleaned:
        raise ValueError("Empty LLM response")

    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, re.IGNORECASE)
    if fence:
        cleaned = fence.group(1).strip()

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    for open_ch, close_ch in (("{", "}"), ("[", "]")):
        start = cleaned.find(open_ch)
        end = cleaned.rfind(close_ch)
        if start != -1 and end > start:
            try:
                return json.loads(cleaned[start : end + 1])
            except json.JSONDecodeError:
                continue

    # Salvage truncated {"candidates": [ {...}, {...}, ... } responses cleanly
    cand_match = re.search(r'"candidates"\s*:\s*\[', cleaned)
    if cand_match:
        decoder = json.JSONDecoder()
        pos = cand_match.end()
        recovered: List[Dict[str, Any]] = []
        n = len(cleaned)
        while pos < n:
            while pos < n and cleaned[pos] in " \t\r\n,":
                pos += 1
            if pos >= n or cleaned[pos] != "{":
                break
            try:
                obj, next_pos = decoder.raw_decode(cleaned, pos)
            except json.JSONDecodeError:
                break
            if isinstance(obj, dict):
                recovered.append(obj)
            pos = next_pos
        if len(recovered) >= 8:
            return {"candidates": recovered}

    # Salvage slightly malformed {"attempts": [{"word": "7A", "stray", "guess": "FILMS"}, ...]} from lite player models
    if re.search(r'"attempts"\s*:\s*\[', cleaned):
        pairs = re.findall(
            r'\{\s*"word"\s*:\s*"([0-9]+[ADad])"[^}]*?"guess"\s*:\s*"([A-Za-z]*)"[^}]*\}',
            cleaned,
        )
        if pairs:
            return {
                "attempts": [
                    {"word": wid.upper(), "guess": guess.upper()}
                    for wid, guess in pairs
                ]
            }

    raise ValueError(f"Could not parse JSON from LLM output: {cleaned[:300]}")


class LLMClient:
    """Thread-safe multi-provider LLM JSON client with per-role routing, retry, and usage tracking."""

    def __init__(
        self,
        provider: Optional[str] = None,
        api_key: Optional[str] = None,
        creator_model: Optional[str] = None,
        player_model: Optional[str] = None,
        optimizer_model: Optional[str] = None,
        creator_provider: Optional[str] = None,
        player_provider: Optional[str] = None,
        optimizer_provider: Optional[str] = None,
        timeout: int = 150,
        max_retries: int = 6,
    ) -> None:
        load_dotenv()
        self.provider, self.api_key = self._resolve_provider(provider, api_key)
        self.base_url = os.environ.get("LLM_BASE_URL") or PROVIDER_DEFAULTS[self.provider].get("base_url", "")

        role_provider_args = {
            "creator": creator_provider,
            "player": player_provider,
            "optimizer": optimizer_provider,
        }
        role_model_args = {
            "creator": creator_model,
            "player": player_model,
            "optimizer": optimizer_model,
        }
        global_model_override = os.environ.get("LLM_MODEL") or None

        self.endpoints: Dict[str, RoleEndpoint] = {}
        for role in ROLES:
            env_prov = os.environ.get(f"LLM_{role.upper()}_PROVIDER", "").strip().lower() or None
            req_prov = role_provider_args[role] or env_prov
            if req_prov:
                ep_prov, ep_key = self._resolve_provider(req_prov, None)
            else:
                ep_prov, ep_key = self.provider, self.api_key

            ep_defaults = PROVIDER_DEFAULTS[ep_prov]
            ep_model = (
                role_model_args[role]
                or os.environ.get(f"LLM_{role.upper()}_MODEL")
                or (global_model_override if not req_prov else None)
                or ep_defaults[f"{role}_model"]
            )
            ep_base = (
                os.environ.get(f"LLM_{role.upper()}_BASE_URL")
                or (os.environ.get("LLM_BASE_URL") if ep_prov == self.provider else None)
                or ep_defaults.get("base_url", "")
            )
            raw_fb = os.environ.get(f"LLM_{role.upper()}_FALLBACK_MODELS", "").strip()
            fb_models = tuple(m.strip() for m in raw_fb.split(",") if m.strip() and m.strip() != ep_model)
            self.endpoints[role] = RoleEndpoint(
                provider=ep_prov,
                api_key=ep_key,
                model=ep_model,
                base_url=ep_base,
                fallback_models=fb_models,
            )

        self.models: Dict[str, str] = {r: self.endpoints[r].model for r in ROLES}
        self.timeout = timeout
        self.max_retries = max_retries
        self._lock = threading.Lock()
        self.usage = LLMUsage()
        self.used_models: Dict[str, Dict[str, int]] = {r: {} for r in ROLES}
        self._exhausted_models: set[str] = set()

    @staticmethod
    def _resolve_provider(provider: Optional[str], api_key: Optional[str]) -> Tuple[str, str]:
        req_provider = (provider or os.environ.get("LLM_PROVIDER") or "").strip().lower()
        if req_provider:
            if req_provider not in PROVIDER_DEFAULTS:
                raise ValueError(
                    f"Unsupported LLM_PROVIDER={req_provider!r}. Choose from {list(PROVIDER_DEFAULTS)}."
                )
            key = api_key or os.environ.get(PROVIDER_DEFAULTS[req_provider]["env_key"], "").strip()
            if not key:
                raise RuntimeError(
                    f"Missing {PROVIDER_DEFAULTS[req_provider]['env_key']} for provider '{req_provider}'. "
                    f"Set it in .env or your environment."
                )
            return req_provider, key

        for name in PROVIDER_PRIORITY:
            env_key = PROVIDER_DEFAULTS[name]["env_key"]
            key = os.environ.get(env_key, "").strip()
            if key:
                return name, key

        raise RuntimeError(
            "No LLM API key found. Set one of GEMINI_API_KEY, OPENAI_API_KEY, "
            "ANTHROPIC_API_KEY, OPENROUTER_API_KEY, or GROQ_API_KEY in .env or your environment."
        )

    def describe(self) -> Dict[str, str]:
        providers = []
        for role in ROLES:
            p = self.endpoints[role].provider
            if p not in providers:
                providers.append(p)
        prov_label = "+".join(providers)
        return {
            "provider": prov_label,
            "creator_provider": self.endpoints["creator"].provider,
            "player_provider": self.endpoints["player"].provider,
            "optimizer_provider": self.endpoints["optimizer"].provider,
            "creator_model": f"{self.endpoints['creator'].provider}:{self.endpoints['creator'].model}"
            if len(providers) > 1
            else self.endpoints["creator"].model,
            "player_model": f"{self.endpoints['player'].provider}:{self.endpoints['player'].model}"
            if len(providers) > 1
            else self.endpoints["player"].model,
            "optimizer_model": f"{self.endpoints['optimizer'].provider}:{self.endpoints['optimizer'].model}"
            if len(providers) > 1
            else self.endpoints["optimizer"].model,
        }

    def generate_json(
        self,
        role: str,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.0,
        max_tokens: int = 4096,
    ) -> Any:
        """Send a structured JSON request for `role` ('creator' | 'player' | 'optimizer')."""
        ep = self.endpoints.get(role, self.endpoints["creator"])
        model_chain = (ep.model,) + ep.fallback_models
        last_err: Optional[Exception] = None

        for m_idx, candidate_spec in enumerate(model_chain):
            if ":" in candidate_spec and candidate_spec.split(":", 1)[0] in PROVIDER_DEFAULTS:
                fb_prov, fb_model = candidate_spec.split(":", 1)
                fb_prov, fb_key = self._resolve_provider(fb_prov, None)
                cur_ep = RoleEndpoint(
                    provider=fb_prov,
                    api_key=fb_key,
                    model=fb_model,
                    base_url=PROVIDER_DEFAULTS[fb_prov].get("base_url", ""),
                )
            else:
                cur_ep = RoleEndpoint(
                    provider=ep.provider,
                    api_key=ep.api_key,
                    model=candidate_spec,
                    base_url=ep.base_url,
                )
            model_key = f"{cur_ep.provider}:{cur_ep.model}"
            # Session-level circuit breaker: skip models that already hit daily 429 quota when a fallback exists
            with self._lock:
                skip_exhausted = (model_key in self._exhausted_models) and (m_idx < len(model_chain) - 1)
            if skip_exhausted:
                continue

            # Give primary model 3 tries with backoff on transient 429/503 before failing over
            retries = 3 if (m_idx < len(model_chain) - 1) else self.max_retries

            for attempt in range(retries):
                try:
                    raw_text, p_tok, c_tok = self._dispatch(
                        role=role,
                        endpoint=cur_ep,
                        system_prompt=system_prompt,
                        user_prompt=user_prompt,
                        temperature=temperature,
                        max_tokens=max_tokens,
                    )
                    with self._lock:
                        self.usage.calls += 1
                        self.usage.prompt_tokens += p_tok
                        self.usage.completion_tokens += c_tok
                        key = f"{cur_ep.provider}:{cur_ep.model}"
                        bucket = self.used_models.setdefault(role, {})
                        bucket[key] = bucket.get(key, 0) + 1
                    return extract_json_object(raw_text)
                except urllib.error.HTTPError as exc:
                    err_body = ""
                    try:
                        err_body = exc.read().decode("utf-8", errors="replace")[:400]
                    except Exception:
                        pass
                    last_err = RuntimeError(f"HTTP {exc.code} from {cur_ep.provider} ({cur_ep.model}): {err_body}")
                    if exc.code in (429, 500, 502, 503, 504):
                        if attempt < retries - 1:
                            retry_after = exc.headers.get("Retry-After") if exc.headers else None
                            try:
                                delay = float(retry_after) if retry_after else min(30.0, 2.0 * (2 ** attempt))
                            except ValueError:
                                delay = min(30.0, 2.0 * (2 ** attempt))
                            time.sleep(max(1.0, min(45.0, delay)))
                            continue
                        if m_idx < len(model_chain) - 1:
                            if exc.code == 429:
                                with self._lock:
                                    self._exhausted_models.add(model_key)
                            break  # Try next fallback model in chain
                    raise last_err from exc
                except (urllib.error.URLError, TimeoutError, ValueError, OSError, http.client.HTTPException) as exc:
                    last_err = exc
                    if attempt < retries - 1:
                        time.sleep(min(12.0, 1.5 * (2 ** attempt)))
                        continue
                    if m_idx < len(model_chain) - 1:
                        break
                    raise

        raise RuntimeError(f"LLM call failed after retries/fallbacks: {last_err}")

    def _dispatch(
        self,
        role: str,
        endpoint: RoleEndpoint,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
        max_tokens: int,
    ) -> Tuple[str, int, int]:
        if endpoint.provider == "gemini":
            return self._call_gemini(role, endpoint, system_prompt, user_prompt, temperature, max_tokens)
        if endpoint.provider == "anthropic":
            return self._call_anthropic(endpoint, system_prompt, user_prompt, temperature, max_tokens)
        return self._call_openai_compat(role, endpoint, system_prompt, user_prompt, temperature, max_tokens)

    def _post_json(self, url: str, headers: Dict[str, str], payload: Dict[str, Any]) -> Dict[str, Any]:
        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def _call_gemini(
        self,
        role: str,
        endpoint: RoleEndpoint,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
        max_tokens: int,
    ) -> Tuple[str, int, int]:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{endpoint.model}:generateContent?key={endpoint.api_key}"
        )
        gen_cfg: Dict[str, Any] = {
            "maxOutputTokens": max_tokens,
            "responseMimeType": "application/json",
            "temperature": temperature,
        }
        # Gemini 3+/4 models use thinkingLevel (thinkingBudget is deprecated) and support seed
        if re.search(r"gemini-(?:3|4|helium)", endpoint.model):
            is_lite = "lite" in endpoint.model
            if role == "player":
                t_level = "MINIMAL" if is_lite else "LOW"
            elif role == "optimizer":
                t_level = "MEDIUM"
            else:
                t_level = "LOW"
            gen_cfg["thinkingConfig"] = {"thinkingLevel": t_level}
            if role == "player":
                gen_cfg["seed"] = 42

        payload: Dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": gen_cfg,
        }
        data = self._post_json(url, {"Content-Type": "application/json"}, payload)
        candidates = data.get("candidates") or []
        if not candidates:
            raise ValueError(f"Gemini returned no candidates: {data}")
        parts = candidates[0].get("content", {}).get("parts") or []
        # Exclude internal thought parts if present
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        meta = data.get("usageMetadata") or {}
        return text, int(meta.get("promptTokenCount", 0)), int(meta.get("candidatesTokenCount", 0))

    def _call_openai_compat(
        self,
        role: str,
        endpoint: RoleEndpoint,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
        max_tokens: int,
    ) -> Tuple[str, int, int]:
        url = f"{endpoint.base_url.rstrip('/')}/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {endpoint.api_key}",
        }
        if endpoint.provider == "openrouter":
            headers["HTTP-Referer"] = "https://github.com/daily-news-crossword"
            headers["X-Title"] = "Daily News Crossword"

        effective_max_tokens = max_tokens
        payload: Dict[str, Any] = {
            "model": endpoint.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if endpoint.provider == "openrouter":
            if endpoint.model == "openrouter/free":
                # Disable hidden reasoning burn so free router emits full JSON content
                payload["reasoning"] = {"enabled": False}
            elif endpoint.model.endswith(":free") or "intellect-4" in endpoint.model:
                # Cap reasoning effort and allocate ample headroom so reasoning never starves JSON output
                payload["reasoning"] = {"effort": "low"}
                effective_max_tokens = max(max_tokens, 10240 if role == "creator" else 4096)
            else:
                payload["response_format"] = {"type": "json_object"}
        else:
            payload["response_format"] = {"type": "json_object"}

        if endpoint.provider == "openai":
            payload["max_completion_tokens"] = effective_max_tokens
            if not endpoint.model.startswith("gpt-6"):
                payload["temperature"] = temperature
        else:
            payload["max_tokens"] = effective_max_tokens
            payload["temperature"] = temperature

        data = self._post_json(url, headers, payload)
        choices = data.get("choices") or []
        if not choices:
            raise ValueError(f"Empty choices in completion response: {str(data)[:300]}")
        msg = choices[0].get("message") or {}
        text = msg.get("content") or ""
        if not text.strip():
            raise ValueError(f"Empty message content from {endpoint.model}")
        usage = data.get("usage") or {}
        return text, int(usage.get("prompt_tokens", 0)), int(usage.get("completion_tokens", 0))

    def _call_anthropic(
        self,
        endpoint: RoleEndpoint,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
        max_tokens: int,
    ) -> Tuple[str, int, int]:
        url = "https://api.anthropic.com/v1/messages"
        headers = {
            "Content-Type": "application/json",
            "x-api-key": endpoint.api_key,
            "anthropic-version": "2023-06-01",
        }
        payload: Dict[str, Any] = {
            "model": endpoint.model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "system": system_prompt + "\n\nRespond with a single valid JSON object and nothing else.",
            "messages": [{"role": "user", "content": user_prompt}],
        }
        data = self._post_json(url, headers, payload)
        blocks: List[Dict[str, Any]] = data.get("content") or []
        text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
        usage = data.get("usage") or {}
        return text, int(usage.get("input_tokens", 0)), int(usage.get("output_tokens", 0))
