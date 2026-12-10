import { createSlice, isAnyOf, type PayloadAction } from '@reduxjs/toolkit';

import { videoApi } from '@/entities/video';

export interface RequestedClip {
  clipId: string;
  highlightId: string;
}

/**
 * Запрошенные клипы по видео. В контракте API нет списка клипов видео,
 * поэтому id созданных клипов запоминаем на клиенте (см. clipStorage).
 */
export interface GeneratedClipsState {
  byVideo: Record<string, RequestedClip[]>;
}

const initialState: GeneratedClipsState = { byVideo: {} };
const EMPTY: readonly RequestedClip[] = [];

export const generatedClipsSlice = createSlice({
  name: 'generatedClips',
  initialState,
  reducers: {
    /** Другая вкладка изменила сохранённый список. */
    clipsRestored(_state, action: PayloadAction<GeneratedClipsState>) {
      return action.payload;
    },
    clipRequested(state, action: PayloadAction<{ videoId: string } & RequestedClip>) {
      const { videoId, clipId, highlightId } = action.payload;
      const list = state.byVideo[videoId] ?? [];
      state.byVideo[videoId] = [
        ...list.filter((c) => c.highlightId !== highlightId),
        { clipId, highlightId },
      ];
    },
  },
  extraReducers: (builder) => {
    // Backend удаляет клипы при повторной обработке и вместе с видео
    builder.addMatcher(
      isAnyOf(
        videoApi.endpoints.startProcessing.matchFulfilled,
        videoApi.endpoints.deleteVideo.matchFulfilled,
      ),
      (state, action) => {
        const arg = action.meta.arg.originalArgs;
        const videoId = typeof arg === 'string' ? arg : arg.videoId;
        const { [videoId]: _removed, ...rest } = state.byVideo;
        state.byVideo = rest;
      },
    );
  },
  selectors: {
    selectRequestedClips: (state, videoId: string): readonly RequestedClip[] =>
      state.byVideo[videoId] ?? EMPTY,
  },
});

export const { clipRequested, clipsRestored } = generatedClipsSlice.actions;
export const { selectRequestedClips } = generatedClipsSlice.selectors;

export type GeneratedClipsRootState = { [generatedClipsSlice.reducerPath]: GeneratedClipsState };
