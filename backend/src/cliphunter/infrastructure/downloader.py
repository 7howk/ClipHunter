"""yt-dlp in a subprocess: probe a link, reject what cannot be cut, then download fast."""

import asyncio
import ipaddress
import json
import logging
import shutil
import socket
import sys
from collections.abc import Awaitable, Callable
from contextlib import suppress
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from cliphunter.application.imports import DownloadedVideo, DownloadFailed

logger = logging.getLogger(__name__)
PROBE_TIMEOUT_SECONDS = 180
# Room for separate video and audio tracks plus the merged file, and a safety margin.
DISK_FACTOR = 2.2
DISK_MARGIN_BYTES = 1024**3
LOCAL_ADDRESS = "Ссылки на локальные и внутренние адреса не поддерживаются."
Resolver = Callable[[str], Awaitable[list[str]]]


async def resolve_host(host: str) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
    return [str(info[4][0]) for info in infos]


def format_size(size: int) -> str:
    return f"{size / 1024**3:g} ГБ" if size >= 1024**3 else f"{size // 1024**2} МБ"


UNSUPPORTED = (
    "Этот сайт не поддерживается. Подойдут YouTube, Twitch, VK Видео, Rutube, Kick "
    "и другие видеоплатформы, либо загрузите файл."
)
# Lower-case fragments of yt-dlp errors mapped to messages users can act on.
KNOWN_ERRORS = (
    (("unsupported url", "no suitable extractor"), UNSUPPORTED),
    (
        ("sign in to confirm", "not a bot", "http error 429"),
        "Сайт временно ограничил скачивание с сервера. Попробуйте позже или загрузите файл.",
    ),
    (
        (
            "private video",
            "members-only",
            "subscriber",
            "login required",
            "requires authentication",
            "sign in to view",
            "log in",
        ),
        "Видео закрыто или доступно только после входа. Загрузите файл вручную.",
    ),
    (
        ("not available in your country", "geo restrict", "geo-restrict"),
        "Видео недоступно в регионе сервера. Загрузите файл вручную.",
    ),
    (
        ("video unavailable", "has been removed", "does not exist", "http error 404", "not found"),
        "Видео недоступно или удалено. Проверьте ссылку.",
    ),
)


def explain(stderr: bytes) -> str:
    text = stderr.decode(errors="ignore").lower()
    for fragments, message in KNOWN_ERRORS:
        if any(fragment in text for fragment in fragments):
            return message
    return "Не удалось скачать видео по ссылке. Проверьте её и попробуйте снова."


def format_hours(seconds: float) -> str:
    hours = seconds / 3600
    return f"{hours:g} ч" if hours >= 1 else f"{seconds / 60:g} мин"


class YtDlpDownloader:
    def __init__(
        self,
        *,
        format: str,
        max_bytes: int,
        max_duration: float,
        concurrent_fragments: int = 8,
        cookies_file: Path | None = None,
        command: tuple[str, ...] = (sys.executable, "-m", "yt_dlp"),
        resolve: Resolver = resolve_host,
    ) -> None:
        self.resolve = resolve
        self.format = format
        self.max_bytes = max_bytes
        self.max_duration = max_duration
        self.concurrent_fragments = concurrent_fragments
        self.cookies_file = cookies_file
        self.command = command

    async def download(self, url: str, directory: Path) -> DownloadedVideo:
        await self._require_public_host(url)
        common = self._common_options(directory)
        info = await self._probe(url, common)
        self._require_disk_space(info, directory)
        info_path = directory / "info.json"
        info_path.write_text(json.dumps(info), encoding="utf-8")
        output = await self._run(
            [
                *common,
                "--load-info-json",
                str(info_path),
                "--format",
                self.format,
                "--merge-output-format",
                "mp4/mkv",
                "--concurrent-fragments",
                str(self.concurrent_fragments),
                "--max-filesize",
                str(self.max_bytes),
                "--output",
                str(directory / "source.%(ext)s"),
                "--print",
                "after_move:filepath",
                "--no-simulate",
            ],
            timeout=None,
        )
        lines = [line for line in output.decode(errors="ignore").splitlines() if line.strip()]
        path = Path(lines[-1].strip()).resolve() if lines else None
        if path is None or path.parent != directory.resolve() or not path.is_file():
            raise DownloadFailed(
                f"Видео больше допустимого размера ({format_size(self.max_bytes)}) "
                "или сайт не отдал файл."
            )
        if path.stat().st_size > self.max_bytes:
            raise DownloadFailed(
                f"Видео больше допустимого размера ({format_size(self.max_bytes)})."
            )
        title = info.get("title")
        return DownloadedVideo(path=path, title=title if isinstance(title, str) else None)

    async def _require_public_host(self, url: str) -> None:
        """Resolve the host: a public-looking name may point into the server's network."""
        host = urlsplit(url).hostname
        if not host:
            raise DownloadFailed(UNSUPPORTED)
        try:
            addresses = await self.resolve(host)
        except OSError:
            raise DownloadFailed("Сайт по ссылке не найден. Проверьте адрес.") from None
        if not addresses or not all(ipaddress.ip_address(a).is_global for a in addresses):
            raise DownloadFailed(LOCAL_ADDRESS)

    def _require_disk_space(self, info: dict[str, Any], directory: Path) -> None:
        size = info.get("filesize") or info.get("filesize_approx")
        if not isinstance(size, int | float) or size <= 0:
            return
        if size > self.max_bytes:
            raise DownloadFailed(
                f"Видео больше допустимого размера ({format_size(self.max_bytes)})."
            )
        if shutil.disk_usage(directory).free < size * DISK_FACTOR + DISK_MARGIN_BYTES:
            raise DownloadFailed("На сервере сейчас недостаточно места для этого видео.")

    def _common_options(self, directory: Path) -> list[str]:
        options = [
            "--ignore-config",
            "--no-playlist",
            "--no-warnings",
            "--no-progress",
            # Only site extractors bound to their own domains: generic and Mediasite
            # accept any host and would let a link reach the server's internal network.
            "--use-extractors",
            "default,-generic,-Mediasite.*",
            "--socket-timeout",
            "30",
            "--retries",
            "5",
            "--fragment-retries",
            "10",
            "--cache-dir",
            str(directory / "cache"),
        ]
        if self.cookies_file is not None and self.cookies_file.is_file():
            # yt-dlp rewrites the cookie jar; keep the mounted original untouched.
            copy = directory / "cookies.txt"
            shutil.copyfile(self.cookies_file, copy)
            options += ["--cookies", str(copy)]
        return options

    async def _probe(self, url: str, common: list[str]) -> dict[str, Any]:
        output = await self._run(
            [*common, "--dump-single-json", "--", url], timeout=PROBE_TIMEOUT_SECONDS
        )
        try:
            info = json.loads(output)
        except ValueError:
            raise DownloadFailed(UNSUPPORTED) from None
        if not isinstance(info, dict):
            raise DownloadFailed(UNSUPPORTED)
        if info.get("_type") in ("playlist", "multi_video"):
            raise DownloadFailed("Ссылка ведёт на плейлист или канал. Укажите одно видео.")
        if info.get("is_live") or info.get("live_status") in ("is_live", "is_upcoming"):
            raise DownloadFailed("Идёт прямой эфир. Добавьте ссылку на запись после его окончания.")
        if info.get("live_status") == "post_live":
            raise DownloadFailed("Запись эфира ещё обрабатывается сайтом. Попробуйте позже.")
        duration = info.get("duration")
        if isinstance(duration, int | float) and duration > self.max_duration:
            raise DownloadFailed(f"Видео длиннее допустимого ({format_hours(self.max_duration)}).")
        logger.info("Import source recognised by extractor %s", info.get("extractor_key"))
        return info

    async def _run(self, arguments: list[str], *, timeout: float | None) -> bytes:
        try:
            process = await asyncio.create_subprocess_exec(
                *self.command,
                *arguments,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except OSError:
            raise DownloadFailed("Сервис скачивания временно недоступен.") from None
        try:
            stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=timeout)
        except TimeoutError:
            raise DownloadFailed("Сайт слишком долго не отвечает. Попробуйте позже.") from None
        finally:
            if process.returncode is None:
                with suppress(ProcessLookupError):
                    process.kill()
                await process.wait()
        if process.returncode:
            logger.warning("yt-dlp exited with code %s", process.returncode)
            raise DownloadFailed(explain(stderr[-8192:]))
        return stdout
