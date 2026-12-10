import { useId, useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router';

import { useLoginMutation, useRegisterMutation } from '@/entities/user';
import { getErrorMessage } from '@/shared/api';
import { isSafeNext, routes } from '@/shared/config';
import { Button, Notice } from '@/shared/ui';

import styles from './AuthForm.module.css';

interface AuthFormProps {
  mode: 'login' | 'register';
  /** Куда вернуть после входа: адрес из `?next=`. */
  next?: string | null;
}

const COPY = {
  login: {
    submit: 'Войти',
    errorTitle: 'Не удалось войти',
    switchText: 'Нет аккаунта?',
    switchLink: 'Зарегистрироваться',
  },
  register: {
    submit: 'Создать аккаунт',
    errorTitle: 'Не удалось создать аккаунт',
    switchText: 'Уже есть аккаунт?',
    switchLink: 'Войти',
  },
} as const;

const USERNAME_PATTERN = /^[A-Za-z0-9_.-]{3,32}$/;

/** Форма входа и регистрации: имя и пароль, ошибки сервера показываются как есть. */
export function AuthForm({ mode, next }: AuthFormProps) {
  const navigate = useNavigate();
  const usernameId = useId();
  const passwordId = useId();
  const [login, loginState] = useLoginMutation();
  const [register, registerState] = useRegisterMutation();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [fieldError, setFieldError] = useState<string | null>(null);

  const copy = COPY[mode];
  const state = mode === 'login' ? loginState : registerState;
  const target = isSafeNext(next) ? next : routes.projects;
  const switchTo = mode === 'login' ? routes.register : routes.login;
  const switchSearch = isSafeNext(next) ? `?next=${encodeURIComponent(next)}` : '';

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (state.isLoading) return;
    const name = username.trim();

    // Правила регистрации проверяем до отправки; при входе решает сервер
    if (mode === 'register') {
      if (!USERNAME_PATTERN.test(name)) {
        setFieldError(
          'Имя: от 3 до 32 символов — латинские буквы, цифры, точка, дефис и подчёркивание',
        );
        return;
      }
      if (password.length < 8) {
        setFieldError('Пароль должен быть не короче 8 символов');
        return;
      }
    }
    setFieldError(null);

    const result = await (mode === 'login' ? login : register)({ username: name, password });
    if (!result.error) void navigate(target, { replace: true });
  };

  return (
    <form className={styles.form} onSubmit={(event) => void onSubmit(event)} noValidate>
      <div className={styles.field}>
        <label htmlFor={usernameId} className={styles.label}>
          Имя пользователя
        </label>
        <input
          id={usernameId}
          className={styles.input}
          value={username}
          autoComplete="username"
          autoCapitalize="none"
          spellCheck={false}
          maxLength={32}
          onChange={(event) => setUsername(event.target.value)}
          required
        />
      </div>
      <div className={styles.field}>
        <label htmlFor={passwordId} className={styles.label}>
          Пароль
        </label>
        <input
          id={passwordId}
          className={styles.input}
          type="password"
          value={password}
          autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
          maxLength={128}
          onChange={(event) => setPassword(event.target.value)}
          aria-describedby={mode === 'register' ? `${passwordId}-hint` : undefined}
          required
        />
        {mode === 'register' && (
          <p id={`${passwordId}-hint`} className={styles.hint}>
            От 8 символов
          </p>
        )}
      </div>

      {fieldError && (
        <Notice tone="error" title="Проверьте поля">
          {fieldError}
        </Notice>
      )}
      {state.error && (
        <Notice tone="error" title={copy.errorTitle}>
          {getErrorMessage(state.error)}
        </Notice>
      )}

      <Button type="submit" loading={state.isLoading} disabled={!username.trim() || !password}>
        {copy.submit}
      </Button>

      <p className={styles.switch}>
        {copy.switchText}{' '}
        <Link to={{ pathname: switchTo, search: switchSearch }}>{copy.switchLink}</Link>
      </p>
    </form>
  );
}
