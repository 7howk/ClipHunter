import { useState } from 'react';

import { ImportVideoForm } from './ImportVideoForm';
import { UploadVideoForm } from './UploadVideoForm';

import styles from './AddVideoForm.module.css';

interface AddVideoFormProps {
  projectId: string;
  onAdded?: (videoId: string) => void;
}

type Mode = 'link' | 'file';

const MODES: { id: Mode; label: string }[] = [
  { id: 'link', label: 'Ссылка' },
  { id: 'file', label: 'Файл' },
];

/** Два способа добавить видео в проект: ссылка (по умолчанию) и файл с компьютера. */
export function AddVideoForm({ projectId, onAdded }: AddVideoFormProps) {
  const [mode, setMode] = useState<Mode>('link');

  return (
    <div className={styles.wrapper}>
      <div className={styles.modes} role="group" aria-label="Способ добавления видео">
        {MODES.map((item) => (
          <button
            key={item.id}
            type="button"
            className={styles.mode}
            aria-pressed={mode === item.id}
            onClick={() => setMode(item.id)}
          >
            {item.label}
          </button>
        ))}
      </div>
      {mode === 'link' ? (
        <ImportVideoForm projectId={projectId} onAdded={onAdded} />
      ) : (
        <UploadVideoForm projectId={projectId} onAdded={onAdded} />
      )}
    </div>
  );
}
