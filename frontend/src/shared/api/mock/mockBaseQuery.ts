import type { BaseQueryFn, FetchArgs, FetchBaseQueryError } from '@reduxjs/toolkit/query';

import { MAX_VIDEO_DURATION_SECONDS } from '../../config/env';
import type { ApiErrorBody } from '../contracts';
import { parseRequest, type ParsedRequest } from '../request';

import { mockDb } from './mockDb';

const LATENCY_MS = 280;

const delay = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

type Result = { data: unknown } | { error: FetchBaseQueryError };

function fail(status: number, code: string, message: string): { error: FetchBaseQueryError } {
  const data: ApiErrorBody = { error: { code, message } };
  return { error: { status, data } };
}

const notFound = (what: string) =>
  fail(404, 'not_found', `${what} ${what === 'Видео' ? 'не найдено' : 'не найден'}`);
const conflict = (message: string) => fail(409, 'conflict', message);

/** Длительность видео из метаданных браузера; в окружении без медиа — оценка по размеру. */
function readDuration(file: Blob): Promise<number> {
  const estimate = file.size / 250_000;
  if (typeof document === 'undefined') return Promise.resolve(estimate);
  return new Promise((resolve) => {
    const video = document.createElement('video');
    const url = URL.createObjectURL(file);
    const done = (value: number) => {
      // Сначала отвязываем источник, иначе браузер продолжит читать уже отозванный URL
      video.removeAttribute('src');
      video.load();
      URL.revokeObjectURL(url);
      resolve(Number.isFinite(value) && value > 0 ? value : estimate);
    };
    const timer = setTimeout(() => done(estimate), 4000);
    video.preload = 'metadata';
    video.onloadedmetadata = () => {
      clearTimeout(timer);
      done(video.duration);
    };
    video.onerror = () => {
      clearTimeout(timer);
      done(estimate);
    };
    video.src = url;
  });
}

const invalid = () => fail(422, 'validation_error', 'Некорректные параметры запроса');
const unauthorized = () => fail(401, 'unauthorized', 'Войдите в аккаунт');

const USERNAME_PATTERN = /^[A-Za-z0-9_.-]{3,32}$/;

function readCredentials(body: unknown): { username: string; password: string } | null {
  const { username, password } = (body ?? {}) as { username?: unknown; password?: unknown };
  if (typeof username !== 'string' || typeof password !== 'string') return null;
  if (!USERNAME_PATTERN.test(username) || password.length < 8 || password.length > 128) return null;
  return { username, password };
}

function readTitle(body: unknown, max: number): string | null {
  const title = (body as { title?: unknown } | undefined)?.title;
  if (typeof title !== 'string') return null;
  const trimmed = title.trim();
  return trimmed && trimmed.length <= max ? trimmed : null;
}

function isHttpUrl(value: unknown): value is string {
  if (typeof value !== 'string') return false;
  try {
    const { protocol, hostname } = new URL(value);
    return (
      (protocol === 'http:' || protocol === 'https:') &&
      hostname !== 'localhost' &&
      !/^(127\.|10\.|192\.168\.)/.test(hostname)
    );
  } catch {
    return false;
  }
}

function handleAuth({ verb, parts, body }: ParsedRequest): Result | null {
  const [, action] = parts;
  if (action === 'register' && verb === 'POST') {
    const credentials = readCredentials(body);
    if (!credentials) return invalid();
    const user = mockDb.register(credentials.username, credentials.password);
    return user === 'conflict' ? conflict('Это имя уже занято') : { data: user };
  }
  if (action === 'login' && verb === 'POST') {
    const credentials = readCredentials(body);
    if (!credentials) return fail(401, 'invalid_credentials', 'Неверное имя или пароль');
    return { data: mockDb.login(credentials.username, credentials.password) };
  }
  if (action === 'password' && verb === 'POST') {
    if (!mockDb.me()) return unauthorized();
    const { current_password: current, new_password: next } = (body ?? {}) as {
      current_password?: unknown;
      new_password?: unknown;
    };
    if (typeof current !== 'string' || typeof next !== 'string') return invalid();
    if (next.length < 8 || next.length > 128) return invalid();
    return mockDb.changePassword(current, next)
      ? { data: null }
      : fail(401, 'invalid_credentials', 'Неверный текущий пароль');
  }
  if (action === 'logout' && verb === 'POST') {
    mockDb.logout();
    return { data: null };
  }
  if (action === 'me' && verb === 'GET') {
    const user = mockDb.me();
    return user ? { data: user } : unauthorized();
  }
  return null;
}

async function handleProjects({
  verb,
  parts,
  params,
  body,
}: ParsedRequest): Promise<Result | null> {
  const [, projectId, action, sub] = parts;

  if (!projectId) {
    if (verb === 'GET') {
      const all = mockDb.listProjects().reverse();
      const limit = Number(params.limit ?? 20);
      const offset = Number(params.offset ?? 0);
      return {
        data: { items: all.slice(offset, offset + limit), total: all.length, limit, offset },
      };
    }
    if (verb === 'POST') {
      const title = readTitle(body, 200);
      if (!title) return invalid();
      return { data: mockDb.createProject(title) };
    }
    return null;
  }

  if (!action) {
    if (verb === 'GET') {
      const project = mockDb.getProject(projectId);
      return project ? { data: project } : notFound('Проект');
    }
    if (verb === 'PATCH') {
      const title = readTitle(body, 200);
      if (!title) return invalid();
      const project = mockDb.renameProject(projectId, title);
      return project ? { data: project } : notFound('Проект');
    }
    if (verb === 'DELETE') {
      return mockDb.deleteProject(projectId) ? { data: null } : notFound('Проект');
    }
    return null;
  }

  if (action !== 'videos') return null;

  if (!sub) {
    if (verb === 'GET') {
      const all = mockDb.listVideos(projectId);
      if (!all) return notFound('Проект');
      const sorted = [...all].reverse();
      const limit = Number(params.limit ?? 50);
      const offset = Number(params.offset ?? 0);
      return {
        data: { items: sorted.slice(offset, offset + limit), total: sorted.length, limit, offset },
      };
    }
    if (verb === 'POST') {
      const title = readTitle(body, 200);
      if (!title) return invalid();
      const video = mockDb.createVideo(projectId, title);
      return video ? { data: video } : notFound('Проект');
    }
  }

  if (sub === 'import' && verb === 'POST') {
    const { url, title } = (body ?? {}) as { url?: unknown; title?: unknown };
    if (!isHttpUrl(url)) {
      return fail(422, 'invalid_input', 'Нужна ссылка http или https на публичное видео');
    }
    const video = mockDb.importVideo(
      projectId,
      url,
      typeof title === 'string' ? title.trim() || undefined : undefined,
    );
    return video ? { data: video } : notFound('Проект');
  }

  return null;
}

async function handleVideos({ verb, parts, params, body }: ParsedRequest): Promise<Result | null> {
  const [, videoId, action] = parts;
  if (!videoId) return null;

  if (!action) {
    if (verb === 'GET') {
      const video = mockDb.getVideo(videoId);
      return video ? { data: video } : notFound('Видео');
    }
    if (verb === 'DELETE') {
      return mockDb.deleteVideo(videoId) ? { data: null } : notFound('Видео');
    }
    return null;
  }

  if (action === 'upload' && verb === 'POST') {
    const filename = params.filename;
    if (!(body instanceof Blob) || !filename) return invalid();
    const duration = await readDuration(body);
    if (duration > MAX_VIDEO_DURATION_SECONDS) {
      return fail(422, 'invalid_input', 'Видео длиннее допустимого');
    }
    const video = mockDb.attachVideo(videoId, body, { filename, duration });
    if (video === 'conflict') return conflict('В это видео уже загружен файл');
    return video ? { data: video } : notFound('Видео');
  }

  if (action === 'source' && verb === 'GET') {
    const source = mockDb.getVideoSource(videoId);
    if (source === undefined) return notFound('Видео');
    return source
      ? { data: source }
      : conflict('В демо-режиме превью есть только у файла, загруженного с этого устройства');
  }

  if (action === 'process' && verb === 'POST') {
    const video = mockDb.startProcessing(videoId);
    if (video === 'conflict') {
      return conflict('Обработку можно запустить после загрузки видео или ошибки обработки');
    }
    return video ? { data: video } : notFound('Видео');
  }

  if (action === 'status' && verb === 'GET') {
    const status = mockDb.getStatus(videoId);
    return status ? { data: status } : notFound('Видео');
  }

  if (action === 'highlights' && verb === 'GET') {
    if (!mockDb.getVideo(videoId)) return notFound('Видео');
    const requested = params.min_score;
    const minScore =
      requested === undefined ? mockDb.getSettings()?.min_score : readScore(requested);
    if (minScore === null || minScore === undefined) return invalid();
    return { data: { items: mockDb.listHighlights(videoId, minScore), min_score: minScore } };
  }
  return null;
}

function readScore(value: unknown): number | null {
  const score = typeof value === 'string' ? Number(value) : value;
  return typeof score === 'number' && Number.isInteger(score) && score >= 0 && score <= 100
    ? score
    : null;
}

function handleSettings({ verb, body }: ParsedRequest): Result | null {
  if (verb === 'GET') return { data: mockDb.getSettings() };
  if (verb === 'PATCH') {
    const minScore = readScore((body as { min_score?: unknown } | undefined)?.min_score);
    return minScore === null ? invalid() : { data: mockDb.updateSettings(minScore) };
  }
  return null;
}

function handleHighlightsAndClips({ verb, parts }: ParsedRequest): Result | null {
  if (parts[0] === 'highlights' && parts[1]) {
    if (!parts[2] && verb === 'GET') {
      const highlight = mockDb.getHighlight(parts[1]);
      return highlight ? { data: highlight } : notFound('Хайлайт');
    }
    if (parts[2] === 'generate' && verb === 'POST') {
      const clip = mockDb.generateClip(parts[1]);
      return clip ? { data: clip } : notFound('Хайлайт');
    }
  }

  if (parts[0] === 'clips' && parts[1]) {
    if (!parts[2] && verb === 'GET') {
      const clip = mockDb.getClip(parts[1]);
      return clip ? { data: clip } : notFound('Клип');
    }
    if (parts[2] === 'download' && verb === 'GET') {
      const link = mockDb.getClipDownload(parts[1]);
      if (link === null) {
        return conflict('В демо-режиме скачать можно только клип из загруженного файла');
      }
      return link ? { data: link } : conflict('Клип ещё не готов');
    }
  }
  return null;
}

/** Ответ имитации на разобранный запрос. Маршруты и форматы — как в контракте API. */
export async function handleMockRequest(request: ParsedRequest): Promise<Result> {
  await delay(LATENCY_MS);

  const { path, parts } = request;
  if (path === 'health') return { data: { status: 'ok', mock: true } };

  if (parts[0] === 'auth') return handleAuth(request) ?? fail(404, 'http_error', 'Not Found');

  // Как backend: всё остальное требует сессию
  if (!mockDb.me()) return unauthorized();

  const handled =
    parts[0] === 'projects'
      ? await handleProjects(request)
      : parts[0] === 'videos'
        ? await handleVideos(request)
        : parts[0] === 'settings'
          ? handleSettings(request)
          : handleHighlightsAndClips(request);
  return handled ?? fail(404, 'http_error', 'Not Found');
}

/** Режим mock: весь API /api/v1 имитируется в браузере. */
export const mockBaseQuery: BaseQueryFn<string | FetchArgs, unknown, FetchBaseQueryError> = (
  args,
) => handleMockRequest(parseRequest(args));
