"""Exercise Groq payloads, retries, alignment and validation with an HTTP mock."""

import json
import wave
from collections.abc import AsyncIterator, Sequence
from pathlib import Path

import pytest
from httpx2 import AsyncClient, MockTransport, ReadTimeout, Request, Response

from cliphunter.application.pipeline import AnalyzeVideo, AudioChunk
from cliphunter.application.processing import AnalysisFailed, ProcessingHooks
from cliphunter.domain.entities import ProcessingStage, TranscriptSegment
from cliphunter.infrastructure.groq import MAX_AUDIO_BYTES, GroqAnalysis
from cliphunter.infrastructure.media import SAMPLE_RATE, FFmpegAudio
from tests.fakes import make_video

pytestmark = pytest.mark.anyio

BASE_URL = "https://api.groq.com/openai/v1/"
STT = "whisper-large-v3-turbo"
LLM = "openai/gpt-oss-120b"


def choice(highlights: list[dict[str, str | int]]) -> Response:
    return Response(
        200,
        json={
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {"content": json.dumps({"highlights": highlights})},
                }
            ]
        },
    )


def candidate(**overrides: str | int) -> dict[str, str | int]:
    return {
        "start_segment": 0,
        "end_segment": 1,
        "score": 82,
        "category": "surprise",
        "title": "Неожиданный ответ",
        "description": "Герой объясняет свой выбор.",
        "reason": "Ответ меняет смысл предыдущей реплики.",
        **overrides,
    }


class Storage:
    def sign_internal(self, key: str, *, expires_in: int) -> str:
        assert key == "source" and expires_in > 0
        return "https://storage.test/source?signature"


class Audio:
    workspace: Path

    async def extract(self, source: str, audio: Path, duration: float) -> bool:
        assert source == "https://storage.test/source?signature"
        assert duration == 600
        self.workspace = audio.parent
        return True

    async def chunks(self, audio: Path, directory: Path) -> AsyncIterator[AudioChunk]:
        for start, duration in [(0, 300), (300, 299.995), (599.995, 0.005)]:
            path = directory / f"chunk-{start}.wav"
            path.write_bytes(b"test audio")
            yield AudioChunk(path, start, duration)


async def test_pipeline_aligns_chunks_and_resolves_highlight_on_transcript() -> None:
    requests: list[str] = []

    def handle(request: Request) -> Response:
        requests.append(request.url.path)
        if request.url.path.endswith("/audio/transcriptions"):
            assert b"verbose_json" in request.content
            assert b"timestamp_granularities[]" in request.content
            assert STT.encode() in request.content
            return Response(
                200, json={"segments": [{"start": 1.5, "end": 3.25, "text": "А вот и ответ."}]}
            )
        payload = json.loads(request.content)
        assert payload["model"] == LLM
        assert payload["response_format"]["json_schema"]["strict"] is True
        transcript = json.loads(payload["messages"][1]["content"])
        assert [item["id"] for item in transcript] == [0, 1]
        assert all("start_time" not in item for item in transcript)
        return choice([candidate()])

    video = make_video(title="Pipeline")
    video.attach_video(filename="original.mkv", storage_key="source", size=10, duration=600)
    stages = []

    async def stage(value: ProcessingStage) -> None:
        stages.append(value)

    saved: list[TranscriptSegment] = []

    async def load() -> list[TranscriptSegment]:
        return list(saved)

    async def save(segments: Sequence[TranscriptSegment]) -> None:
        saved[:] = segments

    hooks = ProcessingHooks(stage, load, save)

    audio = Audio()
    async with AsyncClient(base_url=BASE_URL, transport=MockTransport(handle)) as client:
        groq = GroqAnalysis(client, stt_model=STT, llm_model=LLM)
        result = await AnalyzeVideo(Storage(), audio, groq, groq).execute(video, hooks)
        assert not audio.workspace.exists()
        assert stages == [ProcessingStage.TRANSCRIBING, ProcessingStage.ANALYZING]
        assert len(requests) == 3
        assert [(item.start_time, item.end_time) for item in saved] == [
            (1.5, 3.25),
            (301.5, 303.25),
        ]
        assert result.segments == []
        assert [(item.start_time, item.end_time, item.score) for item in result.highlights] == [
            (1.5, 303.25, 82)
        ]
        # A retry reuses the saved transcript: only ranking is requested again.
        stages.clear()
        await AnalyzeVideo(Storage(), audio, groq, groq).execute(video, hooks)
        assert stages == [ProcessingStage.ANALYZING]
        assert requests[3:] == ["/openai/v1/chat/completions"]


@pytest.mark.parametrize(
    "override",
    [
        {"score": 101},
        {"category": "unknown"},
        {"start_time": 0},
        {"title": "Неверный\0текст"},
    ],
)
async def test_rank_rejects_invalid_llm_output(override: dict[str, str | int]) -> None:
    video = make_video(title="Pipeline")
    segments = [
        TranscriptSegment(video_id=video.id, start_time=start, end_time=start + 1, text="Тест")
        for start in (0, 2)
    ]
    transport = MockTransport(lambda _: choice([candidate(**override)]))
    async with AsyncClient(base_url=BASE_URL, transport=transport) as client:
        groq = GroqAnalysis(client, stt_model=STT, llm_model=LLM)
        with pytest.raises(AnalysisFailed, match="некорректный результат"):
            await groq.rank(segments)


@pytest.mark.parametrize("override", [{"end_segment": 2}, {"start_segment": 1, "end_segment": 0}])
async def test_rank_skips_moments_with_invalid_boundaries(override: dict[str, int]) -> None:
    video = make_video(title="Pipeline")
    segments = [
        TranscriptSegment(video_id=video.id, start_time=start, end_time=start + 1, text="Тест")
        for start in (0, 2)
    ]
    transport = MockTransport(lambda _: choice([candidate(**override), candidate()]))
    async with AsyncClient(base_url=BASE_URL, transport=transport) as client:
        groq = GroqAnalysis(client, stt_model=STT, llm_model=LLM)
        highlights = await groq.rank(segments)
    assert [(item.start_time, item.end_time) for item in highlights] == [(0, 3)]


async def test_schema_failures_are_retried_and_a_bad_batch_is_skipped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("cliphunter.infrastructure.groq.MAX_LLM_TRANSCRIPT_BYTES", 200)
    video = make_video(title="Pipeline")
    segments = [
        TranscriptSegment(
            video_id=video.id, start_time=index * 2, end_time=index * 2 + 1, text=text
        )
        for index, text in enumerate(["Первая реплика ряда " * 4, "Вторая реплика ряда " * 4])
    ]
    calls: list[str] = []

    def handle(request: Request) -> Response:
        transcript = json.loads(json.loads(request.content)["messages"][1]["content"])
        batch = "first" if transcript[0]["id"] == 0 else "second"
        calls.append(batch)
        failed = {"error": {"code": "json_validate_failed", "message": "schema"}}
        if batch == "first" and calls.count("first") == 1:
            return Response(400, json=failed)
        if batch == "second":
            return Response(400, json=failed)
        return choice([candidate(start_segment=0, end_segment=0)])

    async with AsyncClient(base_url=BASE_URL, transport=MockTransport(handle)) as client:
        groq = GroqAnalysis(client, stt_model=STT, llm_model=LLM)
        highlights = await groq.rank(segments)
    assert [(item.start_time, item.end_time) for item in highlights] == [(0, 1)]
    # The first batch succeeded on retry; the second gave up after its retries.
    assert calls.count("first") == 2 and calls.count("second") == 3


class FakeClock:
    """Time that advances only when the code under test sleeps."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.now = 1000.0
        self.delays: list[float] = []
        monkeypatch.setattr("cliphunter.infrastructure.groq.asyncio.sleep", self.sleep)
        monkeypatch.setattr("cliphunter.infrastructure.groq.time.monotonic", lambda: self.now)

    async def sleep(self, delay: float) -> None:
        self.delays.append(delay)
        self.now += delay


def wave_file(tmp_path: Path) -> Path:
    path = tmp_path / "part.wav"
    path.write_bytes(b"fake wave")
    return path


@pytest.mark.parametrize(
    ("status", "attempts", "expected"),
    [
        (401, 1, "Проверьте ключ API"),
        (413, 1, "превышает допустимый размер"),
        (503, 5, "временно недоступен"),
        (None, 5, "временно недоступен"),
    ],
)
async def test_transcription_errors_are_bounded_and_safe(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    status: int | None,
    attempts: int,
    expected: str,
) -> None:
    FakeClock(monkeypatch)
    calls = 0

    def handle(request: Request) -> Response:
        nonlocal calls
        calls += 1
        assert b"fake wave" in request.content
        if status is None:
            raise ReadTimeout("/private/temp/path", request=request)
        return Response(status, text="Private Groq diagnostic")

    async with AsyncClient(base_url=BASE_URL, transport=MockTransport(handle)) as client:
        groq = GroqAnalysis(client, stt_model=STT, llm_model=LLM)
        with pytest.raises(AnalysisFailed, match=expected) as exc:
            await groq.transcribe(wave_file(tmp_path))
    assert "Private" not in str(exc.value) and "/private" not in str(exc.value)
    assert calls == attempts


async def test_rate_limits_are_waited_out_then_fall_back_to_next_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = FakeClock(monkeypatch)
    models: list[str] = []

    def handle(request: Request) -> Response:
        model = "fallback" if b"fallback" in request.content else STT
        models.append(model)
        if model == STT and len(models) <= 2:
            # Per-minute limit: the reset header says when to try again.
            return Response(429, headers={"x-ratelimit-reset-requests": "1m2.5s"})
        if model == STT:
            # Daily quota: hours away, so switch to the next model instead of waiting.
            return Response(429, headers={"Retry-After": "40000"})
        return Response(200, json={"segments": [{"start": 0, "end": 1, "text": "Ок"}]})

    async with AsyncClient(base_url=BASE_URL, transport=MockTransport(handle)) as client:
        groq = GroqAnalysis(client, stt_model=STT, llm_model=LLM, stt_fallbacks=["fallback"])
        segments = await groq.transcribe(wave_file(tmp_path))
        assert [item.text for item in segments] == ["Ок"]
        assert models == [STT, STT, STT, "fallback"]
        assert all(62.5 <= delay <= 75 for delay in clock.delays)
        # The spent model is remembered: the next chunk goes straight to the fallback.
        await groq.transcribe(wave_file(tmp_path))
        assert models[4:] == ["fallback"]


async def test_endless_rate_limit_is_bounded_and_backs_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = FakeClock(monkeypatch)
    calls = 0

    def handle(request: Request) -> Response:
        nonlocal calls
        calls += 1
        return Response(429)

    async with AsyncClient(base_url=BASE_URL, transport=MockTransport(handle)) as client:
        groq = GroqAnalysis(client, stt_model=STT, llm_model=LLM, stt_fallbacks=["other"])
        with pytest.raises(AnalysisFailed, match="Лимит сервиса обработки"):
            await groq.transcribe(wave_file(tmp_path))
    # Exponential backoff up to a minute: about 25 calls per model, not thousands.
    assert calls < 60
    assert sum(clock.delays) < 2 * 20 * 60 * 1.2
    assert clock.delays[1] > clock.delays[0]


async def test_oversized_chunk_does_not_call_groq(tmp_path: Path) -> None:
    path = tmp_path / "huge.wav"
    with path.open("wb") as file:
        file.truncate(MAX_AUDIO_BYTES + 1)
    transport = MockTransport(lambda _: pytest.fail("Oversized audio must never be submitted"))
    async with AsyncClient(base_url=BASE_URL, transport=transport) as client:
        groq = GroqAnalysis(client, stt_model=STT, llm_model=LLM)
        with pytest.raises(AnalysisFailed, match="превышает допустимый размер"):
            await groq.transcribe(path)


async def test_pcm_chunks_use_exact_sample_offsets(tmp_path: Path) -> None:
    path = tmp_path / "audio.wav"
    with wave.open(str(path), "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(SAMPLE_RATE)
        audio.writeframes(bytes(2 * (2 * SAMPLE_RATE + 13)))
    chunks = [chunk async for chunk in FFmpegAudio(chunk_seconds=1).chunks(path, tmp_path)]
    assert [(chunk.start, chunk.duration) for chunk in chunks] == [
        (0, 1),
        (1, 1),
        (2, 13 / SAMPLE_RATE),
    ]
    with wave.open(str(chunks[-1].path), "rb") as tail:
        assert tail.getnframes() == 13


async def test_batches_start_on_different_models_to_use_both_quotas(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("cliphunter.infrastructure.groq.MAX_LLM_TRANSCRIPT_BYTES", 200)
    video = make_video(title="Pipeline")
    segments = [
        TranscriptSegment(video_id=video.id, start_time=i * 2, end_time=i * 2 + 1, text=t * 4)
        for i, t in enumerate(["Первая реплика ряда ", "Вторая реплика ряда "])
    ]
    used: list[tuple[int, str]] = []

    def handle(request: Request) -> Response:
        payload = json.loads(request.content)
        first_id = json.loads(payload["messages"][1]["content"])[0]["id"]
        used.append((first_id, payload["model"]))
        return choice([candidate(start_segment=first_id, end_segment=first_id)])

    async with AsyncClient(base_url=BASE_URL, transport=MockTransport(handle)) as client:
        groq = GroqAnalysis(
            client, stt_model=STT, llm_model=LLM, llm_fallbacks=["second"], ranking_concurrency=2
        )
        highlights = await groq.rank(segments)
    assert sorted(used) == [(0, LLM), (1, "second")]
    assert len(highlights) == 2


async def test_model_missing_at_provider_is_skipped_and_reasoning_can_be_omitted() -> None:
    video = make_video(title="Pipeline")
    segments = [
        TranscriptSegment(video_id=video.id, start_time=0, end_time=1, text="Тест"),
    ]
    payloads: list[dict[str, object]] = []

    def handle(request: Request) -> Response:
        payload = json.loads(request.content)
        payloads.append(payload)
        if payload["model"] == "unknown":
            return Response(404, json={"error": {"code": "model_not_found"}})
        return choice([candidate(start_segment=0, end_segment=0)])

    async with AsyncClient(base_url=BASE_URL, transport=MockTransport(handle)) as client:
        groq = GroqAnalysis(
            client, stt_model=STT, llm_model="unknown", llm_fallbacks=[LLM], reasoning_effort=None
        )
        highlights = await groq.rank(segments)
    assert len(highlights) == 1
    assert [p["model"] for p in payloads] == ["unknown", LLM]
    assert all("reasoning_effort" not in p for p in payloads)
