import { combineSlices, configureStore } from '@reduxjs/toolkit';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Provider } from 'react-redux';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { localPreviewSlice, previewAttached } from '@/entities/video';
import { generatedClipsSlice } from '@/features/generate-clips';
import { highlightSelectionSlice, highlightToggled } from '@/features/select-highlights';
import { baseApi, type HighlightDto, type VideoDto } from '@/shared/api';

import { HighlightsWorkspace } from './HighlightsWorkspace';

const video: VideoDto = {
  id: 'v1',
  project_id: 'p1',
  title: 'Стрим',
  source_url: 'https://example.com/watch',
  original_filename: null,
  file_size: null,
  duration: 1200,
  status: 'completed',
  created_at: '2026-11-25T10:00:00Z',
  updated_at: '2026-11-25T10:00:00Z',
};

const makeHighlights = (count: number): HighlightDto[] =>
  Array.from({ length: count }, (_, index) => ({
    id: `h${index + 1}`,
    video_id: 'v1',
    start_time: index * 60,
    end_time: index * 60 + 30,
    score: 100 - index,
    category: 'funny',
    title: `Момент номер ${index + 1}`,
    description: 'Описание',
    reason: 'Причина',
  }));

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });

function stubSource(handler: () => Response) {
  const calls: string[] = [];
  vi.stubGlobal('fetch', async (request: Request) => {
    const path = new URL(request.url).pathname.replace('/api/v1', '');
    calls.push(path);
    return path === '/videos/v1/source'
      ? handler()
      : json({ error: { code: 'not_found', message: 'Не найдено' } }, 404);
  });
  return calls;
}

const sourceDto = (url: string) => ({
  url,
  expires_at: '2026-12-10T18:00:00Z',
  content_type: 'video/mp4',
});

function renderWorkspace(count: number, localUrl?: string) {
  const store = configureStore({
    reducer: combineSlices(
      baseApi,
      localPreviewSlice,
      highlightSelectionSlice,
      generatedClipsSlice,
    ),
    middleware: (getDefault) => getDefault().concat(baseApi.middleware),
  });
  if (localUrl) store.dispatch(previewAttached({ videoId: 'v1', url: localUrl }));
  const view = render(
    <Provider store={store}>
      <MemoryRouter>
        <HighlightsWorkspace video={video} highlights={makeHighlights(count)} minScore={60} />
      </MemoryRouter>
    </Provider>,
  );
  return { store, ...view };
}

const cards = () =>
  within(screen.getByRole('list', { name: /Найденные моменты/ })).getAllByRole('listitem');

describe('HighlightsWorkspace: список моментов', () => {
  beforeEach(() => {
    stubSource(() => json(sourceDto('https://storage.test/video.mp4')));
    vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue(undefined);
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('показывает все моменты, если их не больше восьми', () => {
    renderWorkspace(8);

    expect(cards()).toHaveLength(8);
    expect(screen.queryByRole('button', { name: /Показать ещё/ })).not.toBeInTheDocument();
  });

  it('сворачивает длинный список до восьми и раскрывает его', async () => {
    renderWorkspace(12);

    expect(cards()).toHaveLength(8);
    await userEvent.click(screen.getByRole('button', { name: 'Показать ещё 4' }));
    expect(cards()).toHaveLength(12);

    await userEvent.click(screen.getByRole('button', { name: 'Свернуть' }));
    expect(cards()).toHaveLength(8);
  });

  it('раскрывает список, если нажать на скрытый момент на таймлайне', async () => {
    renderWorkspace(12);
    expect(screen.queryByRole('article', { name: /Момент 11:/ })).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: /^Момент 11: Момент номер 11/ }));

    expect(cards()).toHaveLength(12);
    expect(screen.getByRole('article', { name: /Момент 11:/ })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Свернуть' })).toBeInTheDocument();
  });

  it('учитывает выбранные скрытые моменты', () => {
    const { store } = renderWorkspace(12);

    act(() => store.dispatch(highlightToggled({ videoId: 'v1', highlightId: 'h11' })));

    expect(screen.getByText('Среди скрытых отмечено: 1')).toBeInTheDocument();
    expect(screen.getByText('Выбрано 1 из 12')).toBeInTheDocument();
  });
});

describe('HighlightsWorkspace: плеер', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  const queryPlayer = (container: HTMLElement) => container.querySelector('video');
  const player = (container: HTMLElement) => {
    const element = queryPlayer(container);
    if (!element) throw new Error('Плеер не найден');
    return element;
  };

  it('берёт локальный blob и не просит ссылку у backend', () => {
    const calls = stubSource(() => json(sourceDto('https://storage.test/video.mp4')));
    const { container } = renderWorkspace(3, 'blob:local');

    expect(player(container)).toHaveAttribute('src', 'blob:local');
    expect(calls).toEqual([]);
  });

  it('без локального файла берёт подписанную ссылку', async () => {
    stubSource(() => json(sourceDto('https://storage.test/video.mp4')));
    const { container } = renderWorkspace(3);

    await waitFor(() =>
      expect(player(container)).toHaveAttribute('src', 'https://storage.test/video.mp4'),
    );
  });

  it('перематывает на начало момента и запускает воспроизведение', async () => {
    stubSource(() => json(sourceDto('https://storage.test/video.mp4')));
    const play = vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue(undefined);
    const { container } = renderWorkspace(3);
    await waitFor(() => expect(queryPlayer(container)).not.toBeNull());
    const element = player(container);
    Object.defineProperty(element, 'readyState', { value: 4 });

    await userEvent.click(
      screen.getAllByRole('button', { name: 'Проиграть момент' })[1] as HTMLElement,
    );

    expect(element.currentTime).toBe(60);
    expect(play).toHaveBeenCalled();
  });

  it('один раз перезапрашивает ссылку при ошибке, потом объясняет', async () => {
    const calls = stubSource(() => json(sourceDto('https://storage.test/video.mkv')));
    const { container } = renderWorkspace(3);
    await waitFor(() => expect(queryPlayer(container)).not.toBeNull());

    fireEvent.error(player(container));
    await waitFor(() => expect(calls).toHaveLength(2));
    await waitFor(() => expect(queryPlayer(container)).not.toBeNull());
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();

    fireEvent.error(player(container));
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Браузер не может воспроизвести исходник. Нарежьте клип, чтобы посмотреть момент',
    );
    expect(calls).toHaveLength(2);
    expect(screen.getAllByRole('button', { name: 'Смотреть' })[0]).toBeDisabled();
  });

  it('сообщает, если ссылку получить не удалось', async () => {
    stubSource(() => json({ error: { code: 'conflict', message: 'Файла ещё нет' } }, 409));
    renderWorkspace(3);

    expect(await screen.findByText('Превью сейчас недоступно')).toBeInTheDocument();
    expect(screen.getByText('Файла ещё нет')).toBeInTheDocument();
  });
});
