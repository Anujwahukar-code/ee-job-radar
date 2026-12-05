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
    """Small OpenAI-compatible client with Groq -> OpenRouter -> Gemini fallback."""

    def __init__(self, cache_path: Path):
        self.cache_path = cache_path
        self.cache = _load_json(cache_path)
        self.providers: list[dict[str, str]] = []

        groq_key = os.getenv("GROQ_API_KEY", "").strip()
        if groq_key:
            self.providers.append(
                {
                    "name": "groq",
                    "kind": "openai",
                    "url": "https://api.groq.com/openai/v1/chat/completions",
                    "model": os.getenv("GROQ_MODEL", "").strip() or "openai/gpt-oss-20b",
                    "key": groq_key,
                }
            )

        openrouter_key = os.getenv("OPENROUTER_API_KEY", "").strip()
        if openrouter_key:
            self.providers.append(
                {
                    "name": "openrouter",
                    "kind": "openai",
                    "url": "https://openrouter.ai/api/v1/chat/completions",
                    "model": os.getenv("OPENROUTER_MODEL", "").strip()
                    or "meta-llama/llama-3.3-70b-instruct:free",
                    "key": openrouter_key,
                }
            )

        gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
        if gemini_key:
            self.providers.append(
                {
                    "name": "gemini",
                    "kind": "gemini",
                    "url": "https://generativelanguage.googleapis.com/v1beta/models",
                    "model": os.getenv("GEMINI_MODEL", "").strip() or "gemini-2.0-flash",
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
            try:
                if provider["kind"] == "gemini":
                    result = self._call_gemini(provider, prompt)
                else:
                    result = self._call_openai_compatible(provider, prompt)
                if result:
                    self.cache[cache_key] = result
                    return result
            except Exception as exc:  # noqa: BLE001 - provider failures should be isolated
                logger.warning("LLM provider %s failed: %s", provider["name"], exc)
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
    def _call_openai_compatible(provider: dict[str, str], prompt: str) -> dict[str, Any] | None:
        payload: dict[str, Any] = {
            "model": provider["model"],
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.1,
            "max_tokens": 220,
            "response_format": {"type": "json_object"},
        }
        headers = {
            "Authorization": f"Bearer {provider['key']}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://github.com/Anujwahukar-code/ee-job-radar",
            "X-Title": "ee-job-radar",
        }
        response = requests.post(provider["url"], headers=headers, json=payload, timeout=45)

        # Some free models reject response_format by name; retry once without it.
        if response.status_code == 400 and "response_format" in response.text:
            payload.pop("response_format", None)
            response = requests.post(provider["url"], headers=headers, json=payload, timeout=45)

        if response.status_code == 429:
            raise RuntimeError("rate limited")
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        return _extract_json(content)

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
                    "maxOutputTokens": 220,
                    "responseMimeType": "application/json",
                },
            },
            timeout=45,
        )
        if response.status_code == 429:
            raise RuntimeError("rate limited")
        response.raise_for_status()
        content = response.json()["candidates"][0]["content"]["parts"][0]["text"]
        return _extract_json(content)
