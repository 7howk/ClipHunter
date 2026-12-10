import {
  baseApi,
  type ChangePasswordDto,
  type CredentialsDto,
  type UserDto,
  type UserSettingsDto,
} from '@/shared/api';

/**
 * Сессия — HttpOnly cookie, её ставит backend. Клиент узнаёт, кто вошёл,
 * только через GET /auth/me: 401 означает «гость».
 */
export const userApi = baseApi.injectEndpoints({
  endpoints: (build) => ({
    // eslint-disable-next-line @typescript-eslint/no-invalid-void-type -- void делает аргумент RTK Query необязательным
    getMe: build.query<UserDto, void>({
      query: () => '/auth/me',
      providesTags: ['User'],
    }),

    register: build.mutation<UserDto, CredentialsDto>({
      query: (body) => ({ url: '/auth/register', method: 'POST', body }),
      onQueryStarted: async (_arg, { dispatch, queryFulfilled }) => {
        try {
          const { data } = await queryFulfilled;
          dispatch(userApi.util.upsertQueryData('getMe', undefined, data));
        } catch {
          // Ошибку входа покажет сама форма; кеш пользователя остаётся прежним
        }
      },
    }),

    login: build.mutation<UserDto, CredentialsDto>({
      query: (body) => ({ url: '/auth/login', method: 'POST', body }),
      onQueryStarted: async (_arg, { dispatch, queryFulfilled }) => {
        try {
          const { data } = await queryFulfilled;
          dispatch(userApi.util.upsertQueryData('getMe', undefined, data));
        } catch {
          // Ошибку входа покажет сама форма; кеш пользователя остаётся прежним
        }
      },
    }),

    // eslint-disable-next-line @typescript-eslint/no-invalid-void-type -- void делает аргумент RTK Query необязательным
    getSettings: build.query<UserSettingsDto, void>({
      query: () => '/settings',
      providesTags: ['Settings'],
    }),

    // Порог меняет выдачу моментов, поэтому списки хайлайтов перечитываются
    updateSettings: build.mutation<UserSettingsDto, UserSettingsDto>({
      query: (body) => ({ url: '/settings', method: 'PATCH', body }),
      invalidatesTags: ['Settings', 'Highlight'],
    }),

    changePassword: build.mutation<null, ChangePasswordDto>({
      query: (body) => ({ url: '/auth/password', method: 'POST', body }),
    }),

    // eslint-disable-next-line @typescript-eslint/no-invalid-void-type -- void делает аргумент RTK Query необязательным
    logout: build.mutation<null, void>({
      query: () => ({ url: '/auth/logout', method: 'POST' }),
      // Данные прошлого пользователя не должны пережить выход
      onQueryStarted: async (_arg, { dispatch, queryFulfilled }) => {
        try {
          await queryFulfilled;
        } catch {
          // Сессия могла уже истечь: кеш всё равно сбрасываем
        }
        dispatch(baseApi.util.resetApiState());
      },
    }),
  }),
});

export const {
  useGetMeQuery,
  useRegisterMutation,
  useLoginMutation,
  useLogoutMutation,
  useGetSettingsQuery,
  useUpdateSettingsMutation,
  useChangePasswordMutation,
} = userApi;
