import { Pencil } from 'lucide-react';
import { useId, useState, type FormEvent } from 'react';
import { Link } from 'react-router';

import { useRenameProjectMutation } from '@/entities/project';
import { DeleteProjectButton } from '@/features/delete-project';
import { getErrorMessage, type ProjectDto } from '@/shared/api';
import { routes } from '@/shared/config';
import { Button, Notice } from '@/shared/ui';

import styles from './ProjectsPage.module.css';

const dateFormat = new Intl.DateTimeFormat('ru-RU', {
  day: 'numeric',
  month: 'short',
  year: 'numeric',
});

export function ProjectRow({ project }: { project: ProjectDto }) {
  const inputId = useId();
  const [renameProject, { isLoading, error, reset }] = useRenameProjectMutation();
  const [editing, setEditing] = useState(false);
  const [title, setTitle] = useState(project.title);

  const stopEditing = () => {
    reset();
    setEditing(false);
  };

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault();
    const trimmed = title.trim();
    if (!trimmed || isLoading) return;
    if (trimmed === project.title) return stopEditing();
    const result = await renameProject({ projectId: project.id, title: trimmed });
    if (!result.error) setEditing(false);
  };

  return (
    <li className={styles.row}>
      {editing ? (
        <form className={styles.rename} onSubmit={(event) => void onSubmit(event)} noValidate>
          <label htmlFor={inputId} className="visually-hidden">
            Новое название проекта
          </label>
          <input
            id={inputId}
            className={styles.input}
            value={title}
            maxLength={200}
            onChange={(event) => setTitle(event.target.value)}
            disabled={isLoading}
            autoFocus
          />
          <Button type="submit" size="sm" loading={isLoading} disabled={!title.trim()}>
            Сохранить
          </Button>
          <Button variant="secondary" size="sm" onClick={stopEditing} disabled={isLoading}>
            Отмена
          </Button>
          {error && (
            <div className={styles.rowError}>
              <Notice tone="error" title="Не удалось переименовать проект">
                {getErrorMessage(error)}
              </Notice>
            </div>
          )}
        </form>
      ) : (
        <>
          <Link to={routes.project(project.id)} className={styles.link}>
            <span className={styles.name}>{project.title}</span>
            <span className={styles.meta}>
              {project.video_count} видео
              {', создан '}
              {dateFormat.format(new Date(project.created_at))}
            </span>
          </Link>
          <div className={styles.actions}>
            <Button
              variant="text"
              size="sm"
              icon={<Pencil />}
              onClick={() => {
                setTitle(project.title);
                setEditing(true);
              }}
            >
              Переименовать
            </Button>
            <DeleteProjectButton projectId={project.id} />
          </div>
        </>
      )}
    </li>
  );
}
