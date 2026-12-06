import asyncio
import os
import sys
import types
from unittest.mock import Mock, patch

os.environ.setdefault("GEMINI_API_KEY", "test-key")

# sentence-transformers imports scipy/sklearn at module import time, which is
# blocked in this environment. Stub the package so we can exercise the cache
# logic without loading the heavy embedding model stack.
if "sentence_transformers" not in sys.modules:
    sentence_transformers = types.ModuleType("sentence_transformers")
    sentence_transformers.SentenceTransformer = object
    sys.modules["sentence_transformers"] = sentence_transformers

if "motor" not in sys.modules:
    motor = types.ModuleType("motor")
    motor_asyncio = types.ModuleType("motor.motor_asyncio")
    motor_asyncio.AsyncIOMotorClient = object
    motor.motor_asyncio = motor_asyncio
    sys.modules["motor"] = motor
    sys.modules["motor.motor_asyncio"] = motor_asyncio

if "pymongo" not in sys.modules:
    pymongo = types.ModuleType("pymongo")
    pymongo.DESCENDING = -1
    errors = types.ModuleType("pymongo.errors")
    errors.BulkWriteError = type("BulkWriteError", (Exception,), {})
    errors.ConnectionFailure = type("ConnectionFailure", (Exception,), {})
    errors.OperationFailure = type("OperationFailure", (Exception,), {})
    errors.ServerSelectionTimeoutError = type("ServerSelectionTimeoutError", (Exception,), {})
    pymongo.errors = errors
    sys.modules["pymongo"] = pymongo
    sys.modules["pymongo.errors"] = errors

if "chromadb" not in sys.modules:
    chromadb = types.ModuleType("chromadb")
    config = types.ModuleType("chromadb.config")
    config.Settings = object
    chromadb.config = config
    sys.modules["chromadb"] = chromadb
    sys.modules["chromadb.config"] = config

if "rank_bm25" not in sys.modules:
    rank_bm25 = types.ModuleType("rank_bm25")
    rank_bm25.BM25Okapi = object
    sys.modules["rank_bm25"] = rank_bm25

if "google.generativeai" not in sys.modules:
    google = types.ModuleType("google")
    generativeai = types.ModuleType("google.generativeai")
    google.generativeai = generativeai
    sys.modules["google"] = google
    sys.modules["google.generativeai"] = generativeai

if "google.api_core.exceptions" not in sys.modules:
    api_core = types.ModuleType("google.api_core")
    api_exceptions = types.ModuleType("google.api_core.exceptions")
    api_exceptions.GoogleAPICallError = type("GoogleAPICallError", (Exception,), {})
    api_exceptions.RetryError = type("RetryError", (Exception,), {})
    api_core.exceptions = api_exceptions
    sys.modules["google.api_core"] = api_core
    sys.modules["google.api_core.exceptions"] = api_exceptions

from backend.services.memory_optimizer import MemoryOptimizer
from backend.services.pattern_extractor import PatternExtractor
from backend.services.vector_db_service import EmbeddingService


async def _run_cache_expiry_checks() -> None:
    optimizer = MemoryOptimizer(
        memory_service=Mock(),
        embedding_service=Mock(),
        cache_ttl_seconds=0.10,
        cache_max_size=8,
    )

    await optimizer.cache_set("warm-key", {"value": "keep"})
    assert await optimizer.cache_get("warm-key") == {"value": "keep"}

    await asyncio.sleep(0.06)
    assert await optimizer.cache_get("warm-key") == {"value": "keep"}

    await asyncio.sleep(0.06)
    assert await optimizer.cache_get("warm-key") == {"value": "keep"}

    await asyncio.sleep(0.12)
    assert await optimizer.cache_get("warm-key") is None

    await optimizer.cache_set("fresh-key", {"value": "fresh"})
    await asyncio.sleep(0.12)
    assert await optimizer.cache_get("fresh-key") is None


def test_cache_ttl_refreshes_on_hot_access() -> None:
    asyncio.run(_run_cache_expiry_checks())


def test_keyword_extraction_cache_reuses_results() -> None:
    extractor = PatternExtractor(memory_service=Mock())
    resume = """
    Summary: Led a cross-functional engineering team to reduce latency by 40% and
    deliver customer-facing features for 10,000+ users.

    - Built API services and improved release quality.
    - Managed stakeholder communication and technical design.
    """

    first = extractor.extract_keywords(resume, 90.0, top_n=5)
    second = extractor.extract_keywords(resume, 90.0, top_n=5)

    assert first == second
    assert len(extractor._keyword_cache) == 1


def test_tone_and_structure_analysis_cache_reuses_results() -> None:
    extractor = PatternExtractor(memory_service=Mock())
    resume = """
    Summary: Led a cross-functional product team that reduced latency by 40% and
    shipped 3 new APIs serving 10,000+ customers.

    - Architected resilient services and improved release quality.
    - Mentored engineers and partnered with stakeholders.
    """

    first_tone = extractor.extract_tone_markers(resume)
    second_tone = extractor.extract_tone_markers(resume)
    assert first_tone == second_tone
    assert len(extractor._tone_cache) == 1

    first_structure = extractor.extract_structure_patterns(resume)
    second_structure = extractor.extract_structure_patterns(resume)
    assert first_structure == second_structure
    assert len(extractor._structure_cache) == 1


def test_embedding_cache_reuses_exact_text() -> None:
    async def run_check() -> None:
        service = EmbeddingService()
        encode_calls = 0

        class FakeModel:
            def encode(self, text, **kwargs):
                nonlocal encode_calls
                encode_calls += 1
                return __import__("numpy").array([float(len(text)), 1.0])

        service._model = FakeModel()

        first = await service.embed("  repeated resume text  ")
        second = await service.embed("repeated resume text")

        assert first == second
        assert encode_calls == 1
        assert len(service._embedding_cache) == 1

    asyncio.run(run_check())


def test_retrieval_batches_expanded_query_embeddings() -> None:
    from backend.agents.retrieval_agent import _vector_search_jds

    async def run_check() -> None:
        batch_calls = []

        class FakeEmbeddingService:
            async def embed_batch(self, texts):
                batch_calls.append(texts)
                return [[1.0, 0.0], [0.0, 1.0], [0.5, 0.5]]

        class FakeMemory:
            async def find_similar_jds(self, query_vector, top_k):
                return [
                    {
                        "document": f"doc-{query_vector[0]}",
                        "distance": 0.1,
                        "metadata": {},
                    }
                ]

        with patch(
            "backend.agents.retrieval_agent.get_memory_service",
            return_value=FakeMemory(),
        ):
            results = await _vector_search_jds(
                FakeEmbeddingService(),
                ["query one", "query two", "query three"],
                top_k=5,
            )

        assert batch_calls == [["query one", "query two", "query three"]]
        assert len(results) == 3

    asyncio.run(run_check())
