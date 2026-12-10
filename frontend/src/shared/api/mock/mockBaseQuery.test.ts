import type { BaseQueryApi } from '@reduxjs/toolkit/query';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type {
  HighlightListDto,
  ProjectDto,
  UserDto,
  UserSettingsDto,
  VideoDto,
  VideoSourceDto,
  VideoStatusDto,
} from '../contracts';

import { mockBaseQuery } from './mockBaseQuery';

const api = {} as BaseQueryApi;

async function raw(args: Parameters<typeof mockBaseQuery>[0]) {
  const promise = mockBaseQuery(args, api, {});
  await vi.runAllTimersAsync();
  return promise;
}

async function call<T>(args: Parameters<typeof mockBaseQuery>[0]) {
  const result = await raw(args);
  if ('error' in result && result.error) throw new Error(JSON.stringify(result.error));
  return result.data as T;
}

const post = <T>(url: string, body?: unknown) => call<T>({ url, method: 'POST', body });

const credentials = { username: 'streamer', password: 'correct horse' };
const login = () => post<UserDto>('/auth/login', credentials);

const createProject = (title: string) => post<ProjectDto>('/projects', { title });

/** Загрузка как в backend: тело — сам файл, имя — в query `filename`. */
const upload = (videoId: string, file: File) =>
  call<VideoDto>({
    url: `/videos/${videoId}/upload`,
    method: 'POST',
    params: { filename: file.name },
    body: file,
  });

/** Видео из файла: создать запись, загрузить файл. */
async function addFile(projectId: string, file: File) {
  const video = await post<VideoDto>(`/projects/${projectId}/videos`, { title: 'Стрим' });
  return upload(video.id, file);
}

describe('mockBaseQuery', () => {
  beforeEach(async () => {
    vi.useFakeTimers();
    URL.createObjectURL = vi.fn(() => 'blob:mock');
    URL.revokeObjectURL = vi.fn();
    await post('/auth/logout');
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  describe('аккаунты', () => {
    it('не пускает без сессии и пускает после входа', async () => {
      const guest = await raw('/projects');
      expect(guest.error).toEqual({
        status: 401,
        data: { error: { code: 'unauthorized', message: 'Войдите в аккаунт' } },
      });
      expect((await raw('/auth/me')).error).toMatchObject({ status: 401 });

      const user = await login();
      expect(user.username).toBe('streamer');
      expect((await call<UserDto>('/auth/me')).id).toBe(user.id);
      expect((await call<{ items: unknown[] }>('/projects')).items).toEqual([]);
    });

    it('регистрирует, не даёт занять имя дважды и проверяет поля', async () => {
      const fresh = { username: 'new.user', password: 'correct horse' };
      const user = await post<UserDto>('/auth/register', fresh);
      expect(user.username).toBe('new.user');

      const taken = await raw({
        url: '/auth/register',
        method: 'POST',
        body: { username: 'NEW.USER', password: 'another pass' },
      });
      expect(taken.error).toMatchObject({ status: 409 });

      const weak = await raw({
        url: '/auth/register',
        method: 'POST',
        body: { username: 'newbie', password: 'short' },
      });
      expect(weak.error).toMatchObject({ status: 422 });
    });

    it('выход гасит сессию', async () => {
      await login();
      await post('/auth/logout');
      expect((await raw('/auth/me')).error).toMatchObject({ status: 401 });
    });

    it('прячет чужие проекты и видео как несуществующие', async () => {
      await post('/auth/register', { username: 'owner', password: 'owner-pass' });
      const project = await createProject('Секретный');
      const video = await post<VideoDto>(`/projects/${project.id}/videos`, { title: 'Видео' });
      await post('/auth/logout');

      await post('/auth/register', { username: 'intruder', password: 'intruder-pass' });
      expect((await raw(`/projects/${project.id}`)).error).toMatchObject({ status: 404 });
      expect((await raw(`/videos/${video.id}`)).error).toMatchObject({ status: 404 });
      expect((await call<{ total: number }>('/projects')).total).toBe(0);
    });
  });

  describe('проекты', () => {
    it('создаёт, переименовывает, считает видео и удаляет вместе с ними', async () => {
      await login();
      const project = await createProject('Папка');
      expect(project.video_count).toBe(0);

      const renamed = await call<ProjectDto>({
        url: `/projects/${project.id}`,
        method: 'PATCH',
        body: { title: 'Новое имя' },
      });
      expect(renamed.title).toBe('Новое имя');

      const video = await post<VideoDto>(`/projects/${project.id}/videos`, { title: 'Видео' });
      expect(video.status).toBe('created');
      expect((await call<ProjectDto>(`/projects/${project.id}`)).video_count).toBe(1);

      await call({ url: `/projects/${project.id}`, method: 'DELETE' });
      expect((await raw(`/projects/${project.id}`)).error).toMatchObject({ status: 404 });
      expect((await raw(`/videos/${video.id}`)).error).toMatchObject({ status: 404 });
    });

    it('отвечает ошибкой в едином формате', async () => {
      await login();
      expect((await raw('/projects/unknown')).error).toEqual({
        status: 404,
        data: { error: { code: 'not_found', message: 'Проект не найден' } },
      });
    });
  });

  describe('видео из файла', () => {
    it('проводит видео через весь pipeline по контракту', async () => {
      await login();
      const project = await createProject('Стримы');

      // ~10 минут по оценке размера: в jsdom метаданные видео недоступны
      const file = new File([new Uint8Array(150_000_000)], 'stream.mp4', { type: 'video/mp4' });
      const uploaded = await addFile(project.id, file);
      expect(uploaded.status).toBe('uploaded');
      expect(uploaded.project_id).toBe(project.id);
      expect(uploaded.original_filename).toBe('stream.mp4');
      expect(uploaded.duration).toBeGreaterThan(30);

      await post(`/videos/${uploaded.id}/process`);
      const processing = await call<VideoStatusDto>(`/videos/${uploaded.id}/status`);
      expect(processing.status).toBe('processing');
      expect(processing.stage).toBe('extracting_audio');

      vi.advanceTimersByTime(15_000);
      const done = await call<VideoStatusDto>(`/videos/${uploaded.id}/status`);
      expect(['completed', 'no_highlights']).toContain(done.status);
      expect(done.stage).toBeUndefined();

      const { items, min_score } = await call<HighlightListDto>(
        `/videos/${uploaded.id}/highlights`,
      );
      for (const item of items) {
        expect(item.video_id).toBe(uploaded.id);
        expect(item.score).toBeGreaterThanOrEqual(min_score);
        expect(item.end_time).toBeGreaterThan(item.start_time);
        expect(item.end_time).toBeLessThanOrEqual(uploaded.duration ?? Infinity);
      }
      // Лучшие моменты идут первыми
      const scores = items.map((item) => item.score);
      expect(scores).toEqual([...scores].sort((a, b) => b - a));
    });

    it('честно возвращает пустой список для короткой записи', async () => {
      await login();
      const project = await createProject('Коротко');
      const video = await addFile(
        project.id,
        new File([new Uint8Array(1000)], 'clip.mp4', { type: 'video/mp4' }),
      );
      await post(`/videos/${video.id}/process`);

      vi.advanceTimersByTime(15_000);
      const done = await call<VideoStatusDto>(`/videos/${video.id}/status`);
      expect(done.status).toBe('no_highlights');
      const list = await call<HighlightListDto>(`/videos/${video.id}/highlights`);
      expect(list.items).toEqual([]);
    });

    it('не даёт загрузить файл в видео дважды, как backend', async () => {
      await login();
      const project = await createProject('Дубль');
      const file = new File([new Uint8Array(1000)], 'a.mp4', { type: 'video/mp4' });
      const video = await addFile(project.id, file);

      await expect(upload(video.id, file)).rejects.toThrow(/"status":409/);
    });
  });

  describe('превью исходника', () => {
    it('отдаёт локальный blob загруженного файла по контракту /source', async () => {
      await login();
      const project = await createProject('Превью');
      const file = new File([new Uint8Array(1000)], 'a.mp4', { type: 'video/mp4' });
      const video = await addFile(project.id, file);

      const source = await call<VideoSourceDto>(`/videos/${video.id}/source`);
      expect(source.url).toBe('blob:mock');
      expect(source.content_type).toBe('video/mp4');
      expect(new Date(source.expires_at).getTime()).toBeGreaterThan(Date.now());
    });

    it('отвечает 409, если файла нет в демо, и 404 для чужого видео', async () => {
      await login();
      const project = await createProject('Без файла');
      const imported = await post<VideoDto>(`/projects/${project.id}/videos/import`, {
        url: 'https://example.com/watch?v=1',
      });
      const created = await post<VideoDto>(`/projects/${project.id}/videos`, { title: 'Пусто' });

      expect((await raw(`/videos/${imported.id}/source`)).error).toMatchObject({ status: 409 });
      expect((await raw(`/videos/${created.id}/source`)).error).toMatchObject({ status: 409 });
      expect((await raw('/videos/nope/source')).error).toMatchObject({ status: 404 });
    });
  });

  describe('настройки и порог', () => {
    /** Обработанное видео на ~10 минут: моменты с разными оценками. */
    async function processedVideo() {
      const project = await createProject('Пороги');
      const file = new File([new Uint8Array(150_000_000)], 'stream.mp4', { type: 'video/mp4' });
      const video = await addFile(project.id, file);
      await post(`/videos/${video.id}/process`);
      vi.advanceTimersByTime(15_000);
      return video;
    }

    it('отдаёт порог по умолчанию 60 и сохраняет новый для пользователя', async () => {
      await login();
      expect(await call<UserSettingsDto>('/settings')).toEqual({ min_score: 60 });

      const saved = await call<UserSettingsDto>({
        url: '/settings',
        method: 'PATCH',
        body: { min_score: 35 },
      });
      expect(saved).toEqual({ min_score: 35 });
      expect(await call<UserSettingsDto>('/settings')).toEqual({ min_score: 35 });

      // Имитация общая для всех тестов файла: возвращаем значение по умолчанию
      await call({ url: '/settings', method: 'PATCH', body: { min_score: 60 } });
    });

    it('отклоняет порог вне 0..100 и не целое число', async () => {
      await login();
      for (const min_score of [-1, 101, 40.5, 'high']) {
        const result = await raw({ url: '/settings', method: 'PATCH', body: { min_score } });
        expect(result.error).toMatchObject({ status: 422 });
      }
    });

    it('требует сессию', async () => {
      expect((await raw('/settings')).error).toMatchObject({ status: 401 });
    });

    it('фильтрует моменты по min_score и порогу из настроек', async () => {
      await login();
      const video = await processedVideo();

      const all = await call<HighlightListDto>(`/videos/${video.id}/highlights?min_score=0`);
      expect(all.min_score).toBe(0);
      expect(all.items.some((item) => item.score < 60)).toBe(true);

      const byDefault = await call<HighlightListDto>(`/videos/${video.id}/highlights`);
      expect(byDefault.min_score).toBe(60);
      expect(byDefault.items.every((item) => item.score >= 60)).toBe(true);
      expect(byDefault.items.length).toBeLessThan(all.items.length);

      const strict = await call<HighlightListDto>({
        url: `/videos/${video.id}/highlights`,
        params: { min_score: 100 },
      });
      expect(strict.items).toEqual([]);

      await call({ url: '/settings', method: 'PATCH', body: { min_score: 0 } });
      const lowered = await call<HighlightListDto>(`/videos/${video.id}/highlights`);
      expect(lowered.items).toHaveLength(all.items.length);
      expect((await call<VideoStatusDto>(`/videos/${video.id}/status`)).status).toBe('completed');
    });

    it('отклоняет некорректный min_score', async () => {
      await login();
      const video = await processedVideo();
      const result = await raw(`/videos/${video.id}/highlights?min_score=abc`);
      expect(result.error).toMatchObject({ status: 422 });
    });
  });

  describe('смена пароля', () => {
    it('меняет пароль, оставляя сессию', async () => {
      await login();
      const result = await post('/auth/password', {
        current_password: credentials.password,
        new_password: 'brand new pass',
      });
      expect(result).toBeNull();
      expect((await call<UserDto>('/auth/me')).username).toBe('streamer');

      // Чтобы не влиять на остальные тесты
      await post('/auth/password', {
        current_password: 'brand new pass',
        new_password: credentials.password,
      });
    });

    it('отвечает 401 invalid_credentials при неверном текущем пароле', async () => {
      await login();
      const result = await raw({
        url: '/auth/password',
        method: 'POST',
        body: { current_password: 'wrong password', new_password: 'brand new pass' },
      });
      expect(result.error).toEqual({
        status: 401,
        data: { error: { code: 'invalid_credentials', message: 'Неверный текущий пароль' } },
      });
    });

    it('отклоняет слишком короткий новый пароль', async () => {
      await login();
      const result = await raw({
        url: '/auth/password',
        method: 'POST',
        body: { current_password: credentials.password, new_password: 'short' },
      });
      expect(result.error).toMatchObject({ status: 422 });
    });
  });

  describe('импорт по ссылке', () => {
    it('скачивает, сам запускает анализ и доводит до результата', async () => {
      await login();
      const project = await createProject('Twitch');
      const video = await post<VideoDto>(`/projects/${project.id}/videos/import`, {
        url: 'https://www.twitch.tv/videos/123456',
      });
      expect(video.status).toBe('importing');
      expect(video.source_url).toBe('https://www.twitch.tv/videos/123456');
      expect(video.title).toBe('Видео с twitch.tv');

      const importing = await call<VideoStatusDto>(`/videos/${video.id}/status`);
      expect(importing).toMatchObject({ status: 'importing', stage: 'downloading' });

      vi.advanceTimersByTime(5000);
      const processing = await call<VideoStatusDto>(`/videos/${video.id}/status`);
      expect(processing.status).toBe('processing');

      vi.advanceTimersByTime(15_000);
      const done = await call<VideoStatusDto>(`/videos/${video.id}/status`);
      expect(['completed', 'no_highlights']).toContain(done.status);
      expect((await call<VideoDto>(`/videos/${video.id}`)).duration).toBeGreaterThan(0);
    });

    it('берёт название из запроса, а ошибку скачивания отдаёт в статусе', async () => {
      await login();
      const project = await createProject('Сбои');
      const video = await post<VideoDto>(`/projects/${project.id}/videos/import`, {
        url: 'https://example.com/fail',
        title: 'Закрытый ролик',
      });
      expect(video.title).toBe('Закрытый ролик');

      vi.advanceTimersByTime(5000);
      const failed = await call<VideoStatusDto>(`/videos/${video.id}/status`);
      expect(failed.status).toBe('import_failed');
      expect(failed.error).toMatch(/Не удалось скачать/);
    });

    it('отклоняет не ссылку и локальные адреса', async () => {
      await login();
      const project = await createProject('Ссылки');
      for (const url of ['not a url', 'ftp://example.com/a', 'http://localhost/a']) {
        const result = await raw({
          url: `/projects/${project.id}/videos/import`,
          method: 'POST',
          body: { url },
        });
        expect(result.error).toMatchObject({ status: 422 });
      }
    });
  });
});
