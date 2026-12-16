import asyncio

from backend.services.memory_service import MongoMemoryClient


class FakeCursor:
    def __init__(self) -> None:
        self.limit_value = None

    def sort(self, *args, **kwargs):
        return self

    def limit(self, value):
        self.limit_value = value
        return self

    async def to_list(self, length):
        assert length == self.limit_value
        return [
            {
                "session_id": "session-1",
                "jd_role": "Backend Engineer",
                "company": "Example",
                "final_scores": {"overall": 88.0},
                "iterations": 2,
                "timestamp": "2026-01-01T00:00:00",
            }
        ]


class FakeCollection:
    def __init__(self) -> None:
        self.find_calls = []
        self.cursor = FakeCursor()

    def find(self, query, projection):
        self.find_calls.append((query, projection))
        return self.cursor


def test_application_summary_query_uses_projection():
    collection = FakeCollection()
    client = object.__new__(MongoMemoryClient)
    client._db_cfg = type(
        "DbConfig",
        (),
        {"mongodb_applications_collection": "applications"},
    )()
    client._db = {"applications": collection}
    client._ensure_connected = lambda: _noop()

    projection = {
        "_id": 0,
        "session_id": 1,
        "jd_role": 1,
        "company": 1,
        "final_scores": 1,
        "iterations": 1,
        "timestamp": 1,
    }

    async def run():
        return await client.retrieve_past_applications(
            limit=10,
            projection=projection,
        )

    records = asyncio.run(run())

    assert len(records) == 1
    assert collection.find_calls == [({}, projection)]
    assert records[0]["resume_snapshot"] == ""


async def _noop():
    return None
