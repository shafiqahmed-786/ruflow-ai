import asyncio

from backend.services.memory_service import MemoryService


class FakeMongo:
    async def store_application(self, **kwargs):
        return "mongo-id"


class FakeChroma:
    def __init__(self):
        self.resume_calls = 0
        self.jd_calls = 0
        self.persist_calls = 0

    async def store_resume_embedding(self, **kwargs):
        self.resume_calls += 1

    async def store_jd_embedding(self, **kwargs):
        self.jd_calls += 1

    async def persist(self):
        self.persist_calls += 1


def _memory_service():
    service = object.__new__(MemoryService)
    service.mongo = FakeMongo()
    service.chroma = FakeChroma()
    return service


async def _store(service, **kwargs):
    return await service.store_application(
        session_id="session-1",
        jd_role="Backend Engineer",
        company="Example",
        final_scores={"overall": 88.0},
        iterations=2,
        resume_snapshot="Tailored resume",
        cover_snapshot="Cover letter",
        **kwargs,
    )


def test_store_application_skips_persist_without_vectors():
    service = _memory_service()

    mongo_id = asyncio.run(_store(service))

    assert mongo_id == "mongo-id"
    assert service.chroma.persist_calls == 0


def test_store_application_persists_once_for_resume_vector():
    service = _memory_service()

    mongo_id = asyncio.run(
        _store(service, resume_embedding=[0.1, 0.2, 0.3])
    )

    assert mongo_id == "mongo-id"
    assert service.chroma.resume_calls == 1
    assert service.chroma.persist_calls == 1


def test_store_application_persists_once_for_resume_and_jd_vectors():
    service = _memory_service()

    mongo_id = asyncio.run(
        _store(
            service,
            resume_embedding=[0.1, 0.2, 0.3],
            jd_embedding=[0.4, 0.5, 0.6],
            extra_meta={"jd_text": "Backend engineer role"},
        )
    )

    assert mongo_id == "mongo-id"
    assert service.chroma.resume_calls == 1
    assert service.chroma.jd_calls == 1
    assert service.chroma.persist_calls == 1
