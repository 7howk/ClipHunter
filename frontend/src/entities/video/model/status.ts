import type { VideoStage, VideoStatus } from '@/shared/api';

export interface PipelineStep {
  id: 'upload' | 'audio' | 'speech' | 'analysis' | 'done';
  label: string;
  hint: string;
}

/** Этапы pipeline в том виде, в каком их видит пользователь. */
export const PIPELINE_STEPS: readonly PipelineStep[] = [
  { id: 'upload', label: 'Видео загружено', hint: 'Файл сохранён в хранилище' },
  { id: 'audio', label: 'Достаём звук', hint: 'FFmpeg извлекает аудиодорожку' },
  { id: 'speech', label: 'Расшифровываем речь', hint: 'Whisper размечает текст таймкодами' },
  { id: 'analysis', label: 'Ищем лучшие моменты', hint: 'Модель оценивает каждый фрагмент' },
  { id: 'done', label: 'Готово', hint: 'Список моментов ниже' },
];

/** Первый шаг для видео, которое скачивается по ссылке. */
export const DOWNLOAD_STEP: PipelineStep = {
  id: 'upload',
  label: 'Скачиваем видео',
  hint: 'Сервер забирает запись по ссылке',
};

/** Подпись этапа, на котором сейчас работает сервер. */
export const STAGE_LABELS: Record<VideoStage, string> = {
  downloading: 'Скачиваем видео',
  extracting_audio: 'Достаём звук',
  transcribing: 'Расшифровываем речь',
  analyzing: 'Ищем лучшие моменты',
};

export const STATUS_LABELS: Record<VideoStatus, string> = {
  created: 'Ждёт файл',
  importing: 'Скачивается по ссылке',
  import_failed: 'Не удалось скачать',
  uploaded: 'Видео загружено',
  processing: 'Обрабатывается',
  completed: 'Моменты найдены',
  no_highlights: 'Моментов нет',
  failed: 'Ошибка обработки',
};

const STEP_BY_STAGE: Record<VideoStage, number> = {
  downloading: 0,
  extracting_audio: 1,
  transcribing: 2,
  analyzing: 3,
};

/**
 * Индекс текущего этапа; -1 — обработка упала. Если backend не сообщает
 * подэтап обработки, считаем текущим первый шаг после загрузки.
 */
export function getPipelineStepIndex(status: VideoStatus, stage?: VideoStage): number {
  switch (status) {
    case 'created':
    case 'uploaded':
    case 'importing':
      return 0;
    case 'processing':
      return stage ? STEP_BY_STAGE[stage] : 1;
    case 'completed':
    case 'no_highlights':
      return 4;
    case 'failed':
    case 'import_failed':
      return -1;
  }
}

export function isFinalStatus(status: VideoStatus): boolean {
  return (
    status === 'completed' ||
    status === 'no_highlights' ||
    status === 'failed' ||
    status === 'import_failed'
  );
}

/** Статусы, в которых сервер ещё работает и результат меняется сам. */
export function isActiveStatus(status: VideoStatus): boolean {
  return status === 'importing' || status === 'processing';
}

/** У видео уже есть файл в хранилище, значит, у backend можно запросить ссылку на превью. */
export function hasSourceFile(status: VideoStatus): boolean {
  return (
    status === 'uploaded' ||
    status === 'processing' ||
    status === 'completed' ||
    status === 'no_highlights' ||
    status === 'failed'
  );
}
