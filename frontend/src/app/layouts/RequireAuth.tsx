import { Navigate, Outlet, useLocation } from 'react-router';

import { useGetMeQuery } from '@/entities/user';
import { getErrorMessage } from '@/shared/api';
import { loginRoute } from '@/shared/config';
import { Button, Notice } from '@/shared/ui';

/** Защищённые маршруты: гостя отправляем на вход и после него возвращаем на то же место. */
export function RequireAuth() {
  const location = useLocation();
  const { data: user, error, isLoading, refetch } = useGetMeQuery();

  if (error && 'status' in error && error.status === 401) {
    return <Navigate to={loginRoute(location.pathname + location.search)} replace />;
  }

  if (error && !user) {
    return (
      <main style={{ padding: 'var(--space-12) var(--gutter)' }}>
        <Notice
          tone="error"
          title="Не удалось проверить вход"
          action={
            <Button variant="secondary" size="sm" onClick={() => void refetch()}>
              Повторить
            </Button>
          }
        >
          {getErrorMessage(error)}
        </Notice>
      </main>
    );
  }

  if (isLoading || !user) {
    return (
      <p role="status" style={{ padding: 'var(--space-12) var(--gutter)', color: 'var(--ink-2)' }}>
        Проверяем вход…
      </p>
    );
  }

  return <Outlet />;
}
