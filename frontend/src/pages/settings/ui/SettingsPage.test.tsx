import { combineSlices, configureStore } from '@reduxjs/toolkit';
import { fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Provider } from 'react-redux';
import { MemoryRouter } from 'react-router';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { baseApi } from '@/shared/api';

import { SettingsPage } from './SettingsPage';

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });

interface Sent {
  key: string;
  body: unknown;
}

function stubBackend(routes: Record<string, (body: unknown) => Response>) {
  const sent: Sent[] = [];
  vi.stubGlobal('fetch', async (request: Request) => {
    const key = `${request.method} ${new URL(request.url).pathname.replace('/api/v1', '')}`;
    const text = await request.text();
    const body: unknown = text ? JSON.parse(text) : undefined;
    sent.push({ key, body });
    return (
      routes[key]?.(body) ?? json({ error: { code: 'not_found', message: 'Не найдено' } }, 404)
    );
  });
  return sent;
}

function renderPage() {
  const store = configureStore({
    reducer: combineSlices(baseApi),
    middleware: (getDefault) => getDefault().concat(baseApi.middleware),
  });
  render(
    <Provider store={store}>
      <MemoryRouter>
        <SettingsPage />
      </MemoryRouter>
    </Provider>,
  );
}

const me = { id: 'u1', username: 'streamer', created_at: '2026-11-25T10:00:00Z' };

describe('SettingsPage', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('сохраняет порог и показывает подпись шкалы', async () => {
    const sent = stubBackend({
      'GET /auth/me': () => json(me),
      'GET /settings': () => json({ min_score: 60 }),
      'PATCH /settings': (body) => json(body),
    });
    renderPage();

    const field = await screen.findByRole('spinbutton', { name: 'Порог интересности' });
    expect(field).toHaveValue(60);
    expect(screen.getByRole('button', { name: 'Сохранить' })).toBeDisabled();

    fireEvent.change(field, { target: { value: '45' } });
    expect(screen.getByText('требует контекста', { selector: 'span' })).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Сохранить' }));

    expect(await screen.findByText('Порог сохранён')).toBeInTheDocument();
    expect(sent.find((item) => item.key === 'PATCH /settings')?.body).toEqual({ min_score: 45 });
  });

  it('показывает ошибку сохранения порога', async () => {
    stubBackend({
      'GET /auth/me': () => json(me),
      'GET /settings': () => json({ min_score: 60 }),
      'PATCH /settings': () =>
        json({ error: { code: 'validation_error', message: 'Порог вне диапазона' } }, 422),
    });
    renderPage();

    const field = await screen.findByRole('spinbutton', { name: 'Порог интересности' });
    fireEvent.change(field, { target: { value: '10' } });
    await userEvent.click(screen.getByRole('button', { name: 'Сохранить' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Порог вне диапазона');
  });

  it('не отправляет пароль, если повтор не совпал или он короткий', async () => {
    const sent = stubBackend({
      'GET /auth/me': () => json(me),
      'GET /settings': () => json({ min_score: 60 }),
    });
    renderPage();

    await userEvent.type(await screen.findByLabelText('Текущий пароль'), 'old password');
    await userEvent.type(screen.getByLabelText('Новый пароль'), 'short');
    await userEvent.type(screen.getByLabelText('Повторите новый пароль'), 'short');
    await userEvent.click(screen.getByRole('button', { name: 'Сменить пароль' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('не короче 8 символов');

    await userEvent.clear(screen.getByLabelText('Новый пароль'));
    await userEvent.type(screen.getByLabelText('Новый пароль'), 'long enough pass');
    await userEvent.click(screen.getByRole('button', { name: 'Сменить пароль' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('не совпадают');

    expect(sent.some((item) => item.key === 'POST /auth/password')).toBe(false);
  });

  it('меняет пароль и сообщает об успехе', async () => {
    const sent = stubBackend({
      'GET /auth/me': () => json(me),
      'GET /settings': () => json({ min_score: 60 }),
      'POST /auth/password': () => new Response(null, { status: 204 }),
    });
    renderPage();

    await userEvent.type(await screen.findByLabelText('Текущий пароль'), 'old password');
    await userEvent.type(screen.getByLabelText('Новый пароль'), 'long enough pass');
    await userEvent.type(screen.getByLabelText('Повторите новый пароль'), 'long enough pass');
    await userEvent.click(screen.getByRole('button', { name: 'Сменить пароль' }));

    expect(await screen.findByText('Пароль изменён')).toBeInTheDocument();
    expect(sent.find((item) => item.key === 'POST /auth/password')?.body).toEqual({
      current_password: 'old password',
      new_password: 'long enough pass',
    });
  });

  it('показывает ошибку API при неверном текущем пароле', async () => {
    stubBackend({
      'GET /auth/me': () => json(me),
      'GET /settings': () => json({ min_score: 60 }),
      'POST /auth/password': () =>
        json({ error: { code: 'invalid_credentials', message: 'Неверный текущий пароль' } }, 401),
    });
    renderPage();

    await userEvent.type(await screen.findByLabelText('Текущий пароль'), 'wrong password');
    await userEvent.type(screen.getByLabelText('Новый пароль'), 'long enough pass');
    await userEvent.type(screen.getByLabelText('Повторите новый пароль'), 'long enough pass');
    await userEvent.click(screen.getByRole('button', { name: 'Сменить пароль' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Неверный текущий пароль');
  });
});
