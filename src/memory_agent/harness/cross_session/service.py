"""Embedding, exact recall, and rerank orchestration for SQLite LTM."""

from __future__ import annotations

import os
import time
from dataclasses import replace
from typing import Awaitable, Callable, Sequence

import litellm

from .models import LTMMatch, LTMRecord
from .repository import SQLiteLTMRepository, embedding_text


class LTMService:
    def __init__(
        self,
        repository: SQLiteLTMRepository,
        config: dict,
        *,
        embed_call: Callable[..., Awaitable] | None = None,
        rerank_call: Callable[..., Awaitable] | None = None,
    ) -> None:
        self.repository = repository
        self.config = config
        self._embed_call = embed_call or litellm.aembedding
        self._rerank_call = rerank_call or litellm.arerank
        self.metrics = {
            "embedding_calls": 0,
            "rerank_calls": 0,
            "append_calls": 0,
            "retrieval_calls": 0,
            "errors": 0,
            "latency_sec": 0.0,
        }

    def _endpoint_kwargs(self, name: str) -> dict:
        endpoint = self.config[name]
        kwargs = {
            "model": endpoint["model_name"],
            "api_base": endpoint.get("api_base"),
            "timeout": endpoint.get("timeout_sec", 60.0),
        }
        if env_name := endpoint.get("api_key_env"):
            kwargs["api_key"] = os.environ.get(env_name)
        return {key: value for key, value in kwargs.items() if value is not None}

    async def embed(self, text: str) -> list[float]:
        started_at = time.monotonic()
        self.metrics["embedding_calls"] += 1
        try:
            response = await self._embed_call(
                input=[text], **self._endpoint_kwargs("embedding")
            )
        except Exception:
            self.metrics["errors"] += 1
            raise
        finally:
            self.metrics["latency_sec"] += time.monotonic() - started_at
        try:
            data = response.data if hasattr(response, "data") else response["data"]
            if not data:
                raise ValueError("embedding response contains no vectors")
            item = data[0]
            vector = item.embedding if hasattr(item, "embedding") else item["embedding"]
            if not vector:
                raise ValueError("embedding response contains an empty vector")
            return list(vector)
        except Exception as exc:
            self.metrics["errors"] += 1
            if isinstance(exc, ValueError):
                raise
            raise ValueError(f"invalid embedding response: {exc}") from exc

    async def append(self, record: LTMRecord) -> LTMRecord:
        self.metrics["append_calls"] += 1
        text = embedding_text(record.content, record.scope)
        vector = await self.embed(text)
        try:
            return self.repository.append(record, vector)
        except Exception:
            self.metrics["errors"] += 1
            raise

    async def retrieve(
        self,
        *,
        vector_query: str,
        rerank_query: str,
        current_task_id: str,
        cooldown_ids: set[str] | None = None,
    ) -> list[LTMMatch]:
        self.metrics["retrieval_calls"] += 1
        vector = await self.embed(vector_query)
        try:
            recalled = self.repository.search(
                vector,
                top_k=self.config.get("vector_top_k", 30),
                exclude_task_id=current_task_id,
            )
        except Exception:
            self.metrics["errors"] += 1
            raise
        cooldown = cooldown_ids or set()
        recalled = [item for item in recalled if item.record.memory_id not in cooldown]
        if not recalled:
            return []
        documents = [
            embedding_text(item.record.content, item.record.scope) for item in recalled
        ]
        started_at = time.monotonic()
        self.metrics["rerank_calls"] += 1
        try:
            response = await self._rerank_call(
                query=rerank_query,
                documents=documents,
                top_n=min(self.config.get("rerank_top_k", 5), len(documents)),
                **self._endpoint_kwargs("rerank"),
            )
        except Exception:
            self.metrics["errors"] += 1
            raise
        finally:
            self.metrics["latency_sec"] += time.monotonic() - started_at
        try:
            raw_results = (
                response.results if hasattr(response, "results") else response["results"]
            )
            selected: list[LTMMatch] = []
            for result in raw_results:
                index = result.index if hasattr(result, "index") else result["index"]
                score = (
                    result.relevance_score
                    if hasattr(result, "relevance_score")
                    else result["relevance_score"]
                )
                if not isinstance(index, int) or not 0 <= index < len(recalled):
                    raise ValueError(f"rerank result index out of range: {index}")
                if float(score) >= self.config.get("min_rerank_score", 0.25):
                    selected.append(replace(recalled[index], rerank_score=float(score)))
            return selected[: self.config.get("rerank_top_k", 5)]
        except Exception as exc:
            self.metrics["errors"] += 1
            if isinstance(exc, ValueError):
                raise
            raise ValueError(f"invalid rerank response: {exc}") from exc
