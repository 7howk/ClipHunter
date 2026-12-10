import { combineSlices, configureStore } from '@reduxjs/toolkit';
import { render, screen } from '@testing-library/react';
import { Provider } from 'react-redux';
import { createMemoryRouter, RouterProvider, useLocation } from 'react-router';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { baseApi } from '@/shared/api';

import { RequireAuth } from './RequireAuth';

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });

function LoginProbe() {
  const location = useLocation();
  return <p>Вход: {location.pathname + location.search}</p>;
}

function renderAt(path: string) {
  const store = configureStore({
    reducer: combineSlices(baseApi),
    middleware: (getDefault) => getDefault().concat(baseApi.middleware),
  });
  const router = createMemoryRouter(
    [
      { path: '/login', element: <LoginProbe /> },
      {
        element: <RequireAuth />,
        children: [{ path: '/projects/:projectId', element: <p>Закрытая страница</p> }],
      },
    ],
    { initialEntries: [path] },
  );
  render(
    <Provider store={store}>
      <RouterProvider router={router} />
    </Provider>,
  );
}

describe('RequireAuth', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('отправляет гостя на вход и запоминает, куда он шёл', async () => {
    vi.stubGlobal('fetch', async () =>
      json({ error: { code: 'unauthorized', message: 'Войдите в аккаунт' } }, 401),
    );
    renderAt('/projects/p1?tab=videos');

    expect(
      await screen.findByText('Вход: /login?next=%2Fprojects%2Fp1%3Ftab%3Dvideos'),
    ).toBeInTheDocument();
  });

  it('пускает вошедшего', async () => {
    vi.stubGlobal('fetch', async () =>
      json({ id: 'u1', username: 'streamer', created_at: '2026-12-01T10:00:00Z' }),
    );
    renderAt('/projects/p1');

    expect(await screen.findByText('Закрытая страница')).toBeInTheDocument();
  });

  it('при сбое сети не выбрасывает на вход, а предлагает повторить', async () => {
    vi.stubGlobal('fetch', async () => {
      throw new TypeError('network');
    });
    renderAt('/projects/p1');

    expect(await screen.findByRole('button', { name: 'Повторить' })).toBeInTheDocument();
  });
});
