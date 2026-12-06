from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from pathlib import Path
from typing import Any

import requests

from src.models import Job

logger = logging.getLogger(__name__)


def _load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        with path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError):
        return {}


def _extract_json(text: str) -> dict[str, Any] | None:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    if start < 0:
        return None
    try:
        data, _ = json.JSONDecoder().raw_decode(text[start:])
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


class LLMClient:
    """Small OpenAI-compatible client with OpenRouter -> Groq -> Gemini fallback."""

    def __init__(self, cache_path: Path):
        self.cache_path = cache_path
        self.cache = _load_json(cache_path)
        self.providers: list[dict[str, Any]] = []
        self._disabled: set[str] = set()

        openrouter_key = os.getenv("OPENROUTER_API_KEY", "").strip()
        if openrouter_key:
            self.providers.append(
                {
                    "name": "openrouter",
                    "kind": "openai",
                    "url": "https://openrouter.ai/api/v1/chat/completions",
                    "model": os.getenv("OPENROUTER_MODEL", "").strip()
                    or "nvidia/nemotron-3-ultra-550b-a55b:free",
                    "key": openrouter_key,
                    "json_mode": True,
                    "max_tokens": 1200,
                }
            )

        groq_key = os.getenv("GROQ_API_KEY", "").strip()
        if groq_key:
            self.providers.append(
                {
                    "name": "groq",
                    "kind": "openai",
                    "url": "https://api.groq.com/openai/v1/chat/completions",
                    "model": os.getenv("GROQ_MODEL", "").strip()
                    or "openai/gpt-oss-20b",
                    "key": groq_key,
                    "json_mode": True,
                    "max_tokens": 700,
                }
            )

        gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
        if gemini_key:
            self.providers.append(
                {
                    "name": "gemini",
                    "kind": "gemini",
                    "url": "https://generativelanguage.googleapis.com/v1beta/models",
                    "model": os.getenv("GEMINI_MODEL", "").strip() or "gemini-2.5-flash",
                    "key": gemini_key,
                }
            )

    @property
    def enabled(self) -> bool:
        return bool(self.providers)

    def rerank(self, job: Job, profile: dict[str, Any]) -> dict[str, Any] | None:
        cache_key = hashlib.sha256(
            f"{job.title}|{job.company}|{job.description[:4000]}".encode("utf-8")
        ).hexdigest()
        if cache_key in self.cache:
            return self.cache[cache_key]

        prompt = self._build_prompt(job, profile)
        for provider in self.providers:
            if provider["name"] in self._disabled:
                continue
            try:
                if provider["kind"] == "gemini":
                    result = self._call_gemini(provider, prompt)
                else:
                    result = self._call_openai_compatible(provider, prompt)
                if result:
                    self.cache[cache_key] = result
                    return result
            except Exception as exc:  # noqa: BLE001 - provider failures should be isolated
                logger.warning(
                    "LLM provider %s failed: %s (disabled for this run)",
                    provider["name"],
                    exc,
                )
                self._disabled.add(provider["name"])
        return None

    def save(self) -> None:
        if len(self.cache) > 5000:
            self.cache = dict(list(self.cache.items())[-5000:])
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.cache_path.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as fh:
            json.dump(self.cache, fh, indent=2, ensure_ascii=False)
        tmp.replace(self.cache_path)

    @staticmethod
    def _build_prompt(job: Job, profile: dict[str, Any]) -> str:
        skills = profile.get("skills", {})
        return f"""You are screening job postings for a candidate in India.
Candidate profile:
- Experience: {profile.get('experience_years', 0)} years
- Target titles: {', '.join(profile.get('target_titles', []))}
- Core skills: {', '.join(skills.get('core', []))}
- Nice-to-have: {', '.join(skills.get('nice', []))}
- Preferred locations: {', '.join(profile.get('preferred_locations', []))}

Job:
- Title: {job.title}
- Company: {job.company}
- Location: {job.location}
- Description: {job.description[:1400]}

Return ONLY valid JSON with these keys:
score (integer 0-100), matched (array of strings), missing (array of strings), reason (one short sentence).

Scoring rules:
- 85+ only if the role is genuinely embedded/electronics/hardware and core skills match.
- Penalize senior/manager roles and roles outside India.
- Do not invent skills; only use the candidate profile.
"""

    @staticmethod
    def _call_openai_compatible(provider: dict[str, Any], prompt: str) -> dict[str, Any] | None:
        messages = [{"role": "user", "content": prompt}]
        max_tokens = int(provider.get("max_tokens", 500))
        payload: dict[str, Any] = {
            "model": provider["model"],
            "messages": messages,
            "temperature": 0.1,
            "max_tokens": max_tokens,
        }
        if provider.get("json_mode", True):
            payload["response_format"] = {"type": "json_object"}

        name = provider["name"]
        model = provider["model"].lower()
        if name == "groq" and "gpt-oss" in model:
            payload.pop("max_tokens", None)
            payload["max_completion_tokens"] = max_tokens
            payload["reasoning_effort"] = "low"
        elif "nemotron" in model or "gpt-oss" in model:
            # Reasoning models otherwise burn the whole budget before answering.
            payload["reasoning_effort"] = "low"

        headers = {
            "Authorization": f"Bearer {provider['key']}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://github.com/Anujwahukar-code/ee-job-radar",
            "X-Title": "ee-job-radar",
        }
        timeout = 90 if name == "openrouter" else 45

        def post(body: dict[str, Any]) -> requests.Response:
            return requests.post(provider["url"], headers=headers, json=body, timeout=timeout)

        response = post(payload)

        if response.status_code >= 400 and any(
            marker in response.text
            for marker in (
                "model_not_found",
                "does not exist",
                "not a valid model",
                "No endpoints found",
            )
        ):
            raise RuntimeError(
                f"model {provider['model']} is unavailable; clear "
                f"OPENROUTER_MODEL/GROQ_MODEL or pick a current model "
                f"(response: {response.text[:300]})"
            )

        # Free models often reject JSON mode, reasoning_effort, or extra params.
        if response.status_code == 400:
            logger.warning(
                "LLM %s rejected the full request: %s",
                name,
                response.text[:500],
            )
            fallback = dict(payload)
            fallback.pop("response_format", None)
            fallback.pop("reasoning_effort", None)
            provider["json_mode"] = False
            response = post(fallback)

        # Last resort: strip optional parameters entirely.
        if response.status_code == 400:
            logger.warning(
                "LLM %s rejected the reduced request: %s",
                name,
                response.text[:500],
            )
            response = post({"model": provider["model"], "messages": messages})

        if response.status_code == 429:
            raise RuntimeError("rate limited")
        if response.status_code >= 400:
            raise RuntimeError(f"HTTP {response.status_code}: {response.text[:400]}")

        try:
            message = response.json()["choices"][0]["message"]
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise RuntimeError(f"unexpected response shape: {exc}") from exc

        content = message.get("content") or ""
        result = _extract_json(content)
        if result is None and message.get("reasoning"):
            result = _extract_json(message["reasoning"] or "")
        return result

    @staticmethod
    def _call_gemini(provider: dict[str, str], prompt: str) -> dict[str, Any] | None:
        url = f"{provider['url']}/{provider['model']}:generateContent"
        response = requests.post(
            url,
            params={"key": provider["key"]},
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {
                    "temperature": 0.1,
                    "maxOutputTokens": 800,
                    "responseMimeType": "application/json",
                },
            },
            timeout=75,
        )
        if response.status_code == 429:
            raise RuntimeError("rate limited")
        response.raise_for_status()
        content = response.json()["candidates"][0]["content"]["parts"][0]["text"]
        return _extract_json(content)
