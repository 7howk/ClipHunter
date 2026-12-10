import { Plus } from 'lucide-react';
import { useId, useState, type FormEvent } from 'react';

import { useCreateProjectMutation } from '@/entities/project';
import { getErrorMessage } from '@/shared/api';
import { Button, Notice } from '@/shared/ui';

import styles from './ProjectsPage.module.css';

export function CreateProjectForm({ onCreated }: { onCreated?: () => void }) {
  const inputId = useId();
  const [createProject, { isLoading, error, reset }] = useCreateProjectMutation();
  const [title, setTitle] = useState('');

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault();
    const trimmed = title.trim();
    if (!trimmed || isLoading) return;
    const result = await createProject({ title: trimmed });
    if (!result.error) {
      setTitle('');
      onCreated?.();
    }
  };

  return (
    <form className={styles.create} onSubmit={(event) => void onSubmit(event)} noValidate>
      <div className={styles.createField}>
        <label htmlFor={inputId} className={styles.label}>
          Новый проект
        </label>
        <input
          id={inputId}
          className={styles.input}
          value={title}
          maxLength={200}
          placeholder="Например, стримы по Dota 2"
          onChange={(event) => {
            setTitle(event.target.value);
            if (error) reset();
          }}
          disabled={isLoading}
        />
      </div>
      <Button type="submit" icon={<Plus />} loading={isLoading} disabled={!title.trim()}>
        Создать проект
      </Button>
      {error && (
        <div className={styles.createError}>
          <Notice tone="error" title="Не удалось создать проект">
            {getErrorMessage(error)}
          </Notice>
        </div>
      )}
    </form>
  );
}
