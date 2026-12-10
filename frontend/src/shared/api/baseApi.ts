import type { BaseQueryFn, FetchArgs, FetchBaseQueryError } from '@reduxjs/toolkit/query';
import { createApi, fetchBaseQuery } from '@reduxjs/toolkit/query/react';

import { API_MODE, API_URL } from '@/shared/config';

import { mockBaseQuery } from './mock/mockBaseQuery';

const rawBaseQuery: BaseQueryFn<string | FetchArgs, unknown, FetchBaseQueryError> =
  API_MODE === 'mock'
    ? mockBaseQuery
    : fetchBaseQuery({ baseUrl: `${API_URL}/api/v1`, credentials: 'same-origin' });

function isAuthRequest(args: string | FetchArgs): boolean {
  const url = typeof args === 'string' ? args : args.url;
  return url.startsWith('/auth/');
}

/**
 * Любой 401 вне /auth означает, что сессия кончилась. Запрос текущего пользователя
 * перечитывается, получает 401, и защищённые маршруты отправляют на страницу входа.
 */
const baseQuery: BaseQueryFn<string | FetchArgs, unknown, FetchBaseQueryError> = async (
  args,
  api,
  extraOptions,
) => {
  const result = await rawBaseQuery(args, api, extraOptions);
  if (result.error?.status === 401 && !isAuthRequest(args)) {
    api.dispatch(baseApi.util.invalidateTags(['User']));
  }
  return result;
};

/**
 * Корневой RTK Query API. Сущности добавляют свои endpoints через injectEndpoints,
 * поэтому shared ничего не знает о конкретных слайсах.
 */
export const baseApi = createApi({
  reducerPath: 'api',
  baseQuery,
  tagTypes: ['User', 'Settings', 'Project', 'Video', 'Highlight', 'Clip'],
  endpoints: () => ({}),
});
