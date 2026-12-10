/**
 * DTO REST API /api/v1. Повторяют схемы backend
 * (backend/src/cliphunter/application/dto.py, domain/entities.py).
 * Поля в snake_case — так их отдаёт FastAPI/Pydantic.
 */

export interface UserDto {
  id: string;
  username: string;
  created_at: string;
}

/** Тело register и login. */
export interface CredentialsDto {
  username: string;
  password: string;
}

/** Тело POST /auth/password: новый пароль 8..128 символов. */
export interface ChangePasswordDto {
  current_password: string;
  new_password: string;
}

/** Настройки пользователя: порог интересности — целое 0..100, по умолчанию 60. */
export interface UserSettingsDto {
  min_score: number;
}

/** Проект — папка пользователя, в которой лежит много видео. */
export interface ProjectDto {
  id: string;
  title: string;
  video_count: number;
  created_at: string;
  updated_at: string;
}

export interface ProjectPageDto {
  items: ProjectDto[];
  total: number;
  limit: number;
  offset: number;
}

/** VideoStatus: importing и import_failed относятся к импорту по ссылке. */
export type VideoStatus =
  | 'created'
  | 'importing'
  | 'import_failed'
  | 'uploaded'
  | 'processing'
  | 'completed'
  | 'no_highlights'
  | 'failed';

/** Этап внутри importing (downloading) и processing. Пока задача в очереди, его нет. */
export type VideoStage = 'downloading' | 'extracting_audio' | 'transcribing' | 'analyzing';

export interface VideoDto {
  id: string;
  project_id: string;
  title: string;
  /** Ссылка, если видео импортировано, иначе null. */
  source_url: string | null;
  original_filename: string | null;
  file_size: number | null;
  duration: number | null;
  status: VideoStatus;
  created_at: string;
  updated_at: string;
}

export interface VideoPageDto {
  items: VideoDto[];
  total: number;
  limit: number;
  offset: number;
}

/** Временная подписанная ссылка на исходник: действует 6 часов, поддерживает HTTP Range. */
export interface VideoSourceDto {
  url: string;
  expires_at: string;
  content_type: string;
}

/** VideoStatusDto: пустые stage и error backend не присылает. */
export interface VideoStatusDto {
  id: string;
  status: VideoStatus;
  updated_at: string;
  stage?: VideoStage;
  error?: string;
}

/** Категории из критериев оценки LLM. Backend хранит категорию строкой. */
export type HighlightCategory =
  'funny' | 'emotional' | 'surprise' | 'conflict' | 'tension' | 'climax' | 'reaction';

export interface HighlightDto {
  id: string;
  video_id: string;
  start_time: number;
  end_time: number;
  score: number;
  category: HighlightCategory | (string & {});
  title: string;
  description: string;
  reason: string;
}

export interface HighlightListDto {
  items: HighlightDto[];
  min_score: number;
}

/** ClipStatus из domain/entities.py. */
export type ClipStatus = 'pending' | 'processing' | 'completed' | 'failed';

export interface GeneratedClipDto {
  id: string;
  video_id: string;
  highlight_id: string;
  status: ClipStatus;
  created_at: string;
}

export interface ClipDownloadDto {
  url: string;
  expires_at: string;
}

/** Единый формат ошибок backend (presentation/http/errors.py). */
export interface ApiErrorBody {
  error: { code: string; message: string };
}
