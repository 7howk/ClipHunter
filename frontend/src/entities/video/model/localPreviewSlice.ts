import { createSlice, type PayloadAction } from '@reduxjs/toolkit';

import { videoApi } from '../api/videoApi';

/**
 * Локальное превью: blob-URL исходного файла, чтобы смотреть найденные моменты
 * без скачивания видео обратно с сервера. Живёт только в текущей вкладке.
 */
export interface LocalPreviewState {
  urls: Record<string, string>;
}

const initialState: LocalPreviewState = { urls: {} };

export const localPreviewSlice = createSlice({
  name: 'localPreview',
  initialState,
  reducers: {
    previewAttached(state, action: PayloadAction<{ videoId: string; url: string }>) {
      state.urls[action.payload.videoId] = action.payload.url;
    },
    previewReleased(state, action: PayloadAction<string>) {
      const { [action.payload]: _released, ...rest } = state.urls;
      state.urls = rest;
    },
  },
  extraReducers: (builder) => {
    builder.addMatcher(videoApi.endpoints.deleteVideo.matchFulfilled, (state, action) => {
      const { videoId } = action.meta.arg.originalArgs;
      const url = state.urls[videoId];
      if (!url) return;
      URL.revokeObjectURL(url);
      const { [videoId]: _removed, ...rest } = state.urls;
      state.urls = rest;
    });
  },
  selectors: {
    selectPreviewUrl: (state, videoId: string): string | undefined => state.urls[videoId],
  },
});

export const { previewAttached, previewReleased } = localPreviewSlice.actions;
export const { selectPreviewUrl } = localPreviewSlice.selectors;

/** Часть корневого состояния, которую читают селекторы слайса. */
export type LocalPreviewRootState = { [localPreviewSlice.reducerPath]: LocalPreviewState };
