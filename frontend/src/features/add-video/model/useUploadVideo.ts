import { useCallback, useState } from 'react';
import { useDispatch } from 'react-redux';

import {
  previewAttached,
  useCreateVideoMutation,
  useDeleteVideoMutation,
  useStartProcessingMutation,
  useUploadVideoMutation,
} from '@/entities/video';
import { getErrorMessage } from '@/shared/api';

export type UploadStage = 'idle' | 'creating' | 'uploading' | 'starting' | 'error';

export const UPLOAD_STAGE_LABELS: Record<Exclude<UploadStage, 'idle' | 'error'>, string> = {
  creating: 'Создаём видео',
  uploading: 'Загружаем файл',
  starting: 'Запускаем обработку',
};

/**
 * Backend точно не принял файл. При обрыве связи, 5xx и конфликте видео могло
 * сохраниться, поэтому такую запись не трогаем.
 */
function isRejected(error: unknown): boolean {
  const { status, originalStatus } = error as { status?: unknown; originalStatus?: unknown };
  const code = status === 'PARSING_ERROR' ? originalStatus : status;
  return typeof code === 'number' && code >= 400 && code < 500 && code !== 409;
}

/**
 * Сценарий загрузки файла: создать видео в проекте → загрузить файл → запустить обработку.
 * Возвращает id видео, чтобы страница могла показать его в списке.
 */
export function useUploadVideo(projectId: string) {
  const dispatch = useDispatch();
  const [createVideo] = useCreateVideoMutation();
  const [uploadVideo] = useUploadVideoMutation();
  const [deleteVideo] = useDeleteVideoMutation();
  const [startProcessing] = useStartProcessingMutation();
  const [stage, setStage] = useState<UploadStage>('idle');
  const [error, setError] = useState<string | null>(null);

  const run = useCallback(
    async ({ file, title }: { file: File; title: string }): Promise<string | null> => {
      setError(null);
      try {
        setStage('creating');
        const video = await createVideo({ projectId, title }).unwrap();

        setStage('uploading');
        try {
          await uploadVideo({ videoId: video.id, file }).unwrap();
        } catch (caught) {
          // Отклонённый файл оставил бы в проекте пустое видео
          if (isRejected(caught)) void deleteVideo({ videoId: video.id, projectId });
          throw caught;
        }
        dispatch(previewAttached({ videoId: video.id, url: URL.createObjectURL(file) }));

        // Видео уже сохранено. Если запуск обработки не удался, страница видео
        // покажет это и предложит повторить, поэтому считаем загрузку успешной
        setStage('starting');
        await startProcessing(video.id)
          .unwrap()
          .catch(() => undefined);

        setStage('idle');
        return video.id;
      } catch (caught) {
        setStage('error');
        setError(getErrorMessage(caught as Parameters<typeof getErrorMessage>[0]));
        return null;
      }
    },
    [createVideo, uploadVideo, deleteVideo, startProcessing, dispatch, projectId],
  );

  return { run, stage, error, busy: stage !== 'idle' && stage !== 'error' };
}
