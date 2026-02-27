"""QuantClaw — Model Router
Smart multi-LLM routing with failover, rate-limit tracking, and parallel dispatch.
"""

import asyncio
import json
import os
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import aiohttp


@dataclass
class ModelStatus:
    name: str
    available: bool = True
    last_error_time: float = 0.0
    error_count: int = 0
    total_calls: int = 0
    total_tokens: int = 0
    avg_latency: float = 0.0
    cooldown_until: float = 0.0


class ModelRouter:
    """Routes requests across multiple OpenRouter models with smart failover."""

    def __init__(self, config: Dict[str, Any]) -> None:
        mc = config.get("models", {})
        self.api_base: str = mc.get("api_base", "https://openrouter.ai/api/v1/chat/completions")
        self.timeout: int = mc.get("timeout_seconds", 45)
        self.max_retries: int = mc.get("max_retries", 2)
        self.api_key: str = os.environ.get("OPENROUTER_API_KEY", "")

        primary = mc.get("primary", [])
        fallback = mc.get("fallback", [])
        self.judge_model: str = mc.get("judge_model", primary[0] if primary else "google/gemma-3-27b-it:free")

        self.models: Dict[str, ModelStatus] = {}
        for name in primary + fallback:
            self.models[name] = ModelStatus(name=name)

        self.primary_names: List[str] = primary
        self.fallback_names: List[str] = fallback

    def _headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://github.com/quantclaw",
            "X-Title": "QuantClaw",
        }

    def get_available_models(self, count: int = 3) -> List[str]:
        """Get N available models, preferring primary ones."""
        now = time.time()
        available = []
        for name in self.primary_names + self.fallback_names:
            status = self.models[name]
            if status.available and now > status.cooldown_until:
                available.append(name)
            if len(available) >= count:
                break
        if not available:
            # Reset all cooldowns as emergency fallback
            for status in self.models.values():
                status.cooldown_until = 0.0
                status.available = True
            available = self.primary_names[:count]
        return available

    async def call_model(
        self,
        model: str,
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 2048,
        json_mode: bool = False,
    ) -> Dict[str, Any]:
        """Call a single model via OpenRouter."""
        status = self.models.get(model)
        if not status:
            return {"error": f"Unknown model: {model}", "model": model}

        payload: Dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        start = time.time()
        for attempt in range(self.max_retries + 1):
            try:
                async with aiohttp.ClientSession() as session:
                    async with session.post(
                        self.api_base,
                        headers=self._headers(),
                        json=payload,
                        timeout=aiohttp.ClientTimeout(total=self.timeout),
                    ) as resp:
                        data = await resp.json()

                        if resp.status == 429:
                            # Rate limited — cooldown this model
                            status.cooldown_until = time.time() + 30
                            status.error_count += 1
                            if attempt < self.max_retries:
                                await asyncio.sleep(2 ** attempt)
                                continue
                            return {"error": "Rate limited", "model": model}

                        if resp.status != 200:
                            error_msg = data.get("error", {}).get("message", str(resp.status))
                            status.error_count += 1
                            if attempt < self.max_retries:
                                await asyncio.sleep(1)
                                continue
                            return {"error": error_msg, "model": model}

                        latency = time.time() - start
                        content = data["choices"][0]["message"]["content"]
                        usage = data.get("usage", {})

                        status.total_calls += 1
                        status.total_tokens += usage.get("total_tokens", 0)
                        status.avg_latency = (status.avg_latency * (status.total_calls - 1) + latency) / status.total_calls

                        return {
                            "content": content,
                            "model": model,
                            "latency": round(latency, 2),
                            "tokens": usage.get("total_tokens", 0),
                        }

            except asyncio.TimeoutError:
                status.error_count += 1
                if attempt < self.max_retries:
                    continue
                return {"error": "Timeout", "model": model}
            except Exception as e:
                status.error_count += 1
                if attempt < self.max_retries:
                    await asyncio.sleep(1)
                    continue
                return {"error": str(e), "model": model}

        return {"error": "Max retries exceeded", "model": model}

    async def call_parallel(
        self,
        models: List[str],
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
    ) -> List[Dict[str, Any]]:
        """Call multiple models in parallel — quantum branching."""
        tasks = [self.call_model(model, messages, temperature) for model in models]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        processed = []
        for r in results:
            if isinstance(r, Exception):
                processed.append({"error": str(r), "model": "unknown"})
            else:
                processed.append(r)
        return processed

    def stats(self) -> Dict[str, Any]:
        """Return router statistics."""
        return {
            name: {
                "calls": s.total_calls,
                "errors": s.error_count,
                "avg_latency": round(s.avg_latency, 2),
                "tokens": s.total_tokens,
                "available": s.available,
            }
            for name, s in self.models.items()
        }
