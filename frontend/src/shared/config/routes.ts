export const routes = {
  home: '/',
  login: '/login',
  register: '/register',
  /** Устаревший адрес загрузки: перенаправляет в кабинет. */
  legacyUpload: '/upload',
  projects: '/projects',
  settings: '/settings',
  project: (id: string) => `/projects/${encodeURIComponent(id)}`,
  projectPattern: '/projects/:projectId',
  video: (id: string) => `/videos/${encodeURIComponent(id)}`,
  videoPattern: '/videos/:videoId',
} as const;

/** Адрес входа с возвратом на страницу, которую пользователь хотел открыть. */
export function loginRoute(next?: string): string {
  return next && isSafeNext(next) && next !== routes.projects
    ? `${routes.login}?next=${encodeURIComponent(next)}`
    : routes.login;
}

/** Возврат только внутри приложения: `//evil.example` и абсолютные адреса отбрасываются. */
export function isSafeNext(next: string | null | undefined): next is string {
  return (
    typeof next === 'string' &&
    next.startsWith('/') &&
    !next.startsWith('//') &&
    !next.includes('\\')
  );
}

/** Якоря секций лендинга, на которые ссылается шапка. */
export const landingAnchors = {
  how: 'how',
  result: 'result',
  principles: 'principles',
} as const;
