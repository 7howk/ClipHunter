from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from cliphunter.application.dto import CreateVideoInput, ImportVideoInput
from cliphunter.application.videos import CreateVideo, GetVideo, ImportVideo
from cliphunter.domain.entities import (
    ClipStatus,
    GeneratedClip,
    Highlight,
    ProcessingStage,
    TranscriptSegment,
    User,
    Video,
    VideoStatus,
)
from cliphunter.domain.errors import Conflict, InvalidInput, NotFound
from cliphunter.infrastructure.config import Settings
from cliphunter.main import create_app
from tests.fakes import OWNER, PROJECT, MemoryDb, MemoryUnitOfWork, make_video


@pytest.mark.parametrize("title", ["", "   ", "x" * 201])
def test_video_rejects_invalid_title(title: str) -> None:
    with pytest.raises(InvalidInput):
        make_video(title=title)


@pytest.mark.parametrize("username", ["ab", "x" * 33, "имя", "with space", "a/b"])
def test_user_rejects_invalid_username(username: str) -> None:
    with pytest.raises(InvalidInput):
        User(username=username, password_hash="hash")


@pytest.mark.parametrize(
    "start,end", [(-1, 1), (1, 1), (2, 1), (0, float("nan")), (0, float("inf"))]
)
def test_transcript_rejects_invalid_timestamps(start: float, end: float) -> None:
    with pytest.raises(InvalidInput):
        TranscriptSegment(video_id=uuid4(), start_time=start, end_time=end, text="text")


def test_highlight_score_and_completed_clip_rules() -> None:
    with pytest.raises(InvalidInput):
        Highlight(
            video_id=uuid4(),
            start_time=0,
            end_time=1,
            score=101,
            category="funny",
            title="Test",
            description="",
            reason="",
        )
    with pytest.raises(InvalidInput):
        GeneratedClip(video_id=uuid4(), highlight_id=uuid4(), status=ClipStatus.COMPLETED)


def test_import_lifecycle_hands_video_to_analysis() -> None:
    url = "https://www.twitch.tv/videos/123"
    video = Video.import_from(project_id=PROJECT.id, url=url, title=None)
    assert (video.status, video.stage, video.title) == (
        VideoStatus.IMPORTING,
        ProcessingStage.DOWNLOADING,
        url,
    )
    video.complete_import(
        filename="source.mp4", storage_key="key", size=10, duration=3600, title="Стрим 1"
    )
    assert video.status == VideoStatus.PROCESSING and video.stage is None
    assert video.title == "Стрим 1"
    with pytest.raises(Conflict):
        video.fail_import("late")


def test_failed_import_can_be_retried_and_keeps_custom_title() -> None:
    video = Video.import_from(project_id=PROJECT.id, url="https://youtu.be/x", title="Моё")
    video.fail_import("Видео недоступно")
    assert video.status == VideoStatus.IMPORT_FAILED and video.error == "Видео недоступно"
    video.retry_import()
    assert video.status == VideoStatus.IMPORTING and video.error is None
    video.complete_import(filename="s.mkv", storage_key="k", size=1, duration=1, title="Чужое")
    assert video.title == "Моё"
    with pytest.raises(InvalidInput):
        Video(project_id=PROJECT.id, title="x", status=VideoStatus.IMPORTING)


@pytest.mark.anyio
async def test_create_and_get_video_use_cases() -> None:
    store: dict[UUID, Video] = {}
    db = MemoryDb()
    data = CreateVideoInput(title=" Test ")
    result = await CreateVideo(MemoryUnitOfWork(store, db)).execute(OWNER, PROJECT.id, data)
    assert result.title == "Test" and result.status == "created"
    assert result.project_id == PROJECT.id and result.source_url is None
    found = await GetVideo(MemoryUnitOfWork(store, db)).execute(OWNER, result.id)
    assert found == result
    with pytest.raises(NotFound):
        await GetVideo(MemoryUnitOfWork(store, db)).execute(uuid4(), result.id)
    with pytest.raises(NotFound):
        await CreateVideo(MemoryUnitOfWork(store, db)).execute(uuid4(), PROJECT.id, data)


@pytest.mark.anyio
@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://example.com/video.mp4",
        "http://localhost:9000/bucket",
        "http://127.0.0.1/video",
        "http://10.0.0.5/video",
        "http://[::1]/video",
        "http://169.254.169.254/latest/meta-data",
        "http://minio:9000/cliphunter",
        "https://user:pass@youtube.com/watch?v=x",
        "https://youtube.com:9000/watch?v=x",
        "https://youtube.com:99999/watch?v=x",
    ],
)
async def test_import_rejects_local_and_non_http_links(url: str) -> None:
    store: dict[UUID, Video] = {}
    with pytest.raises(InvalidInput):
        await ImportVideo(MemoryUnitOfWork(store)).execute(
            OWNER, PROJECT.id, ImportVideoInput(url=url)
        )
    assert not store


def client_for(store: dict[UUID, Video], db: MemoryDb) -> TestClient:
    app = create_app(
        Settings(_env_file=None, database_url=None), lambda: MemoryUnitOfWork(store, db)
    )
    return TestClient(app)


def register(client: TestClient, username: str) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/register", json={"username": username, "password": "password123"}
    )
    assert response.status_code == 201, response.text
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie and "Path=/api" in cookie and "samesite=lax" in cookie.lower()
    user: dict[str, str] = response.json()
    assert "password_hash" not in user
    return user


def test_auth_flow_and_session_cookie() -> None:
    store: dict[UUID, Video] = {}
    with client_for(store, MemoryDb()) as client:
        assert client.get("/api/v1/auth/me").status_code == 401
        assert client.get("/api/v1/projects").json()["error"]["code"] == "unauthorized"
        user = register(client, "Streamer")
        assert client.get("/api/v1/auth/me").json()["username"] == "Streamer"
        duplicate = client.post(
            "/api/v1/auth/register", json={"username": "streamer", "password": "password123"}
        )
        assert duplicate.status_code == 409
        assert client.post("/api/v1/auth/logout").status_code == 204
        assert client.get("/api/v1/auth/me").status_code == 401
        wrong = client.post(
            "/api/v1/auth/login", json={"username": "streamer", "password": "wrong-password"}
        )
        assert wrong.status_code == 401 and wrong.json()["error"]["code"] == "invalid_credentials"
        unknown = client.post(
            "/api/v1/auth/login", json={"username": "nobody", "password": "password123"}
        )
        assert unknown.status_code == 401
        login = client.post(
            "/api/v1/auth/login", json={"username": "STREAMER", "password": "password123"}
        )
        assert login.status_code == 200 and login.json()["id"] == user["id"]
        assert client.get("/api/v1/auth/me").status_code == 200
        short = client.post("/api/v1/auth/register", json={"username": "ab", "password": "1"})
        assert short.status_code == 422


def test_projects_and_videos_are_private_to_their_owner() -> None:
    store: dict[UUID, Video] = {}
    db = MemoryDb()
    with client_for(store, db) as alice, client_for(store, db) as bob:
        register(alice, "alice")
        register(bob, "bob")
        created = alice.post("/api/v1/projects", json={"title": " Стримы "})
        assert created.status_code == 201
        project = created.json()
        assert project["title"] == "Стримы" and project["video_count"] == 0
        base = f"/api/v1/projects/{project['id']}"
        assert alice.get(created.headers["location"]).json() == project

        video = alice.post(f"{base}/videos", json={"title": "Файл"})
        assert video.status_code == 201
        imported = alice.post(
            f"{base}/videos/import", json={"url": "https://www.youtube.com/watch?v=abc"}
        )
        assert imported.status_code == 202
        imported_video = imported.json()
        assert imported_video["status"] == "importing"
        assert imported_video["source_url"] == "https://www.youtube.com/watch?v=abc"
        status = alice.get(f"/api/v1/videos/{imported_video['id']}/status").json()
        assert status["stage"] == "downloading"

        page = alice.get(f"{base}/videos").json()
        assert page["total"] == 2 and {v["project_id"] for v in page["items"]} == {project["id"]}
        assert alice.get("/api/v1/projects").json()["items"][0]["video_count"] == 2
        renamed = alice.patch(base, json={"title": "Нарезки"})
        assert renamed.json()["title"] == "Нарезки"

        video_url = f"/api/v1/videos/{video.json()['id']}"
        assert alice.get(video_url).status_code == 200
        assert alice.get(video_url + "/highlights").json() == {"items": [], "min_score": 60}
        assert alice.post(video_url + "/process").status_code == 409

        # Another account sees neither the project nor anything inside it.
        assert bob.get("/api/v1/projects").json()["total"] == 0
        for method, url in [
            ("GET", base),
            ("PATCH", base),
            ("DELETE", base),
            ("GET", f"{base}/videos"),
            ("POST", f"{base}/videos"),
            ("GET", video_url),
            ("GET", video_url + "/status"),
            ("GET", video_url + "/highlights"),
            ("POST", video_url + "/process"),
            ("DELETE", video_url),
        ]:
            response = bob.request(method, url, json={"title": "x"})
            assert response.status_code == 404, (method, url)

        assert alice.delete(video_url).status_code == 204
        assert alice.get(video_url).status_code == 404
        assert alice.delete(base).status_code == 204
        assert alice.get(base).status_code == 404
        assert not store


def test_failed_import_is_retried_by_process() -> None:
    url = "https://vk.com/video-1_2"
    video = Video.import_from(project_id=PROJECT.id, url=url, title=None)
    video.fail_import("Видео недоступно")
    store = {video.id: video}
    db = MemoryDb()
    with client_for(store, db) as client:
        register(client, "owner")
        # Hand the fixture project to the registered user.
        user_id = next(iter(db.users))
        db.projects[PROJECT.id].owner_id = user_id
        response = client.post(f"/api/v1/videos/{video.id}/process")
        assert response.status_code == 202 and response.json()["status"] == "importing"


def test_validation_and_missing_resources() -> None:
    with client_for({}, MemoryDb()) as client:
        register(client, "checker")
        assert client.post("/api/v1/projects", json={"title": "  "}).status_code == 422
        assert client.get("/api/v1/projects?limit=0").status_code == 422
        missing = f"/api/v1/videos/{uuid4()}"
        assert client.get(missing).status_code == 404
        assert client.post(missing + "/process").status_code == 404
        assert client.get("/api/v1/videos/not-a-uuid").json()["error"]["code"] == "validation_error"
        assert client.get(f"/api/v1/highlights/{uuid4()}").status_code == 404
        assert client.get(f"/api/v1/clips/{uuid4()}").status_code == 404


def test_unconfigured_database_has_safe_error() -> None:
    with TestClient(create_app(Settings(_env_file=None, database_url=None))) as client:
        response = client.get("/api/v1/projects")
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "service_unavailable"
        assert client.get("/missing").json()["error"]["code"] == "http_error"


def test_settings_threshold_and_password_change() -> None:
    store: dict[UUID, Video] = {}
    db = MemoryDb()
    with client_for(store, db) as client, client_for(store, db) as other_device:
        register(client, "tuner")
        assert client.get("/api/v1/settings").json() == {"min_score": 60}
        assert client.patch("/api/v1/settings", json={"min_score": 101}).status_code == 422
        assert client.patch("/api/v1/settings", json={"min_score": 35}).json() == {"min_score": 35}
        assert client.get("/api/v1/settings").json() == {"min_score": 35}

        login = {"username": "tuner", "password": "password123"}
        assert other_device.post("/api/v1/auth/login", json=login).status_code == 200
        wrong = client.post(
            "/api/v1/auth/password",
            json={"current_password": "nope-nope", "new_password": "new-password-1"},
        )
        assert wrong.status_code == 401
        changed = client.post(
            "/api/v1/auth/password",
            json={"current_password": "password123", "new_password": "new-password-1"},
        )
        assert changed.status_code == 204
        # This session stays; other devices are signed out.
        assert client.get("/api/v1/auth/me").status_code == 200
        assert other_device.get("/api/v1/auth/me").status_code == 401
        assert other_device.post("/api/v1/auth/login", json=login).status_code == 401
        relogin = {"username": "tuner", "password": "new-password-1"}
        assert other_device.post("/api/v1/auth/login", json=relogin).status_code == 200
    with client_for(store, db) as anonymous:
        assert anonymous.get("/api/v1/settings").status_code == 401


def test_highlight_threshold_comes_from_settings_or_query() -> None:
    video = make_video()
    store = {video.id: video}
    db = MemoryDb()
    with client_for(store, db) as client:
        register(client, "viewer")
        db.projects[PROJECT.id].owner_id = next(iter(db.users))
        url = f"/api/v1/videos/{video.id}/highlights"
        assert client.get(url).json()["min_score"] == 60
        client.patch("/api/v1/settings", json={"min_score": 25})
        assert client.get(url).json()["min_score"] == 25
        assert client.get(url + "?min_score=80").json()["min_score"] == 80
        assert client.get(url + "?min_score=-1").status_code == 422


class ViewStorage:
    def sign_view(self, key: str, content_type: str, *, expires_in: int) -> str:
        return f"https://files.test/{key}?type={content_type}&ttl={expires_in}"


def test_video_source_link_for_the_player() -> None:
    ready = make_video(title="С файлом")
    ready.attach_video(
        filename="source.mkv", storage_key=f"videos/{ready.id}/original/a.mkv", size=1, duration=9
    )
    empty = make_video(title="Без файла")
    store = {ready.id: ready, empty.id: empty}
    db = MemoryDb()
    app = create_app(
        Settings(_env_file=None, database_url=None),
        lambda: MemoryUnitOfWork(store, db),
        storage=ViewStorage(),  # type: ignore[arg-type]
    )
    with TestClient(app) as client, TestClient(app) as stranger:
        register(client, "player")
        register(stranger, "stranger")
        db.projects[PROJECT.id].owner_id = next(
            user.id for user in db.users.values() if user.username == "player"
        )
        source = client.get(f"/api/v1/videos/{ready.id}/source").json()
        assert source["content_type"] == "video/webm"
        assert source["url"].startswith(f"https://files.test/videos/{ready.id}/original/")
        assert "ttl=21600" in source["url"]
        assert client.get(f"/api/v1/videos/{empty.id}/source").status_code == 409
        assert stranger.get(f"/api/v1/videos/{ready.id}/source").status_code == 404
