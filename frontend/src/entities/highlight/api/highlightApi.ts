import { baseApi, type HighlightDto, type HighlightListDto } from '@/shared/api';

export const highlightApi = baseApi.injectEndpoints({
  endpoints: (build) => ({
    getVideoHighlights: build.query<HighlightListDto, string>({
      query: (videoId) => `/videos/${videoId}/highlights`,
      providesTags: (result, _error, videoId) => [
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
