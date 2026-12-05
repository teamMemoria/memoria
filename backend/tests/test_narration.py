import hashlib
import json
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from backend.core.config import Settings
from backend.entities.identity import CurrentUser
from backend.frameworks.narration import clip_identity, clip_key, read_clip, text_hash
from backend.main import create_app
from backend.schemas import DemoProfile
from backend.schemas.reviews import FindingReviewDetail, TeamConversation
from tests.fixtures.data import NORTHWIND
from tests.fixtures.identities import DEV_IDENTITIES
from tests.fixtures.providers import (
    create_fixture_providers,
    load_fixture_data,
)

ALEX = "agent-alex-morgan"
MAYA = "manager-maya-chen"


def store(directory, identity, content=b"ID3-test-generated-narration"):
    key = clip_key(identity)
    (directory / f"{key}.mp3").write_bytes(content)
    (directory / f"{key}.json").write_text(
        json.dumps(
            {"identity": identity, "sha256": hashlib.sha256(content).hexdigest()}
        )
    )
    return content


def write_archive(directory, call):
    """A 25-card scorecard archive built from one fixture call, as the hosted demo uses."""
    card = call.model_dump(by_alias=False)
    card.update(
        id="archive-id",
        findings=[],
        references=[],
        agent_context=None,
        review_request=None,
        decision=None,
        overall_scoring={
            "score": 75,
            "coverage": 100,
            "profile_id": None,
            "profile_version": None,
            "reason": None,
            "weights": None,
        },
        assessment_version={
            "source_id": "0",
            "as_of": "2026-11-01",
            "rules": "test",
            "scoring_method": "calibrated-simulation-midpoint-v1",
            "transcript": "test",
        },
    )
    for criterion in card["criteria"]:
        criterion.update(finding_id=None, reference_id=None)
    archive = directory / "scorecards.json"
    archive.write_text(json.dumps([dict(card, source_id=str(i)) for i in range(25)]))
    return archive


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr("backend.main.DEFAULT_CACHE", tmp_path)
    data = load_fixture_data()
    call = next(c for c in data.calls[NORTHWIND] if c.id == "C1042")
    row = next(c for c in data.conversations[NORTHWIND] if c.id == call.id)
    call.source_id = row.source_id = "0"
    row.synthetic_date = "2026-11-06"
    turn = next(t for t in call.transcript.turns if t.speaker == "Agent")
    identity = clip_identity(turn.text, turn.speaker, "am_michael")
    content = store(tmp_path, identity)

    class Reviews:
        async def get_for_manager(self, org, user, call_id):
            if org == NORTHWIND and user == MAYA and call_id == call.id:
                return FindingReviewDetail(call=call, can_decide=False)
            return None

        async def list_for_manager(self, org, user, status="all", query=""):
            assert (org, user, status, query) == (NORTHWIND, MAYA, "all", "")
            return [TeamConversation.model_validate(dict(row.model_dump(), flag=None))]

    providers = replace(create_fixture_providers(data), reviews=Reviews())
    client = TestClient(
        create_app(providers=providers, settings=Settings(app_env="test"))
    )
    path = f"/conversations/{call.id}/turns/{turn.number}/narration"
    params = {"voice": "am_michael", "text_sha256": text_hash(turn.text)}
    return client, path, params, content, identity, tmp_path, call


def test_narration_reuses_agent_and_manager_access(setup):
    client, path, params, content, *_ = setup
    for role, user in [("agent", ALEX), ("manager", MAYA)]:
        result = client.get(
            "/api/" + role + path, params=params, headers={"X-Dev-User": user}
        )
        assert result.status_code == 200
        assert result.content == content
        assert result.headers["content-type"] == "audio/mpeg"
        assert result.headers["cache-control"] == "private, no-store"
        assert result.headers["x-narration-type"] == "synthetic"


def test_archive_required_requests_cannot_use_regular_calls(setup):
    client, *_ = setup
    actor = {"X-Dev-User": ALEX}
    url = "/api/agent/conversations"
    assert client.get(url, headers=actor).status_code == 200
    archive_header = {"X-Memoria-Archive": "required"}
    for path in ("/health", "/api/demo/profiles", url):
        response = client.get(path, headers={**actor, **archive_header})
        assert response.status_code == 503
        assert "MEMORIA_SIMULATION_FILE" in response.json()["detail"]
    assert (
        client.put(
            "/api/agent/conversations/C1042/context",
            json={"text": "note"},
            headers={**actor, **archive_header},
        ).status_code
        == 503
    )


@pytest.mark.parametrize("public_demo", [False, True], ids=["local", "public"])
def test_archived_demo_reads_and_narration(setup, monkeypatch, public_demo):
    client, path, params, _, identity, directory, call = setup
    if public_demo:
        cache = directory / "narration"
    else:
        cache = directory / "existing-clip-cache"
        monkeypatch.setenv("MEMORIA_SIMULATION_NARRATION_DIR", str(cache))
    cache.mkdir()
    content = store(cache, identity, b"ID3-test-archive-narration")
    providers = client.app.state.providers
    call_id = call.id
    archive = write_archive(directory, call.model_copy(update={"date": None}))

    client = TestClient(
        create_app(
            providers=providers,
            settings=Settings(
                app_env="development" if not public_demo else "test",
                public_demo=public_demo,
                demo_scorecard_file=archive,
            ),
        )
    )
    if not public_demo:
        client.headers["X-Memoria-Archive"] = "required"
        probe = client.get("/health")
        assert probe.status_code == 200
        assert probe.headers["X-Memoria-Archive"] == "active"

    response = client.get(
        f"/api/manager/conversations/{call_id}", headers={"X-Dev-User": MAYA}
    )
    assert response.json()["call"]["id"] == call_id
    assert response.json()["call"]["assessmentSource"] == "simulation"
    assert response.json()["canDecide"] is False
    rows = client.get(
        "/api/manager/conversations?status=processing&q=missing",
        headers={"X-Dev-User": MAYA},
    ).json()
    assert [(row["id"], row["simulationScore"]) for row in rows] == [(call_id, 75)]
    rows = client.get("/api/agent/conversations", headers={"X-Dev-User": ALEX}).json()
    assert [(row["id"], row["simulationScore"]) for row in rows] == [(call_id, 75)]
    assert (rows[0]["date"], rows[0]["syntheticDate"]) == (call.date, "2026-11-06")
    profiles = client.get("/api/demo/profiles").json()
    assert {
        p["id"]: p["conversationCount"] for p in profiles if p["role"] == "agent"
    } == {ALEX: 25}
    assert all(
        p["conversationCount"] is None for p in profiles if p["role"] == "manager"
    )
    assert client.app.state.providers.knowledge is providers.knowledge
    assert (
        client.get(
            f"/api/agent/conversations/{call_id}",
            headers={"X-Dev-User": "agent-sam-rivera"},
        ).status_code
        == 404
    )
    assert (
        client.put(
            f"/api/agent/conversations/{call_id}/context",
            json={"text": "note"},
            headers={"X-Dev-User": ALEX},
        ).status_code
        == 405
    )
    for role, user in [("agent", ALEX), ("manager", MAYA)]:
        result = client.get(
            "/api/" + role + path, params=params, headers={"X-Dev-User": user}
        )
        assert result.status_code == 200
        assert result.content == content


@pytest.mark.parametrize("user", ["agent-sam-rivera", "agent-riley-chen"])
def test_other_agents_and_organizations_cannot_read_audio(setup, user):
    client, path, params, *_ = setup
    assert (
        client.get(
            "/api/agent" + path, params=params, headers={"X-Dev-User": user}
        ).status_code
        == 404
    )
    assert (
        client.get(
            "/api/manager" + path, params=params, headers={"X-Dev-User": user}
        ).status_code
        == 403
    )


def test_stale_text_wrong_role_missing_and_corrupt_clips_fail_closed(setup):
    client, path, params, _, identity, directory, _ = setup

    def get(p):
        return client.get("/api/agent" + path, params=p, headers={"X-Dev-User": ALEX})

    assert (
        get({**params, "text_sha256": text_hash("different words")}).status_code == 409
    )
    assert get({**params, "voice": "af_heart"}).status_code == 422
    assert get({**params, "voice": "af_bella"}).status_code == 503
    (directory / f"{clip_key(identity)}.mp3").write_bytes(b"wrong audio")
    assert get(params).status_code == 503


def test_unknown_turn_and_no_identity_do_not_expose_audio(setup):
    client, path, params, *_ = setup
    assert client.get("/api/agent" + path, params=params).status_code == 401
    missing = path.split("/turns/")[0] + "/turns/999/narration"
    assert (
        client.get(
            "/api/agent" + missing, params=params, headers={"X-Dev-User": ALEX}
        ).status_code
        == 404
    )


def test_cache_identity_covers_exact_unicode_text_role_voice_and_recipe(tmp_path):
    identity = clip_identity("Thanks, [PERSON_1] — café.", "Agent", "am_michael")
    content = store(tmp_path, identity)
    assert read_clip(tmp_path, identity) == content
    for changed in [
        dict(identity, text="Thanks."),
        dict(identity, voice="af_bella"),
        dict(identity, recipe={}),
    ]:
        assert clip_key(changed) != clip_key(identity)
        assert read_clip(tmp_path, changed) is None
    for role in ["System action", "Unknown"]:
        with pytest.raises(ValueError):
            clip_identity("Some action", role, "am_michael")


def test_hosted_demo_profile_picker_and_sign_in_use_the_seeded_ids(setup):
    # The hosted demo: production, public demo, archived scorecards.
    client, _, _, _, _, directory, call = setup
    archive = write_archive(directory, call)

    class Profiles:
        async def list_profiles(self):
            return [
                DemoProfile(
                    id="demo-agent-01",
                    display_name=call.agent_name,
                    role="agent",
                    conversation_count=1,
                ),
                DemoProfile(
                    id="demo-unlisted",
                    display_name=call.agent_name,
                    role="agent",
                    conversation_count=1,
                ),
                DemoProfile(
                    id="demo-manager-01", display_name="Manager", role="manager"
                ),
            ]

    class Identities:
        async def resolve(self, subject, organization_id=None):
            people = {
                "demo-agent-01": DEV_IDENTITIES[ALEX],
                "demo-manager-01": DEV_IDENTITIES[MAYA],
                "demo-unlisted": DEV_IDENTITIES[ALEX],
            }
            if subject not in people:
                return None
            return CurrentUser(subject, NORTHWIND, people[subject].permissions)

    providers = replace(
        client.app.state.providers, demo_profiles=Profiles(), identities=Identities()
    )
    hosted = TestClient(
        create_app(
            providers=providers,
            settings=Settings(
                app_env="production", public_demo=True, demo_scorecard_file=archive
            ),
        )
    )

    profiles = hosted.get("/api/demo/profiles").json()
    assert [(p["id"], p["conversationCount"]) for p in profiles] == [
        ("demo-agent-01", 25),
        ("demo-manager-01", None),
    ]

    def status(path, user):
        return hosted.get(path, headers={"X-Dev-User": user}).status_code

    assert status("/api/agent/conversations", "demo-agent-01") == 200
    # Signed in, then the archive decides what is visible: not an identity error.
    assert status(f"/api/manager/conversations/{call.id}", "demo-manager-01") == 404
    assert status("/api/agent/conversations", "demo-unlisted") == 401
    assert status("/api/agent/conversations", ALEX) == 401
    assert (
        hosted.put(
            f"/api/agent/conversations/{call.id}/context",
            json={"text": "note"},
            headers={"X-Dev-User": "demo-agent-01"},
        ).status_code
        == 405
    )
