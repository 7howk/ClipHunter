import { useId, useState, type FormEvent } from 'react';

import { useChangePasswordMutation } from '@/entities/user';
import { getErrorMessage } from '@/shared/api';
import { Button, Notice } from '@/shared/ui';

import styles from './ChangePasswordForm.module.css';

const MIN_LENGTH = 8;

/** Смена пароля: текущий, новый и повтор нового. Остальные сессии закрывает сервер. */
export function ChangePasswordForm() {
  const id = useId();
  const [changePassword, { isLoading, error, isSuccess, reset }] = useChangePasswordMutation();
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [repeat, setRepeat] = useState('');
  const [fieldError, setFieldError] = useState<string | null>(null);

  const edit = (setter: (value: string) => void) => (value: string) => {
    setter(value);
    setFieldError(null);
    if (error || isSuccess) reset();
  };

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (isLoading) return;
    if (next.length < MIN_LENGTH) {
      setFieldError('Новый пароль должен быть не короче 8 символов');
      return;
    }
    if (next !== repeat) {
      setFieldError('Новый пароль и повтор не совпадают. Введите их ещё раз');
      return;
    }
    setFieldError(null);
    const result = await changePassword({ current_password: current, new_password: next });
    if (!result.error) {
      setCurrent('');
      setNext('');
      setRepeat('');
    }
  };

  const fields = [
    {
      key: 'current',
      label: 'Текущий пароль',
      value: current,
      set: setCurrent,
      auto: 'current-password',
    },
    { key: 'next', label: 'Новый пароль', value: next, set: setNext, auto: 'new-password' },
    {
      key: 'repeat',
      label: 'Повторите новый пароль',
      value: repeat,
      set: setRepeat,
      auto: 'new-password',
    },
  ] as const;

  return (
    <form className={styles.form} onSubmit={(event) => void onSubmit(event)} noValidate>
      {fields.map((field) => (
        <div key={field.key} className={styles.field}>
          <label htmlFor={`${id}-${field.key}`} className={styles.label}>
            {field.label}
          </label>
          <input
            id={`${id}-${field.key}`}
            className={styles.input}
            type="password"
            value={field.value}
            autoComplete={field.auto}
            maxLength={128}
            onChange={(event) => edit(field.set)(event.target.value)}
            aria-describedby={field.key === 'next' ? `${id}-hint` : undefined}
            required
          />
          {field.key === 'next' && (
            <p id={`${id}-hint`} className={styles.hint}>
              От 8 символов
            </p>
          )}
        </div>
      ))}

      {fieldError && (
        <Notice tone="error" title="Проверьте поля">
          {fieldError}
        </Notice>
      )}
      {error && (
        <Notice tone="error" title="Не удалось сменить пароль">
          {getErrorMessage(error)}
        </Notice>
      )}
      {isSuccess && (
        <Notice title="Пароль изменён">На остальных устройствах нужно будет войти заново</Notice>
      )}

      <Button type="submit" loading={isLoading} disabled={!current || !next || !repeat}>
        Сменить пароль
      </Button>
    </form>
  );
}
