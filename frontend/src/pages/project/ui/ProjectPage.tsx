import { ChevronLeft } from 'lucide-react';
import { useParams } from 'react-router';

import { useGetProjectQuery } from '@/entities/project';
import { useListVideosQuery, videoApi, isActiveStatus } from '@/entities/video';
import { AddVideoForm } from '@/features/add-video';
import { DeleteProjectButton } from '@/features/delete-project';
import { getErrorMessage } from '@/shared/api';
import { routes } from '@/shared/config';
import { ButtonLink, DemoApiNotice, Notice, PixelHeading } from '@/shared/ui';
import { SiteHeader } from '@/widgets/site-header';

import styles from './ProjectPage.module.css';
import { VideoRow } from './VideoRow';

const POLL_MS = 3000;

/** Проект-папка: добавление видео (ссылкой или файлом) и список видео со статусами. */
export function ProjectPage() {
  const { projectId = '' } = useParams();
  const listArg = { projectId };

  const {
    data: project,
    error: projectError,
    isLoading,
  } = useGetProjectQuery(projectId, {
    refetchOnMountOrArgChange: true,
  });

  // Опрашиваем список, только пока в нём есть видео, с которыми сервер ещё работает
  const cached = videoApi.endpoints.listVideos.useQueryState(listArg).data;
  const polling = cached?.items.some((video) => isActiveStatus(video.status));
  const {
    data: videos,
    error: videosError,
    isLoading: videosLoading,
  } = useListVideosQuery(listArg, {
    pollingInterval: polling ? POLL_MS : 0,
    skipPollingIfUnfocused: true,
    refetchOnMountOrArgChange: true,
  });

  if (projectError) {
    return (
      <Shell>
        <Notice
          tone="error"
          title="Не удалось открыть проект"
          action={
            <ButtonLink to={routes.projects} variant="secondary" size="sm">
              К проектам
            </ButtonLink>
          }
        >
          {getErrorMessage(projectError)}
        </Notice>
      </Shell>
    );
  }

  if (isLoading || !project) {
    return (
      <Shell>
        <p className={styles.muted} role="status">
          Открываем проект…
        </p>
      </Shell>
    );
  }

  return (
    <Shell>
      <div className={styles.head}>
        <ButtonLink
          to={routes.projects}
          variant="text"
          size="sm"
          icon={<ChevronLeft />}
          className={styles.back}
        >
          Все проекты
        </ButtonLink>
        <PixelHeading as="h1" size="md" className={styles.title}>
          {project.title}
        </PixelHeading>
        <div className={styles.actions}>
          <DeleteProjectButton
            key={project.id}
            projectId={project.id}
            redirectTo={routes.projects}
          />
        </div>
      </div>

      <DemoApiNotice />

      <section className={styles.section} aria-labelledby="add-title">
        <h2 id="add-title" className={styles.sectionTitle}>
          Добавить видео
        </h2>
        <AddVideoForm projectId={project.id} />
      </section>

      <section className={styles.section} aria-labelledby="videos-title">
        <h2 id="videos-title" className={styles.sectionTitle}>
          Видео в проекте
        </h2>

        {videosLoading && (
          <p className={styles.muted} role="status">
            Загружаем видео…
          </p>
        )}

        {videosError && !videos && (
          <Notice tone="error" title="Не удалось загрузить видео">
            {getErrorMessage(videosError)}
          </Notice>
        )}

        {videos && videos.total === 0 && (
          <p className={styles.empty}>
            В проекте пока нет видео. Вставьте ссылку на стрим или загрузите файл выше, и Бобби
            найдёт в записи лучшие моменты
          </p>
        )}

        {videos && videos.items.length > 0 && (
          <ul className={styles.list} aria-label="Видео проекта">
            {videos.items.map((video) => (
              <VideoRow key={video.id} video={video} />
            ))}
          </ul>
        )}
      </section>
    </Shell>
  );
}

function Shell({ children }: { children: React.ReactNode }) {
  return (
    <>
      <SiteHeader />
      <main className={styles.page}>{children}</main>
    </>
  );
}
