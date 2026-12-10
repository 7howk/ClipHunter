import type { Ref, SyntheticEvent } from 'react';

import type { VideoSourceState } from '../lib/useVideoSource';

import styles from './HighlightsWorkspace.module.css';

interface VideoPlayerProps {
  source: VideoSourceState;
  attempt: number;
  videoRef: Ref<HTMLVideoElement>;
  onError: () => void;
  onTimeUpdate: (event: SyntheticEvent<HTMLVideoElement>) => void;
  onLoadedMetadata: (event: SyntheticEvent<HTMLVideoElement>) => void;
  onSeeking: () => void;
  onSeeked: () => void;
}

/** Плеер исходника или понятное объяснение, почему его нет. */
export function VideoPlayer({ source, attempt, videoRef, onError, ...handlers }: VideoPlayerProps) {
  if (source.kind === 'ready') {
    return (
      <video
        // Новая ссылка после ошибки: пересоздаём элемент, иначе браузер не перечитает src
        key={`${source.url}-${attempt}`}
        ref={videoRef}
        className={styles.video}
        src={source.url}
        controls
        playsInline
        preload="metadata"
        onError={onError}
        {...handlers}
      />
    );
  }

  return (
    <div className={styles.noPreview} role={source.kind === 'loading' ? 'status' : undefined}>
      {source.kind === 'loading' && <p>Готовим превью…</p>}
      {source.kind === 'demo' && (
        <>
          <p>Превью недоступно в демо</p>
          <p className={styles.noPreviewHint}>
            Оно есть только у файла, загруженного в этой вкладке. Таймкоды и нарезка работают и без
            него
          </p>
        </>
      )}
      {source.kind === 'unavailable' && (
        <>
          <p>Превью сейчас недоступно</p>
          <p className={styles.noPreviewHint}>{source.message}</p>
        </>
      )}
      {source.kind === 'failed' && (
        <p role="alert">
          Браузер не может воспроизвести исходник. Нарежьте клип, чтобы посмотреть момент
        </p>
      )}
    </div>
  );
}
