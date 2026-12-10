"""Framework-independent video, transcript, highlight and clip entities."""

import math
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID, uuid4

from cliphunter.domain.errors import Conflict, InvalidInput

USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")
DEFAULT_MIN_SCORE = 60


def validate_min_score(value: int) -> int:
    if not 0 <= value <= 100:
        raise InvalidInput("Порог интересности должен быть от 0 до 100")
    return value


def validate_title(title: str) -> str:
    title = title.strip()
    if not 1 <= len(title) <= 200:
        raise InvalidInput("Название должно содержать от 1 до 200 символов")
    return title


@dataclass(kw_only=True)
class User:
    username: str
    password_hash: str
    id: UUID = field(default_factory=uuid4)
    min_score: int = DEFAULT_MIN_SCORE
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def __post_init__(self) -> None:
        if not USERNAME_PATTERN.fullmatch(self.username):
            raise InvalidInput("Имя пользователя: от 3 до 32 латинских букв, цифр и символов _ . -")
        if not self.password_hash:
            raise InvalidInput("Не задан пароль")
        validate_min_score(self.min_score)

    def update_settings(self, *, min_score: int) -> None:
        self.min_score = validate_min_score(min_score)

    def change_password(self, password_hash: str) -> None:
        if not password_hash:
            raise InvalidInput("Не задан пароль")
        self.password_hash = password_hash


@dataclass(kw_only=True)
class Project:
    """A user's folder that groups any number of videos."""

    owner_id: UUID
    title: str
    id: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def __post_init__(self) -> None:
        self.title = validate_title(self.title)

    def rename(self, title: str) -> None:
        self.title = validate_title(title)
        self.updated_at = datetime.now(UTC)


class VideoStatus(StrEnum):
    CREATED = "created"
    IMPORTING = "importing"
    IMPORT_FAILED = "import_failed"
    UPLOADED = "uploaded"
    PROCESSING = "processing"
    COMPLETED = "completed"
    NO_HIGHLIGHTS = "no_highlights"
    FAILED = "failed"


class ClipStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class ProcessingStage(StrEnum):
    DOWNLOADING = "downloading"
    EXTRACTING_AUDIO = "extracting_audio"
    TRANSCRIBING = "transcribing"
    ANALYZING = "analyzing"


def validate_interval(start: float, end: float) -> None:
    if not (math.isfinite(start) and math.isfinite(end) and 0 <= start < end):
        raise InvalidInput("Таймкоды должны быть конечными числами: 0 <= start < end")


WITHOUT_MEDIA = frozenset({VideoStatus.CREATED, VideoStatus.IMPORTING, VideoStatus.IMPORT_FAILED})


@dataclass(kw_only=True)
class Video:
    project_id: UUID
    title: str
    id: UUID = field(default_factory=uuid4)
    source_url: str | None = None
    original_filename: str | None = None
    storage_key: str | None = None
    file_size: int | None = None
    duration: float | None = None
    status: VideoStatus = VideoStatus.CREATED
    stage: ProcessingStage | None = None
    error: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def __post_init__(self) -> None:
        self.title = validate_title(self.title)
        values = (self.original_filename, self.storage_key, self.file_size, self.duration)
        if any(v is not None for v in values) and any(v is None for v in values):
            raise InvalidInput("Метаданные видео должны быть заполнены вместе")
        if self.file_size is not None and self.file_size <= 0:
            raise InvalidInput("Размер видео должен быть положительным")
        if self.duration is not None and (not math.isfinite(self.duration) or self.duration <= 0):
            raise InvalidInput("Длительность видео должна быть положительным конечным числом")
        if self.status not in WITHOUT_MEDIA and self.storage_key is None:
            raise InvalidInput("Видео в этом статусе должно содержать файл")
        if (
            self.status in (VideoStatus.IMPORTING, VideoStatus.IMPORT_FAILED)
            and not self.source_url
        ):
            raise InvalidInput("Для импорта нужна ссылка на видео")

    @classmethod
    def import_from(cls, *, project_id: UUID, url: str, title: str | None) -> "Video":
        """Queue a download; the URL stands in for the title until the source names it."""
        return cls(
            project_id=project_id,
            title=title or url[:200],
            source_url=url,
            status=VideoStatus.IMPORTING,
            stage=ProcessingStage.DOWNLOADING,
        )

    @property
    def has_placeholder_title(self) -> bool:
        return self.source_url is not None and self.title == self.source_url[:200].strip()

    def complete_import(
        self, *, filename: str, storage_key: str, size: int, duration: float, title: str | None
    ) -> None:
        """Attach the downloaded file and hand the video straight to analysis."""
        if self.status != VideoStatus.IMPORTING:
            raise Conflict("Видео сейчас не импортируется")
        if title and title.strip() and self.has_placeholder_title:
            self.title = validate_title(title.strip()[:200])
        self.status = VideoStatus.CREATED
        self.attach_video(filename=filename, storage_key=storage_key, size=size, duration=duration)
        self.start_processing()

    def fail_import(self, message: str) -> None:
        if self.status != VideoStatus.IMPORTING:
            raise Conflict("Видео сейчас не импортируется")
        self.status = VideoStatus.IMPORT_FAILED
        self.stage = None
        self.error = message
        self.updated_at = datetime.now(UTC)

    def retry_import(self) -> None:
        if self.status != VideoStatus.IMPORT_FAILED:
            raise Conflict("Повторить можно только неудачный импорт")
        self.status = VideoStatus.IMPORTING
        self.stage = ProcessingStage.DOWNLOADING
        self.error = None
        self.updated_at = datetime.now(UTC)

    def attach_video(self, *, filename: str, storage_key: str, size: int, duration: float) -> None:
        if self.status != VideoStatus.CREATED:
            raise Conflict("Видео уже загружено")
        if size <= 0 or not math.isfinite(duration) or duration <= 0:
            raise InvalidInput("Некорректные метаданные видео")
        self.original_filename = filename
        self.storage_key = storage_key
        self.file_size = size
        self.duration = duration
        self.status = VideoStatus.UPLOADED
        self.updated_at = datetime.now(UTC)

    def start_processing(self) -> None:
        if self.status not in (VideoStatus.UPLOADED, VideoStatus.FAILED):
            raise Conflict("Обработку можно запустить после загрузки видео или ошибки обработки")
        self.status = VideoStatus.PROCESSING
        self.stage = None
        self.error = None
        self.updated_at = datetime.now(UTC)

    def set_processing_stage(self, stage: ProcessingStage) -> None:
        self._require_processing()
        self.stage = stage
        self.updated_at = datetime.now(UTC)

    def complete_processing(self, *, has_highlights: bool) -> None:
        self._require_processing()
        self.status = VideoStatus.COMPLETED if has_highlights else VideoStatus.NO_HIGHLIGHTS
        self.stage = None
        self.updated_at = datetime.now(UTC)

    def fail_processing(self, message: str) -> None:
        self._require_processing()
        self.status = VideoStatus.FAILED
        self.stage = None
        self.error = message
        self.updated_at = datetime.now(UTC)

    def _require_processing(self) -> None:
        if self.status != VideoStatus.PROCESSING:
            raise Conflict("Видео сейчас не обрабатывается")


@dataclass(kw_only=True)
class TranscriptSegment:
    video_id: UUID
    start_time: float
    end_time: float
    text: str
    id: UUID = field(default_factory=uuid4)

    def __post_init__(self) -> None:
        validate_interval(self.start_time, self.end_time)
        if not self.text.strip():
            raise InvalidInput("Текст сегмента не должен быть пустым")


@dataclass(kw_only=True)
class Highlight:
    video_id: UUID
    start_time: float
    end_time: float
    score: int
    category: str
    title: str
    description: str
    reason: str
    id: UUID = field(default_factory=uuid4)

    def __post_init__(self) -> None:
        validate_interval(self.start_time, self.end_time)
        if not 0 <= self.score <= 100:
            raise InvalidInput("Оценка хайлайта должна быть от 0 до 100")
        if not self.category.strip() or not self.title.strip():
            raise InvalidInput("Категория и название хайлайта обязательны")


@dataclass(kw_only=True)
class GeneratedClip:
    video_id: UUID
    highlight_id: UUID
    id: UUID = field(default_factory=uuid4)
    storage_key: str | None = None
    status: ClipStatus = ClipStatus.PENDING
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def __post_init__(self) -> None:
        if self.status == ClipStatus.COMPLETED and not self.storage_key:
            raise InvalidInput("Готовый клип должен содержать ключ хранилища")

    @property
    def filename(self) -> str:
        return f"clip-{self.id}.mp4"

    @property
    def output_key(self) -> str:
        return f"videos/{self.video_id}/clips/{self.filename}"

    def complete(self) -> None:
        self.status = ClipStatus.COMPLETED
        self.storage_key = self.output_key

    def fail(self) -> None:
        self.status = ClipStatus.FAILED
