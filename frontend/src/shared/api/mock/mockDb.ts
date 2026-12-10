import type {
  ClipDownloadDto,
  GeneratedClipDto,
  HighlightCategory,
  HighlightDto,
  ProjectDto,
  UserDto,
  UserSettingsDto,
  VideoDto,
  VideoSourceDto,
  VideoStage,
  VideoStatusDto,
} from '../contracts';

/**
 * In-memory имитация backend для режима `mock`.
 * Живёт только в текущей вкладке: после перезагрузки данные исчезают.
 */

interface MockProject extends Omit<ProjectDto, 'video_count'> {
  ownerId: string;
}

interface MockVideo extends VideoDto {
  objectUrl: string | null;
  contentType: string;
  importStartedAt: number | null;
  processStartedAt: number | null;
  error: string | null;
}

interface MockUser extends UserDto {
  /** Пароль в имитации не проверяется: любой пароль от 8 символов проходит. */
  password: string;
}

interface MockClip extends GeneratedClipDto {
  requestedAt: number;
}

const DEFAULT_MIN_SCORE = 60;
/** Короче этого видео имитация считает «пустым» — чтобы было видно честное пустое состояние. */
const MIN_DURATION_FOR_HIGHLIGHTS = 30;

/** Сколько «скачивается» видео по ссылке. */
const IMPORT_MS = 3500;

const STAGES: { stage: VideoStage; untilMs: number }[] = [
  { stage: 'extracting_audio', untilMs: 3000 },
  { stage: 'transcribing', untilMs: 6800 },
  { stage: 'analyzing', untilMs: 10_400 },
];

const CLIP_READY_AFTER_MS = 2600;

const SAMPLES: {
  category: HighlightCategory;
  title: string;
  description: string;
  reason: string;
}[] = [
  {
    category: 'surprise',
    title: 'Неожиданный поворот',
    description: 'Игрок выигрывает раунд, когда команда уже сдалась',
    reason: 'Резкая смена тона речи и неожиданный исход',
  },
  {
    category: 'funny',
    title: 'Чат угадал раньше стримера',
    description: 'Стример читает подсказку из чата и хохочет над собой',
    reason: 'Смех, шутка и быстрая реакция в одном фрагменте',
  },
  {
    category: 'climax',
    title: 'Финальный раунд',
    description: 'Последние секунды матча с комментарием на пределе эмоций',
    reason: 'Кульминация сессии, фрагмент понятен без контекста',
  },
  {
    category: 'reaction',
    title: 'Реакция на донат',
    description: 'Стример замолкает, а потом благодарит зрителя',
    reason: 'Яркая эмоциональная реакция участника',
  },
  {
    category: 'tension',
    title: 'Один на один в последней зоне',
    description: 'Долгая пауза, шёпот и решающий выстрел',
    reason: 'Нарастающее напряжение и чёткая развязка',
  },
  {
    category: 'conflict',
    title: 'Спор с тиммейтом',
    description: 'Короткая перепалка о тактике прямо посреди боя',
    reason: 'Конфликт с понятной завязкой и итогом',
  },
  {
    category: 'emotional',
    title: 'Не верит своим глазам',
    description: 'Редкий дроп после трёх часов попыток',
    reason: 'Сильная эмоция, фрагмент самостоятелен',
  },
];

const users = new Map<string, MockUser>();
const projects = new Map<string, MockProject>();
const videos = new Map<string, MockVideo>();
const highlights = new Map<string, HighlightDto>();
const clips = new Map<string, MockClip>();
/** Настройки по id пользователя. */
const settings = new Map<string, UserSettingsDto>();
/** Сессия живёт в памяти вкладки, как cookie, которую в имитации никто не ставит. */
let session: UserDto | null = null;

const now = () => new Date().toISOString();
const id = () => crypto.randomUUID();

/** Детерминированный генератор, чтобы хайлайты одного видео не прыгали между запросами. */
function seeded(seed: number) {
  let state = seed || 1;
  return () => {
    state = (state * 1664525 + 1013904223) % 4294967296;
    return state / 4294967296;
  };
}

function toVideoDto(video: MockVideo): VideoDto {
  const {
    objectUrl: _url,
    contentType: _type,
    importStartedAt: _imp,
    processStartedAt: _started,
    error: _e,
    ...dto
  } = video;
  return dto;
}

function toUserDto({ password: _password, ...dto }: MockUser): UserDto {
  return dto;
}

function toProjectDto(project: MockProject): ProjectDto {
  const { ownerId: _owner, ...dto } = project;
  const video_count = [...videos.values()].filter(
    (video) => video.project_id === project.id,
  ).length;
  return { ...dto, video_count };
}

function currentStage(video: MockVideo): VideoStage | undefined {
  if (video.status === 'importing') return 'downloading';
  if (video.status !== 'processing' || video.processStartedAt === null) return undefined;
  const elapsed = Date.now() - video.processStartedAt;
  return STAGES.find((step) => elapsed < step.untilMs)?.stage;
}

/** Имитация названия ролика по ссылке. */
function titleFromUrl(url: string): string {
  try {
    const { hostname } = new URL(url);
    return `Видео с ${hostname.replace(/^www\./, '')}`;
  } catch {
    return 'Видео по ссылке';
  }
}

function refreshStatus(video: MockVideo) {
  if (video.status === 'importing' && video.importStartedAt !== null) {
    if (Date.now() - video.importStartedAt < IMPORT_MS) return;
    if (video.source_url?.includes('fail')) {
      video.status = 'import_failed';
      video.error = 'Не удалось скачать видео: ролик недоступен или закрыт автором';
    } else {
      // Как backend: скачанное видео сразу уходит в обработку
      const seed = video.source_url?.length ?? 1;
      video.duration = 900 + (seed % 7) * 600;
      video.file_size = Math.round(video.duration * 250_000);
      video.status = 'processing';
      video.processStartedAt = video.importStartedAt + IMPORT_MS;
    }
    video.updated_at = now();
  }
  if (video.status !== 'processing' || currentStage(video)) return;
  generateHighlights(video);
  const found = [...highlights.values()].some((item) => item.video_id === video.id);
  video.status = found ? 'completed' : 'no_highlights';
  video.updated_at = now();
}

function generateHighlights(video: MockVideo) {
  const duration = video.duration ?? 0;
  if (duration < MIN_DURATION_FOR_HIGHLIGHTS) return;

  const random = seeded(Math.round(duration * 1000) + (video.file_size ?? 0));
  const count = Math.min(7, Math.max(2, Math.floor(duration / 240) + 2));
  const slot = duration / count;

  for (let index = 0; index < count; index++) {
    const sample = SAMPLES[
      Math.floor(random() * SAMPLES.length) % SAMPLES.length
    ] as (typeof SAMPLES)[number];
    const length = Math.min(slot * 0.8, 14 + random() * 32);
    const start = index * slot + random() * Math.max(0, slot - length);
    const item: HighlightDto = {
      id: id(),
      video_id: video.id,
      start_time: Math.round(start * 10) / 10,
      end_time: Math.round((start + length) * 10) / 10,
      // Оценки от 30 до 96: часть моментов ниже порога по умолчанию, чтобы порог было видно
      score: Math.round(30 + random() * 66),
      ...sample,
    };
    // Как в backend: хранятся все моменты, порог применяется при выдаче
    highlights.set(item.id, item);
  }
}

/** Проект текущего пользователя. Чужой выглядит как несуществующий, как в backend. */
function ownProject(projectId: string): MockProject | undefined {
  const project = projects.get(projectId);
  return project && session && project.ownerId === session.id ? project : undefined;
}

function ownVideo(videoId: string): MockVideo | undefined {
  const video = videos.get(videoId);
  if (!video || !ownProject(video.project_id)) return undefined;
  refreshStatus(video);
  return video;
}

function removeVideo(video: MockVideo) {
  if (video.objectUrl) URL.revokeObjectURL(video.objectUrl);
  videos.delete(video.id);
  for (const [key, item] of highlights) if (item.video_id === video.id) highlights.delete(key);
  for (const [key, clip] of clips) if (clip.video_id === video.id) clips.delete(key);
}

function createVideoRecord(
  projectId: string,
  title: string,
  patch: Partial<MockVideo> = {},
): MockVideo {
  const video: MockVideo = {
    id: id(),
    project_id: projectId,
    title,
    source_url: null,
    original_filename: null,
    file_size: null,
    duration: null,
    status: 'created',
    created_at: now(),
    updated_at: now(),
    objectUrl: null,
    contentType: 'video/mp4',
    importStartedAt: null,
    processStartedAt: null,
    error: null,
    ...patch,
  };
  videos.set(video.id, video);
  return video;
}

const touch = (projectId: string) => {
  const project = projects.get(projectId);
  if (project) project.updated_at = now();
};

export const mockDb = {
  // Аккаунты
  register(username: string, password: string): UserDto | 'conflict' {
    const key = username.toLowerCase();
    if (users.has(key)) return 'conflict';
    const user: MockUser = { id: id(), username, created_at: now(), password };
    users.set(key, user);
    session = toUserDto(user);
    return session;
  },

  /** Имитация без базы пользователей: незнакомое имя заводится при первом входе. */
  login(username: string, password: string): UserDto {
    const key = username.toLowerCase();
    const user = users.get(key) ?? { id: id(), username, created_at: now(), password };
    users.set(key, user);
    session = toUserDto(user);
    return session;
  },

  /** Смена пароля: неверный текущий пароль — false. Сессия остаётся. */
  changePassword(current: string, next: string): boolean {
    const user = session
      ? [...users.values()].find((candidate) => candidate.id === session?.id)
      : undefined;
    if (!user || user.password !== current) return false;
    user.password = next;
    return true;
  },

  // Настройки
  getSettings(): UserSettingsDto | undefined {
    if (!session) return undefined;
    return { ...(settings.get(session.id) ?? { min_score: DEFAULT_MIN_SCORE }) };
  },

  updateSettings(minScore: number): UserSettingsDto | undefined {
    if (!session) return undefined;
    const next = { min_score: minScore };
    settings.set(session.id, next);
    return { ...next };
  },

  logout() {
    session = null;
  },

  me(): UserDto | null {
    return session;
  },

  // Проекты
  createProject(title: string): ProjectDto | undefined {
    if (!session) return undefined;
    const project: MockProject = {
      id: id(),
      title,
      created_at: now(),
      updated_at: now(),
      ownerId: session.id,
    };
    projects.set(project.id, project);
    return toProjectDto(project);
  },

  listProjects(): ProjectDto[] {
    return [...projects.values()]
      .filter((project) => project.ownerId === session?.id)
      .map(toProjectDto);
  },

  getProject(projectId: string): ProjectDto | undefined {
    const project = ownProject(projectId);
    return project && toProjectDto(project);
  },

  renameProject(projectId: string, title: string): ProjectDto | undefined {
    const project = ownProject(projectId);
    if (!project) return undefined;
    project.title = title;
    project.updated_at = now();
    return toProjectDto(project);
  },

  deleteProject(projectId: string): boolean {
    const project = ownProject(projectId);
    if (!project) return false;
    for (const video of [...videos.values()]) {
      if (video.project_id === projectId) removeVideo(video);
    }
    projects.delete(projectId);
    return true;
  },

  // Видео
  listVideos(projectId: string): VideoDto[] | undefined {
    if (!ownProject(projectId)) return undefined;
    return [...videos.values()]
      .filter((video) => video.project_id === projectId)
      .map((video) => {
        refreshStatus(video);
        return toVideoDto(video);
      });
  },

  createVideo(projectId: string, title: string): VideoDto | undefined {
    if (!ownProject(projectId)) return undefined;
    touch(projectId);
    return toVideoDto(createVideoRecord(projectId, title));
  },

  importVideo(projectId: string, url: string, title: string | undefined): VideoDto | undefined {
    if (!ownProject(projectId)) return undefined;
    touch(projectId);
    return toVideoDto(
      createVideoRecord(projectId, title || titleFromUrl(url), {
        source_url: url,
        status: 'importing',
        importStartedAt: Date.now(),
      }),
    );
  },

  getVideo(videoId: string): VideoDto | undefined {
    const video = ownVideo(videoId);
    return video && toVideoDto(video);
  },

  getStatus(videoId: string): VideoStatusDto | undefined {
    const video = ownVideo(videoId);
    if (!video) return undefined;
    return {
      id: video.id,
      status: video.status,
      updated_at: video.updated_at,
      stage: currentStage(video),
      error:
        video.status === 'import_failed' || video.status === 'failed'
          ? (video.error ?? undefined)
          : undefined,
    };
  },

  attachVideo(
    videoId: string,
    file: Blob,
    meta: { filename: string; duration: number },
  ): VideoDto | 'conflict' | undefined {
    const video = ownVideo(videoId);
    if (!video) return undefined;
    if (video.status !== 'created') return 'conflict';
    video.original_filename = meta.filename;
    video.file_size = file.size;
    video.duration = meta.duration;
    video.objectUrl = URL.createObjectURL(file);
    video.contentType = file.type || 'video/mp4';
    video.status = 'uploaded';
    video.updated_at = now();
    return toVideoDto(video);
  },

  /** Исходник для превью: в демо есть только локально загруженный файл. */
  getVideoSource(videoId: string): VideoSourceDto | null | undefined {
    const video = ownVideo(videoId);
    if (!video) return undefined;
    if (!video.objectUrl) return null;
    return {
      url: video.objectUrl,
      expires_at: new Date(Date.now() + 6 * 60 * 60 * 1000).toISOString(),
      content_type: video.contentType,
    };
  },

  startProcessing(videoId: string): VideoDto | 'conflict' | undefined {
    const video = ownVideo(videoId);
    if (!video) return undefined;
    if (video.status !== 'uploaded' && video.status !== 'failed') return 'conflict';
    for (const [key, item] of highlights) if (item.video_id === videoId) highlights.delete(key);
    video.processStartedAt = Date.now();
    video.status = 'processing';
    video.updated_at = now();
    return toVideoDto(video);
  },

  deleteVideo(videoId: string): boolean {
    const video = ownVideo(videoId);
    if (!video) return false;
    removeVideo(video);
    return true;
  },

  // Хайлайты и клипы
  listHighlights(videoId: string, minScore: number): HighlightDto[] {
    return [...highlights.values()]
      .filter((item) => item.video_id === videoId && item.score >= minScore)
      .sort((a, b) => b.score - a.score);
  },

  getHighlight(highlightId: string): HighlightDto | undefined {
    const highlight = highlights.get(highlightId);
    return highlight && ownVideo(highlight.video_id) ? highlight : undefined;
  },

  generateClip(highlightId: string): GeneratedClipDto | undefined {
    const highlight = this.getHighlight(highlightId);
    if (!highlight) return undefined;
    // Как backend: повторный запрос возвращает уже созданный клип
    const existing = [...clips.values()].find(
      (item) => item.highlight_id === highlightId && item.status !== 'failed',
    );
    if (existing) return this.getClip(existing.id);
    const clip: MockClip = {
      id: id(),
      video_id: highlight.video_id,
      highlight_id: highlight.id,
      status: 'pending',
      created_at: now(),
      requestedAt: Date.now(),
    };
    clips.set(clip.id, clip);
    const { requestedAt: _requested, ...dto } = clip;
    return dto;
  },

  getClip(clipId: string): GeneratedClipDto | undefined {
    const clip = clips.get(clipId);
    if (!clip || !ownVideo(clip.video_id)) return undefined;
    const elapsed = Date.now() - clip.requestedAt;
    clip.status =
      elapsed < 600 ? 'pending' : elapsed < CLIP_READY_AFTER_MS ? 'processing' : 'completed';
    const { requestedAt: _requested, ...dto } = clip;
    return dto;
  },

  /** undefined — клип не найден; null — файл недоступен (видео импортировано, исходника нет). */
  getClipDownload(clipId: string): ClipDownloadDto | null | undefined {
    const clip = this.getClip(clipId);
    if (!clip) return undefined;
    if (clip.status !== 'completed') return undefined;
    const highlight = highlights.get(clip.highlight_id);
    const video = videos.get(clip.video_id);
    if (!highlight || !video?.objectUrl) return null;
    // Имитация не режет файл: отдаёт исходное видео с media fragment на нужный интервал
    return {
      url: `${video.objectUrl}#t=${highlight.start_time},${highlight.end_time}`,
      expires_at: new Date(Date.now() + 15 * 60 * 1000).toISOString(),
    };
  },
};
