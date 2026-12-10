import {
  baseApi,
  type VideoDto,
  type VideoPageDto,
  type VideoSourceDto,
  type VideoStatusDto,
} from '@/shared/api';
import { getVideoContentType } from '@/shared/config';

/** Список видео проекта: тег `project-<id>` сбрасывается при любом изменении состава. */
const projectVideosTag = (projectId: string) => ({
  type: 'Video' as const,
  id: `project-${projectId}`,
});

/** Видео меняет счётчик видео в проекте, поэтому обновляем и проект. */
const videoChangedTags = (projectId: string) => [
  projectVideosTag(projectId),
  { type: 'Project' as const, id: projectId },
  { type: 'Project' as const, id: 'LIST' },
];

export const videoApi = baseApi.injectEndpoints({
  endpoints: (build) => ({
    listVideos: build.query<VideoPageDto, { projectId: string; limit?: number; offset?: number }>({
      query: ({ projectId, limit = 50, offset = 0 }) => ({
        url: `/projects/${projectId}/videos`,
        params: { limit, offset },
      }),
      providesTags: (result, _error, { projectId }) => [
        projectVideosTag(projectId),
        ...(result?.items.map((item) => ({ type: 'Video' as const, id: item.id })) ?? []),
      ],
    }),

    getVideo: build.query<VideoDto, string>({
      query: (videoId) => `/videos/${videoId}`,
      providesTags: (_result, _error, videoId) => [{ type: 'Video', id: videoId }],
    }),

    getVideoStatus: build.query<VideoStatusDto, string>({
      query: (videoId) => `/videos/${videoId}/status`,
      providesTags: (_result, _error, videoId) => [{ type: 'Video', id: videoId }],
    }),

    /**
     * Подписанная ссылка на исходник для плеера. Живёт 6 часов, поэтому кеш держим час;
     * при ошибке воспроизведения ссылку перезапрашивают через refetch.
     */
    getVideoSource: build.query<VideoSourceDto, string>({
      query: (videoId) => `/videos/${videoId}/source`,
      keepUnusedDataFor: 3600,
      providesTags: (_result, _error, videoId) => [{ type: 'Video', id: `source-${videoId}` }],
    }),

    /** Первый шаг загрузки файла: запись о видео без файла. */
    createVideo: build.mutation<VideoDto, { projectId: string; title: string }>({
      query: ({ projectId, title }) => ({
        url: `/projects/${projectId}/videos`,
        method: 'POST',
        body: { title },
      }),
      invalidatesTags: (_result, error, { projectId }) =>
        error ? [] : videoChangedTags(projectId),
    }),

    /** Импорт по ссылке: worker сам скачает видео и сам запустит анализ. */
    importVideo: build.mutation<VideoDto, { projectId: string; url: string; title?: string }>({
      query: ({ projectId, url, title }) => ({
        url: `/projects/${projectId}/videos/import`,
        method: 'POST',
        body: title ? { url, title } : { url },
      }),
      invalidatesTags: (_result, error, { projectId }) =>
        error ? [] : videoChangedTags(projectId),
    }),

    /**
     * Backend принимает видео потоком в теле запроса (не multipart):
     * имя файла — в query `filename`, Content-Type должен соответствовать расширению.
     */
    uploadVideo: build.mutation<VideoDto, { videoId: string; file: File }>({
      query: ({ videoId, file }) => ({
        url: `/videos/${videoId}/upload`,
        method: 'POST',
        params: { filename: file.name },
        headers: { 'Content-Type': getVideoContentType(file.name) },
        body: file,
      }),
      invalidatesTags: (result, _error, { videoId }) => [
        { type: 'Video', id: videoId },
        ...(result ? videoChangedTags(result.project_id) : []),
      ],
    }),

    startProcessing: build.mutation<VideoDto, string>({
      query: (videoId) => ({ url: `/videos/${videoId}/process`, method: 'POST' }),
      invalidatesTags: (result, _error, videoId) => [
        { type: 'Video', id: videoId },
        // Повторный запуск стирает прежние хайлайты
        { type: 'Highlight', id: `video-${videoId}` },
        ...(result ? [projectVideosTag(result.project_id)] : []),
      ],
    }),

    deleteVideo: build.mutation<null, { videoId: string; projectId: string }>({
      query: ({ videoId }) => ({ url: `/videos/${videoId}`, method: 'DELETE' }),
      // Тег самого видео не трогаем: иначе открытая страница запросит уже удалённое
      invalidatesTags: (_result, error, { projectId }) =>
        error ? [] : videoChangedTags(projectId),
    }),
  }),
});

export const {
  useListVideosQuery,
  useGetVideoQuery,
  useGetVideoSourceQuery,
  useGetVideoStatusQuery,
  useCreateVideoMutation,
  useImportVideoMutation,
  useUploadVideoMutation,
  useStartProcessingMutation,
  useDeleteVideoMutation,
} = videoApi;
