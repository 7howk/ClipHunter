import { combineSlices, configureStore } from '@reduxjs/toolkit';
import { render, screen, within } from '@testing-library/react';
import { Provider } from 'react-redux';
import { createMemoryRouter, RouterProvider } from 'react-router';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { localPreviewSlice } from '@/entities/video';
import { baseApi } from '@/shared/api';

import { ProjectPage } from './ProjectPage';

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });

const project = {
  id: 'p1',
  title: 'Dota 2',
  video_count: 2,
  created_at: '2026-12-01T10:00:00Z',
  updated_at: '2026-12-01T10:00:00Z',
};

const video = (id: string, status: string, extra: object = {}) => ({
  id,
  project_id: 'p1',
  title: `Видео ${id}`,
  source_url: 'https://www.twitch.tv/videos/1',
  original_filename: null,
  file_size: null,
  duration: null,
  status,
  created_at: project.created_at,
  updated_at: project.updated_at,
  ...extra,
});

function stubBackend(routes: Record<string, () => Response>) {
  vi.stubGlobal('fetch', async (request: Request) => {
    const key = `${request.method} ${new URL(request.url).pathname.replace('/api/v1', '')}`;
    return routes[key]?.() ?? json({ error: { code: 'not_found', message: 'Не найдено' } }, 404);
  });
}

function renderPage() {
  const store = configureStore({
    reducer: combineSlices(baseApi, localPreviewSlice),
    middleware: (getDefault) => getDefault().concat(baseApi.middleware),
  });
  const router = createMemoryRouter([{ path: '/projects/:projectId', element: <ProjectPage /> }], {
    initialEntries: ['/projects/p1'],
  });
  render(
    <Provider store={store}>
      <RouterProvider router={router} />
    </Provider>,
  );
}

describe('ProjectPage', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('показывает видео проекта с этапом и причиной ошибки', async () => {
    stubBackend({
      'GET /projects/p1': () => json(project),
      'GET /projects/p1/videos': () =>
        json({
          items: [video('a', 'importing'), video('b', 'import_failed')],
          total: 2,
          limit: 50,
          offset: 0,
        }),
      'GET /videos/a/status': () =>
        json({
          id: 'a',
          status: 'importing',
          updated_at: project.updated_at,
          stage: 'downloading',
        }),
      'GET /videos/b/status': () =>
        json({
          id: 'b',
          status: 'import_failed',
          updated_at: project.updated_at,
          error: 'Ролик закрыт автором',
        }),
    });
    renderPage();

    const list = await screen.findByRole('list', { name: 'Видео проекта' });
    const rows = within(list).getAllByRole('listitem');
    const first = within(rows[0] as HTMLElement);
    const second = within(rows[1] as HTMLElement);
    expect(await first.findByText(/скачиваем видео/i)).toBeInTheDocument();
    expect(await second.findByText('Ролик закрыт автором')).toBeInTheDocument();
    expect(first.getByRole('link', { name: /Видео a/ })).toHaveAttribute('href', '/videos/a');
  });

  it('рисует пустое состояние и две формы добавления', async () => {
    stubBackend({
      'GET /projects/p1': () => json({ ...project, video_count: 0 }),
      'GET /projects/p1/videos': () => json({ items: [], total: 0, limit: 50, offset: 0 }),
    });
    renderPage();

    expect(await screen.findByText(/В проекте пока нет видео/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Ссылка' })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByRole('button', { name: 'Файл' })).toBeInTheDocument();
    expect(screen.getByLabelText('Ссылка на видео')).toBeInTheDocument();
  });

  it('говорит, если проект не найден', async () => {
    stubBackend({});
    renderPage();

    expect(await screen.findByRole('alert')).toHaveTextContent('Не удалось открыть проект');
    expect(screen.getByRole('link', { name: 'К проектам' })).toHaveAttribute('href', '/projects');
  });
});
