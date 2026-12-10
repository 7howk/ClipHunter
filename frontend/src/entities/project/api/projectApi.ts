import { baseApi, type ProjectDto, type ProjectPageDto } from '@/shared/api';

export const projectApi = baseApi.injectEndpoints({
  endpoints: (build) => ({
    listProjects: build.query<ProjectPageDto, { limit?: number; offset?: number } | undefined>({
      query: (page) => ({
        url: '/projects',
        params: { limit: page?.limit ?? 20, offset: page?.offset ?? 0 },
      }),
      providesTags: (result) => [
        { type: 'Project', id: 'LIST' },
        ...(result?.items.map((item) => ({ type: 'Project' as const, id: item.id })) ?? []),
      ],
    }),

    getProject: build.query<ProjectDto, string>({
      query: (projectId) => `/projects/${projectId}`,
      providesTags: (_result, _error, projectId) => [{ type: 'Project', id: projectId }],
    }),

    createProject: build.mutation<ProjectDto, { title: string }>({
      query: (body) => ({ url: '/projects', method: 'POST', body }),
      invalidatesTags: [{ type: 'Project', id: 'LIST' }],
    }),

    renameProject: build.mutation<ProjectDto, { projectId: string; title: string }>({
      query: ({ projectId, title }) => ({
        url: `/projects/${projectId}`,
        method: 'PATCH',
        body: { title },
      }),
      invalidatesTags: (_result, error, { projectId }) =>
        error
          ? []
          : [
              { type: 'Project', id: projectId },
              { type: 'Project', id: 'LIST' },
            ],
    }),

    deleteProject: build.mutation<null, string>({
      query: (projectId) => ({ url: `/projects/${projectId}`, method: 'DELETE' }),
      // Тег самого проекта не трогаем: иначе открытая страница запросит уже удалённое
      invalidatesTags: (_result, error) => (error ? [] : [{ type: 'Project', id: 'LIST' }]),
    }),
  }),
});

export const {
  useListProjectsQuery,
  useGetProjectQuery,
  useCreateProjectMutation,
  useRenameProjectMutation,
  useDeleteProjectMutation,
} = projectApi;
