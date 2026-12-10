import { combineSlices, configureStore } from '@reduxjs/toolkit';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Provider } from 'react-redux';
import { createMemoryRouter, RouterProvider } from 'react-router';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { baseApi } from '@/shared/api';

import { AuthForm } from './AuthForm';

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });

function renderForm(mode: 'login' | 'register', next?: string) {
  const store = configureStore({
    reducer: combineSlices(baseApi),
    middleware: (getDefault) => getDefault().concat(baseApi.middleware),
  });
  const router = createMemoryRouter([
    { path: '/', element: <AuthForm mode={mode} next={next} /> },
    { path: '/projects', element: <p>Кабинет</p> },
    { path: '/videos/v1', element: <p>Видео</p> },
  ]);
  render(
    <Provider store={store}>
      <RouterProvider router={router} />
    </Provider>,
  );
}

async function fill(username: string, password: string) {
  await userEvent.type(screen.getByLabelText('Имя пользователя'), username);
  await userEvent.type(screen.getByLabelText('Пароль'), password);
}

describe('AuthForm', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('после входа возвращает на страницу из next', async () => {
    const calls: string[] = [];
    vi.stubGlobal('fetch', async (request: Request) => {
      calls.push(`${request.method} ${new URL(request.url).pathname}`);
      return json({ id: 'u1', username: 'streamer', created_at: '2026-12-01T10:00:00Z' });
    });
    renderForm('login', '/videos/v1');

    await fill('streamer', 'correct horse');
    await userEvent.click(screen.getByRole('button', { name: 'Войти' }));

    expect(await screen.findByText('Видео')).toBeInTheDocument();
    expect(calls).toContain('POST /api/v1/auth/login');
  });

  it('игнорирует чужой адрес в next и ведёт в кабинет', async () => {
    vi.stubGlobal('fetch', async () =>
      json({ id: 'u1', username: 'streamer', created_at: '2026-12-01T10:00:00Z' }),
    );
    renderForm('login', '//evil.example');

    await fill('streamer', 'correct horse');
    await userEvent.click(screen.getByRole('button', { name: 'Войти' }));

    expect(await screen.findByText('Кабинет')).toBeInTheDocument();
  });

  it('показывает ошибку сервера', async () => {
    vi.stubGlobal('fetch', async () =>
      json({ error: { code: 'invalid_credentials', message: 'Неверное имя или пароль' } }, 401),
    );
    renderForm('login');

    await fill('streamer', 'wrong password');
    await userEvent.click(screen.getByRole('button', { name: 'Войти' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Неверное имя или пароль');
  });

  it('при регистрации проверяет пароль до отправки', async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);
    renderForm('register');

    await fill('streamer', 'short');
    await userEvent.click(screen.getByRole('button', { name: 'Создать аккаунт' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('не короче 8 символов');
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
