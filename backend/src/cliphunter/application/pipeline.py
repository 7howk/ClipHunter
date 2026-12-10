"""Extract audio, build a timed transcript, and select moments from the text."""

import asyncio
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Protocol

from cliphunter.application.interfaces import ObjectStorage
from cliphunter.application.processing import AnalysisFailed, ProcessingHooks, ProcessingResult
from cliphunter.domain.entities import Highlight, ProcessingStage, TranscriptSegment, Video
from cliphunter.domain.errors import ServiceUnavailable

MIN_TRANSCRIBABLE_SECONDS = 0.01
# Media tools read the original straight from object storage by a signed URL, so
# a long stream is never copied to the worker's disk.
SOURCE_URL_TTL_SECONDS = 12 * 3600


@dataclass(frozen=True)
class AudioChunk:
    path: Path
    start: float
    duration: float


@dataclass(frozen=True)
class SpeechSegment:
    start: float
    end: float
    text: str


class AudioExtractor(Protocol):
    async def extract(self, source: str, audio: Path, duration: float) -> bool:
        """Decode the first audio track of a local path or URL into mono PCM."""
        ...

    def chunks(self, audio: Path, directory: Path) -> AsyncIterator[AudioChunk]: ...


class SpeechToText(Protocol):
    async def transcribe(self, path: Path) -> list[SpeechSegment]: ...


class HighlightRanker(Protocol):
    async def rank(self, segments: Sequence[TranscriptSegment]) -> list[Highlight]: ...


class AnalyzeVideo:
    def __init__(
        self,
        storage: ObjectStorage,
        audio: AudioExtractor,
        speech: SpeechToText,
        ranker: HighlightRanker,
        *,
        concurrency: int = 4,
    ) -> None:
        self.storage = storage
        self.audio = audio
        self.speech = speech
        self.ranker = ranker
        self.concurrency = concurrency

    async def execute(self, video: Video, hooks: ProcessingHooks) -> ProcessingResult:
        if video.storage_key is None or video.duration is None:
            raise AnalysisFailed("Исходное видео не найдено. Загрузите его снова.")
        segments = await hooks.load_transcript()
        if not segments:
            segments = await self._speech_to_text(video, hooks)
            if not segments:
                return ProcessingResult()
            # Saved before ranking: if ranking hits a quota, a retry skips transcription.
            await hooks.save_transcript(segments)
        await hooks.report_stage(ProcessingStage.ANALYZING)
        return ProcessingResult(highlights=await self.ranker.rank(segments))

    async def _speech_to_text(
        self, video: Video, hooks: ProcessingHooks
    ) -> list[TranscriptSegment]:
        assert video.storage_key is not None and video.duration is not None
        with TemporaryDirectory(prefix="cliphunter-processing-") as name:
            directory = Path(name)
            audio = directory / "audio.wav"
            try:
                source = self.storage.sign_internal(
                    video.storage_key, expires_in=SOURCE_URL_TTL_SECONDS
                )
            except ServiceUnavailable:
                raise AnalysisFailed(
                    "Не удалось получить исходное видео. Попробуйте снова."
                ) from None
            if not await self.audio.extract(source, audio, video.duration):
                return []
            await hooks.report_stage(ProcessingStage.TRANSCRIBING)
            segments = await self._transcribe(video, audio, directory)
        segments.sort(key=lambda segment: (segment.start_time, segment.end_time))
        return segments

    async def _transcribe(
        self, video: Video, audio: Path, directory: Path
    ) -> list[TranscriptSegment]:
        """Send several chunks at once; slots bound both requests and chunk files on disk."""
        assert video.duration is not None
        duration = video.duration
        slots = asyncio.Semaphore(self.concurrency)
        results: list[list[TranscriptSegment]] = []

        async def transcribe(chunk: AudioChunk) -> list[TranscriptSegment]:
            try:
                speech = await self.speech.transcribe(chunk.path)
            finally:
                chunk.path.unlink(missing_ok=True)
                slots.release()
            segments = []
            for item in speech:
                start = chunk.start + item.start
                end = min(chunk.start + min(item.end, chunk.duration), duration)
                if item.text.strip() and start < end:
                    segments.append(
                        TranscriptSegment(
                            video_id=video.id,
                            start_time=start,
                            end_time=end,
                            text=item.text.strip(),
                        )
                    )
            return segments

        pending = []
        try:
            async with asyncio.TaskGroup() as tasks:
                async for chunk in self.audio.chunks(audio, directory):
                    if chunk.duration < MIN_TRANSCRIBABLE_SECONDS:
                        chunk.path.unlink(missing_ok=True)
                        continue
                    await slots.acquire()
                    pending.append(tasks.create_task(transcribe(chunk)))
        except ExceptionGroup as group:
            # Surface the first failure itself so its user-facing message survives.
            raise group.exceptions[0] from None
        for task in pending:
            results.append(task.result())
        return [segment for batch in results for segment in batch]
