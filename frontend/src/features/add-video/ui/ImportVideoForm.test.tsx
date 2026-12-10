import { combineSlices, configureStore } from '@reduxjs/toolkit';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Provider } from 'react-redux';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { baseApi } from '@/shared/api';

import { ImportVideoForm } from './ImportVideoForm';

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });

function renderForm(onAdded = vi.fn()) {
  const store = configureStore({
    reducer: combineSlices(baseApi),
    middleware: (getDefault) => getDefault().concat(baseApi.middleware),
  });
  render(
    <Provider store={store}>
      <ImportVideoForm projectId="p1" onAdded={onAdded} />
    </Provider>,
  );
  return onAdded;
}

describe('ImportVideoForm', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('отправляет ссылку и необязательное название', async () => {
    const bodies: unknown[] = [];
    vi.stubGlobal('fetch', async (request: Request) => {
      bodies.push({ path: new URL(request.url).pathname, body: await request.json() });
      return json({ id: 'v1', project_id: 'p1', status: 'importing' }, 202);
    });
    const onAdded = renderForm();

    await userEvent.type(screen.getByLabelText('Ссылка на видео'), 'https://youtu.be/abc');
    await userEvent.type(screen.getByLabelText(/Название/), 'Финал');
    await userEvent.click(screen.getByRole('button', { name: 'Скачать и найти моменты' }));

    expect(await vi.waitFor(() => onAdded.mock.calls[0])).toEqual(['v1']);
    expect(bodies).toEqual([
      {
        path: '/api/v1/projects/p1/videos/import',
        body: { url: 'https://youtu.be/abc', title: 'Финал' },
      },
    ]);
  });

  it('не отправляет то, что не похоже на ссылку', async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);
    renderForm();

    await userEvent.type(screen.getByLabelText('Ссылка на видео'), 'просто текст');
    await userEvent.click(screen.getByRole('button', { name: 'Скачать и найти моменты' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('не похоже на ссылку');
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('показывает отказ сервера', async () => {
    vi.stubGlobal('fetch', async () =>
      json(
        { error: { code: 'invalid_input', message: 'Локальные адреса не поддерживаются' } },
        422,
      ),
    );
    renderForm();

    await userEvent.type(screen.getByLabelText('Ссылка на видео'), 'http://10.0.0.1/a');
    await userEvent.click(screen.getByRole('button', { name: 'Скачать и найти моменты' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Локальные адреса');
  });
});
