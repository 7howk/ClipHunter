import { ChevronLeft } from 'lucide-react';
import { useEffect, type ReactNode } from 'react';
import { useParams } from 'react-router';

import { useGetVideoHighlightsQuery } from '@/entities/highlight';
import {
  isActiveStatus,
  isFinalStatus,
  useGetVideoQuery,
  useGetVideoStatusQuery,
  videoApi,
} from '@/entities/video';
import { DeleteVideoButton } from '@/features/delete-video';
import { getErrorMessage } from '@/shared/api';
import { routes } from '@/shared/config';
import { formatBytes, formatTimecode } from '@/shared/lib';
import { ButtonLink, DemoApiNotice, Notice, PixelHeading } from '@/shared/ui';
import { SiteHeader } from '@/widgets/site-header';

import { HighlightsWorkspace } from './HighlightsWorkspace';
import { ProcessingStatus } from './ProcessingStatus';
import { StartProcessing } from './StartProcessing';

import styles from './VideoPage.module.css';

const POLL_MS = 1500;

export function VideoPage() {
  const { videoId = '' } = useParams();

  // Статус читаем из кеша до подписки: опрашиваем, только пока сервер работает над видео
  const cachedStatus = videoApi.endpoints.getVideoStatus.useQueryState(videoId).data;
  const stopPolling = cachedStatus ? !isActiveStatus(cachedStatus.status) : false;
  const { data: status, error: statusError } = useGetVideoStatusQuery(videoId, {
    pollingInterval: stopPolling ? 0 : POLL_MS,
    skipPollingIfUnfocused: true,
    // Видео могли удалить, пока оно лежало в кеше
    refetchOnMountOrArgChange: true,
  });
  const final = status ? isFinalStatus(status.status) : false;

  const {
    data: video,
    error: videoError,
    isLoading,
    refetch: refetchVideo,
  } = useGetVideoQuery(videoId, { refetchOnMountOrArgChange: true });

  // Когда работа закончилась, у видео обновляются статус и метаданные (длительность, размер)
  useEffect(() => {
    if (final) void refetchVideo();
  }, [final, refetchVideo]);
  const completed = status?.status === 'completed';
  const {
    data: highlights,
    error: highlightsError,
    isLoading: highlightsLoading,
  } = useGetVideoHighlightsQuery(videoId, { skip: !completed });

  const error = videoError ?? statusError;

  // Разовый сбой опроса не прячет уже открытое видео, а удалённое — прячет
  const gone = error && 'status' in error && error.status === 404;

  if (error && (gone || !video || !status)) {
    return (
      <Shell>
        <Notice
          tone="error"
          title="Не удалось открыть видео"
          action={
            <ButtonLink to={routes.projects} variant="secondary" size="sm">
              К проектам
            </ButtonLink>
          }
        >
          {getErrorMessage(error)}
        </Notice>
      </Shell>
    );
  }

  if (isLoading || !video || !status) {
    return (
      <Shell>
        <p className={styles.loading} role="status">
          Открываем видео…
        </p>
      </Shell>
    );
  }

  const projectLink = routes.project(video.project_id);

  return (
    <Shell>
      <div className={styles.head}>
        <ButtonLink
          to={projectLink}
          variant="text"
          size="sm"
          icon={<ChevronLeft />}
          className={styles.back}
        >
          Назад к проекту
        </ButtonLink>
        <PixelHeading as="h1" size="md" className={styles.title}>
          {video.title}
        </PixelHeading>
        <p className={styles.meta}>
          {[
            video.source_url,
            video.original_filename,
            video.file_size !== null && formatBytes(video.file_size),
            video.duration !== null && formatTimecode(video.duration),
          ]
            .filter(Boolean)
            .join(', ')}
        </p>
        <div className={styles.actions}>
          <DeleteVideoButton
            key={video.id}
            videoId={video.id}
            projectId={video.project_id}
            redirectTo={projectLink}
          />
        </div>
      </div>

      <DemoApiNotice />

      {error && (
        <Notice tone="error" title="Не получается обновить статус">
          {getErrorMessage(error)}
        </Notice>
      )}

      {status.status === 'created' && (
        <Notice
          title="В это видео ещё не загружен файл"
          action={
            <ButtonLink to={projectLink} variant="secondary" size="sm">
              К проекту
            </ButtonLink>
          }
        >
          Удалите видео и добавьте запись заново: ссылкой или файлом
        </Notice>
      )}

      {status.status === 'importing' && (
        <ProcessingStatus status={status.status} stage={status.stage} />
      )}

      {status.status === 'import_failed' && (
        <Notice
          tone="error"
          title="Не удалось скачать видео"
          action={
            <ButtonLink to={projectLink} variant="secondary" size="sm">
              Добавить другую ссылку
            </ButtonLink>
          }
        >
          {status.error ??
            'Сервер не смог скачать запись. Проверьте, что ролик открыт для всех, и добавьте ссылку снова'}
        </Notice>
      )}

      {status.status === 'uploaded' && <StartProcessing videoId={video.id} />}

      {status.status === 'processing' && (
        <ProcessingStatus status={status.status} stage={status.stage} />
      )}

      {status.status === 'failed' && (
        <StartProcessing
          videoId={video.id}
          failure={status.error ?? 'Сервер не смог обработать запись'}
        />
      )}

      {status.status === 'no_highlights' && <EmptyResult projectLink={projectLink} />}

      {completed && highlightsLoading && (
        <p className={styles.loading} role="status">
          Загружаем моменты…
        </p>
      )}

      {completed && highlightsError && (
        <Notice tone="error" title="Не удалось получить моменты">
          {getErrorMessage(highlightsError)}
        </Notice>
      )}

      {completed &&
        highlights &&
        (highlights.items.length > 0 ? (
          <HighlightsWorkspace
            video={video}
            highlights={highlights.items}
            minScore={highlights.min_score}
          />
        ) : (
          <EmptyResult projectLink={projectLink} />
        ))}
    </Shell>
  );
}

function Shell({ children }: { children: ReactNode }) {
  return (
    <>
      <SiteHeader />
      <main className={styles.page}>{children}</main>
    </>
  );
}

function EmptyResult({ projectLink }: { projectLink: string }) {
  return (
    <section className={styles.empty} aria-labelledby="empty-title">
      <PixelHeading id="empty-title" size="lg">
        Пусто
      </PixelHeading>
      <p className={styles.emptyText}>
        В этой записи не нашлось моментов выше порога интересности. Мы не придумываем хайлайты ради
        списка. Моменты ищутся по речи, поэтому попробуйте запись подлиннее и с живыми репликами.
      </p>
      <ButtonLink to={projectLink}>Добавить другую запись</ButtonLink>
    </section>
  );
}
