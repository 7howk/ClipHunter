import { baseApi, type HighlightDto, type HighlightListDto } from '@/shared/api';

export interface VideoHighlightsArg {
  videoId: string;
  /** Целое 0..100; не сохраняется в настройках. */
  minScore?: number;
}

export const highlightApi = baseApi.injectEndpoints({
  endpoints: (build) => ({
    getVideoHighlights: build.query<HighlightListDto, VideoHighlightsArg>({
      // Без minScore backend применяет порог из настроек пользователя
      query: ({ videoId, minScore }) => ({
        url: `/videos/${videoId}/highlights`,
        params: minScore === undefined ? undefined : { min_score: minScore },
      }),
      providesTags: (result, _error, { videoId }) => [
        { type: 'Highlight', id: `video-${videoId}` },
        ...(result?.items.map((item) => ({ type: 'Highlight' as const, id: item.id })) ?? []),
      ],
    }),

    getHighlight: build.query<HighlightDto, string>({
      query: (highlightId) => `/highlights/${highlightId}`,
      providesTags: (_result, _error, highlightId) => [{ type: 'Highlight', id: highlightId }],
    }),
  }),
});

export const { useGetVideoHighlightsQuery, useGetHighlightQuery } = highlightApi;
