import { useCallback, useRef, useState } from 'react';

import { hasSourceFile, useGetVideoSourceQuery } from '@/entities/video';
import { getErrorMessage, type VideoDto } from '@/shared/api';
import { API_MODE } from '@/shared/config';

export type VideoSourceState =
  | { kind: 'loading' }
  | { kind: 'ready'; url: string; local: boolean }
  /** Режим mock: превью есть только у файла, загруженного в этой вкладке. */
  | { kind: 'demo' }
  | { kind: 'unavailable'; message: string }
  /** Браузер не смог воспроизвести исходник даже после повторного запроса ссылки. */
  | { kind: 'failed' };

/**
 * Источник для плеера: локальный blob вкладки, иначе подписанная ссылка backend.
 * Ошибку `<video>` разбираем так: один раз перезапрашиваем ссылку (она могла истечь),
 * со второй ошибки признаём исходник непроигрываемым.
 */
export function useVideoSource(video: VideoDto, localUrl: string | undefined) {
  const retried = useRef(false);
  const [failed, setFailed] = useState(false);
  /** Растёт при каждом повторе, чтобы `<video>` пересоздался с новой ссылкой. */
  const [attempt, setAttempt] = useState(0);

  const needRemote = !localUrl && hasSourceFile(video.status);
  const { data, error, isFetching, refetch } = useGetVideoSourceQuery(video.id, {
    skip: !needRemote,
  });

  const reportError = useCallback(() => {
    if (!localUrl && !retried.current) {
      retried.current = true;
      setAttempt((value) => value + 1);
      void refetch();
      return;
    }
    setFailed(true);
  }, [localUrl, refetch]);

  let state: VideoSourceState;
  if (failed) state = { kind: 'failed' };
  else if (localUrl) state = { kind: 'ready', url: localUrl, local: true };
  else if (!needRemote) {
    state = { kind: 'unavailable', message: 'У этого видео ещё нет файла для превью' };
  } else if (data && !isFetching) state = { kind: 'ready', url: data.url, local: false };
  else if (error) {
    const conflictInDemo = API_MODE === 'mock' && 'status' in error && error.status === 409;
    state = conflictInDemo
      ? { kind: 'demo' }
      : { kind: 'unavailable', message: getErrorMessage(error) };
  } else state = { kind: 'loading' };

  return { state, attempt, reportError };
}
