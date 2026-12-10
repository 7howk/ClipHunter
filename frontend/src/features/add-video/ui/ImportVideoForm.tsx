import { Link2 } from 'lucide-react';
import { useId, useState, type FormEvent } from 'react';

import { useImportVideoMutation } from '@/entities/video';
import { getErrorMessage } from '@/shared/api';
import { MAX_VIDEO_DURATION_SECONDS } from '@/shared/config';
import { formatDurationLimit } from '@/shared/lib';
import { Button, Notice } from '@/shared/ui';

import { validateVideoUrl } from '../lib/validateVideoUrl';

import styles from './AddVideoForm.module.css';

interface ImportVideoFormProps {
  projectId: string;
  /** Видео создано, сервер начал скачивание. */
  onAdded?: (videoId: string) => void;
}

/** Добавление по ссылке: сервер сам скачает видео и сам запустит анализ. */
export function ImportVideoForm({ projectId, onAdded }: ImportVideoFormProps) {
  const urlId = useId();
  const titleId = useId();
  const [importVideo, { isLoading, error, reset }] = useImportVideoMutation();
  const [url, setUrl] = useState('');
  const [title, setTitle] = useState('');
  const [urlError, setUrlError] = useState<string | null>(null);

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (isLoading) return;
    const problem = validateVideoUrl(url);
    setUrlError(problem);
    if (problem) return;

    const result = await importVideo({
      projectId,
      url: url.trim(),
      title: title.trim() || undefined,
    });
    if (result.data) {
      setUrl('');
      setTitle('');
      onAdded?.(result.data.id);
    }
  };

  return (
    <form className={styles.form} onSubmit={(event) => void onSubmit(event)} noValidate>
      <div className={styles.field}>
        <label htmlFor={urlId} className={styles.label}>
          Ссылка на видео
        </label>
        <input
          id={urlId}
          className={styles.input}
          type="url"
          inputMode="url"
          value={url}
          placeholder="https://www.youtube.com/watch?v=…"
          autoComplete="off"
          spellCheck={false}
          aria-describedby={`${urlId}-hint${urlError ? ` ${urlId}-error` : ''}`}
          aria-invalid={urlError ? true : undefined}
          onChange={(event) => {
            setUrl(event.target.value);
            if (urlError) setUrlError(null);
            if (error) reset();
          }}
          disabled={isLoading}
        />
        <p id={`${urlId}-hint`} className={styles.hint}>
          YouTube, Twitch, VK Видео, Rutube, Kick и другие. Видео скачается само, длиннее{' '}
          {formatDurationLimit(MAX_VIDEO_DURATION_SECONDS)} не подойдёт
        </p>
        {urlError && (
          <p id={`${urlId}-error`} className={styles.inlineError} role="alert">
            {urlError}
          </p>
        )}
      </div>

      <div className={styles.field}>
        <label htmlFor={titleId} className={styles.label}>
          Название (необязательно)
        </label>
        <input
          id={titleId}
          className={styles.input}
          value={title}
          maxLength={200}
          placeholder="Если оставить пустым, возьмём название ролика"
          onChange={(event) => setTitle(event.target.value)}
          disabled={isLoading}
        />
      </div>

      {error && (
        <Notice tone="error" title="Не удалось добавить ссылку">
          {getErrorMessage(error)}
        </Notice>
      )}

      <div className={styles.submitRow}>
        <Button type="submit" icon={<Link2 />} loading={isLoading} disabled={!url.trim()}>
          Скачать и найти моменты
        </Button>
      </div>
    </form>
  );
}
