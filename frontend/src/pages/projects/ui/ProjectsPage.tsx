import { ChevronLeft, ChevronRight, FolderPlus } from 'lucide-react';
import { useState } from 'react';

import { projectApi, useListProjectsQuery } from '@/entities/project';
import { getErrorMessage } from '@/shared/api';
import { Button, DemoApiNotice, Notice, PixelHeading } from '@/shared/ui';
import { SiteHeader } from '@/widgets/site-header';

import { CreateProjectForm } from './CreateProjectForm';
import { ProjectRow } from './ProjectRow';

import styles from './ProjectsPage.module.css';

const PAGE_SIZE = 10;

/** Личный кабинет: проекты-папки пользователя, в каждой — свои видео. */
export function ProjectsPage() {
  const [page, setPage] = useState(0);
  const query = { limit: PAGE_SIZE, offset: page * PAGE_SIZE };
  const { data, error, isLoading, refetch } = useListProjectsQuery(query, {
    refetchOnMountOrArgChange: true,
  });
  // Для сброса страницы после удаления последней записи читаем из кеша
  const cached = projectApi.endpoints.listProjects.useQueryState(query).data;

  const pages = cached ? Math.max(1, Math.ceil(cached.total / PAGE_SIZE)) : 1;
  if (cached && page >= pages) setPage(pages - 1);

  return (
    <>
      <SiteHeader />
      <main className={styles.page}>
        <div className={styles.head}>
          <PixelHeading as="h1" size="lg">
            Мои проекты
          </PixelHeading>
          <p className={styles.lead}>
            Проект — это папка. Заведите по одному на игру, канал или серию стримов и добавляйте в
            него сколько угодно видео: у каждого будет свой анализ, моменты и клипы.
          </p>
        </div>

        <DemoApiNotice />

        <CreateProjectForm onCreated={() => setPage(0)} />

        {isLoading && (
          <p className={styles.muted} role="status">
            Загружаем проекты…
          </p>
        )}

        {error && !data && (
          <Notice
            tone="error"
            title="Не удалось загрузить проекты"
            action={
              <Button variant="secondary" size="sm" onClick={() => void refetch()}>
                Повторить
              </Button>
            }
          >
            {getErrorMessage(error)}
          </Notice>
        )}

        {data && data.total === 0 && (
          <section className={styles.empty} aria-labelledby="projects-empty">
            <FolderPlus className={styles.emptyIcon} aria-hidden="true" />
            <h2 id="projects-empty" className={styles.emptyTitle}>
              Проектов пока нет
            </h2>
            <p className={styles.muted}>
              Назовите первый проект выше, а потом добавьте в него видео по ссылке или файлом
            </p>
          </section>
        )}

        {data && data.items.length > 0 && (
          <ul className={styles.list} aria-label="Проекты">
            {data.items.map((project) => (
              <ProjectRow key={project.id} project={project} />
            ))}
          </ul>
        )}

        {pages > 1 && (
          <nav className={styles.pager} aria-label="Страницы списка проектов">
            <Button
              variant="text"
              size="sm"
              icon={<ChevronLeft />}
              onClick={() => setPage(page - 1)}
              disabled={page === 0}
            >
              Новее
            </Button>
            <span className={styles.muted}>
              {page + 1} из {pages}
            </span>
            <Button
              variant="text"
              size="sm"
              icon={<ChevronRight />}
              iconPosition="end"
              onClick={() => setPage(page + 1)}
              disabled={page >= pages - 1}
            >
              Старше
            </Button>
          </nav>
        )}
      </main>
    </>
  );
}
