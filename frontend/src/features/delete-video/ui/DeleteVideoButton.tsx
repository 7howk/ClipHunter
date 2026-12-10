import { Trash2 } from 'lucide-react';
import { useState } from 'react';
import { useNavigate } from 'react-router';

import { useDeleteVideoMutation } from '@/entities/video';
import { getErrorMessage } from '@/shared/api';
import { Button, Notice } from '@/shared/ui';

import styles from './DeleteVideoButton.module.css';

interface DeleteVideoButtonProps {
  videoId: string;
  projectId: string;
  /** Куда уйти после удаления. Без адреса остаёмся на месте: удаляем прямо из списка. */
  redirectTo?: string;
}

/** Удаление видео в два шага: backend стирает файл, моменты и клипы без возможности вернуть. */
export function DeleteVideoButton({ videoId, projectId, redirectTo }: DeleteVideoButtonProps) {
  const navigate = useNavigate();
  const [deleteVideo, { isLoading, error, reset }] = useDeleteVideoMutation();
  const [confirming, setConfirming] = useState(false);

  const onConfirm = async () => {
    const result = await deleteVideo({ videoId, projectId });
    // 404: видео уже удалили, например в другой вкладке — результат тот же
    const gone = result.error && 'status' in result.error && result.error.status === 404;
    if ((!result.error || gone) && redirectTo) void navigate(redirectTo);
  };

  if (!confirming) {
    return (
      <Button variant="text" size="sm" icon={<Trash2 />} onClick={() => setConfirming(true)}>
        Удалить видео
      </Button>
    );
  }

  return (
    <div className={styles.confirm} role="group" aria-label="Подтверждение удаления видео">
      <p className={styles.question}>Удалить видео с моментами и клипами? Вернуть не получится</p>
      <Button size="sm" onClick={() => void onConfirm()} loading={isLoading} autoFocus>
        Удалить
      </Button>
      <Button
        variant="secondary"
        size="sm"
        disabled={isLoading}
        onClick={() => {
          reset();
          setConfirming(false);
        }}
      >
        Отмена
      </Button>
      {error && (
        <div className={styles.error}>
          <Notice tone="error" title="Не удалось удалить видео">
            {getErrorMessage(error)}
          </Notice>
        </div>
      )}
    </div>
  );
}
