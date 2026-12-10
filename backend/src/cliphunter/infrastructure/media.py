"""Run ffmpeg without a shell, and split decoded PCM on sample boundaries."""

import asyncio
import wave
from collections.abc import AsyncIterator
from contextlib import suppress
from functools import partial
from pathlib import Path

from cliphunter.application.pipeline import AudioChunk
from cliphunter.application.processing import AnalysisFailed
from cliphunter.infrastructure.io import run_io

SAMPLE_RATE = 16_000
CHUNK_SECONDS = 300
# Extra time per second of media for decoding audio from a remote original.
EXTRACT_SECONDS_PER_MEDIA_SECOND = 0.1


def input_options(source: str) -> list[str]:
    """Let ffmpeg read signed object-storage URLs, resuming after dropped connections."""
    if source.startswith(("http://", "https://")):
        return [
            "-protocol_whitelist",
            "http,https,tcp,tls,crypto",
            "-reconnect",
            "1",
            "-reconnect_on_network_error",
            "1",
            "-reconnect_delay_max",
            "10",
        ]
    return ["-protocol_whitelist", "file,pipe"]


async def run_media(
    arguments: list[str], *, timeout: float, failure_message: str, capture: bool = False
) -> bytes:
    try:
        process = await asyncio.create_subprocess_exec(
            *arguments,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE if capture else asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
    except OSError:
        raise AnalysisFailed("Сервис обработки видео временно недоступен.") from None
    try:
        output, _ = await asyncio.wait_for(process.communicate(), timeout=timeout)
        if process.returncode:
            raise AnalysisFailed(failure_message)
        return output or b""
    finally:
        if process.returncode is None:
            with suppress(ProcessLookupError):
                process.kill()
            await process.wait()


class FFmpegAudio:
    def __init__(self, *, timeout: float = 180, chunk_seconds: int = CHUNK_SECONDS) -> None:
        self.timeout = timeout
        self.chunk_frames = SAMPLE_RATE * chunk_seconds

    async def extract(self, source: str, audio: Path, duration: float) -> bool:
        stream = await run_media(
            [
                "ffprobe",
                "-v",
                "error",
                *input_options(source)[:2],
                "-select_streams",
                "a:0",
                "-show_entries",
                "stream=index",
                "-of",
                "csv=p=0",
                source,
            ],
            timeout=self.timeout,
            failure_message="Не удалось прочитать аудиодорожку видео.",
            capture=True,
        )
        if not stream.strip():
            return False
        await run_media(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                *input_options(source),
                "-i",
                source,
                "-map",
                "0:a:0",
                "-vn",
                "-ac",
                "1",
                "-ar",
                str(SAMPLE_RATE),
                "-af",
                "aresample=async=1:first_pts=0",
                "-c:a",
                "pcm_s16le",
                "-t",
                f"{duration:.6f}",
                str(audio),
            ],
            timeout=self.timeout + duration * EXTRACT_SECONDS_PER_MEDIA_SECOND,
            failure_message="Не удалось извлечь звук из видео.",
        )
        return True

    async def chunks(self, audio: Path, directory: Path) -> AsyncIterator[AudioChunk]:
        with wave.open(str(audio), "rb") as source:
            params = source.getparams()

            def write_chunk(path: Path) -> None:
                data = source.readframes(self.chunk_frames)
                with wave.open(str(path), "wb") as target:
                    target.setparams(params)
                    target.writeframes(data)

            while source.tell() < source.getnframes():
                start = source.tell()
                path = directory / f"chunk-{start}.wav"
                await run_io(partial(write_chunk, path))
                end = source.tell()
                if end <= start:
                    raise AnalysisFailed("Не удалось разбить аудио на части.")
                yield AudioChunk(path, start / SAMPLE_RATE, (end - start) / SAMPLE_RATE)


class FFmpegClipRenderer:
    def __init__(self, *, timeout: float) -> None:
        self.timeout = timeout

    async def render(self, source: str, output: Path, start: float, end: float) -> None:
        """Seek in the source (HTTP range requests for URLs) and encode only the moment."""
        await run_media(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                *input_options(source),
                "-ss",
                f"{start:.9f}",
                "-i",
                source,
                "-t",
                f"{end - start:.9f}",
                "-map",
                "0:V:0",
                "-map",
                "0:a:0?",
                "-vf",
                "pad=ceil(iw/2)*2:ceil(ih/2)*2",
                "-c:v",
                "libx264",
                "-threads",
                "2",
                "-preset",
                "veryfast",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-movflags",
                "+faststart",
                "-f",
                "mp4",
                str(output),
            ],
            timeout=self.timeout,
            failure_message="Не удалось сформировать клип из исходного видео.",
        )
        stream = await run_media(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "V:0",
                "-show_entries",
                "stream=index",
                "-of",
                "csv=p=0",
                str(output),
            ],
            timeout=self.timeout,
            failure_message="Не удалось проверить готовый клип.",
            capture=True,
        )
        if not stream.strip():
            raise AnalysisFailed("Клип не содержит видеокадров.")
