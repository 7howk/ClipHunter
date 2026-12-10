import { createSlice, isAnyOf, type PayloadAction } from '@reduxjs/toolkit';

import { videoApi } from '@/entities/video';

/** Какие моменты пользователь отметил для нарезки, по видео. */
export interface HighlightSelectionState {
  byVideo: Record<string, string[]>;
}

const initialState: HighlightSelectionState = { byVideo: {} };
const EMPTY: readonly string[] = [];

export const highlightSelectionSlice = createSlice({
  name: 'highlightSelection',
  initialState,
  reducers: {
    highlightToggled(state, action: PayloadAction<{ videoId: string; highlightId: string }>) {
      const { videoId, highlightId } = action.payload;
      const current = state.byVideo[videoId] ?? [];
      state.byVideo[videoId] = current.includes(highlightId)
        ? current.filter((id) => id !== highlightId)
        : [...current, highlightId];
    },
    selectionCleared(state, action: PayloadAction<string>) {
      state.byVideo[action.payload] = [];
    },
  },
  extraReducers: (builder) => {
    // После повторной обработки или удаления прежних хайлайтов не существует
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
    selectSelectedHighlightIds: (state, videoId: string): readonly string[] =>
      state.byVideo[videoId] ?? EMPTY,
  },
});

export const { highlightToggled, selectionCleared } = highlightSelectionSlice.actions;
export const { selectSelectedHighlightIds } = highlightSelectionSlice.selectors;

export type HighlightSelectionRootState = {
  [highlightSelectionSlice.reducerPath]: HighlightSelectionState;
};
