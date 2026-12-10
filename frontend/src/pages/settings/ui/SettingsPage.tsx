import { useState } from 'react';

import { useGetSettingsQuery, useUpdateSettingsMutation } from '@/entities/user';
import { ChangePasswordForm } from '@/features/change-password';
import { MinScoreControl } from '@/features/min-score';
import { getErrorMessage } from '@/shared/api';
import { Button, DemoApiNotice, Notice, PixelHeading } from '@/shared/ui';
import { SiteHeader } from '@/widgets/site-header';

import styles from './SettingsPage.module.css';

export function SettingsPage() {
  return (
    <>
      <SiteHeader />
      <main className={styles.page}>
        <div className={styles.head}>
          <PixelHeading as="h1" size="lg">
            Настройки
          </PixelHeading>
          <p className={styles.lead}>
            Порог интересности и пароль аккаунта. Порог действует на всех ваших видео.
          </p>
        </div>
        <DemoApiNotice />
        <ScoreSection />
        <section className={styles.section} aria-labelledby="password-title">
          <h2 id="password-title" className={styles.title}>
            Смена пароля
          </h2>
          <ChangePasswordForm />
        </section>
      </main>
    </>
  );
}

function ScoreSection() {
  const { data: settings, error: loadError, isLoading, refetch } = useGetSettingsQuery();
  const [update, { isLoading: saving, error: saveError, isSuccess, reset }] =
    useUpdateSettingsMutation();
  // null — пользователь ещё не трогал порог, показываем сохранённый
  const [draft, setDraft] = useState<number | null>(null);

  const saved = settings?.min_score;
  const value = draft ?? saved;
  const changed = draft !== null && draft !== saved;

  return (
    <section className={styles.section} aria-labelledby="score-title">
      <h2 id="score-title" className={styles.title}>
        Порог интересности
      </h2>
      <p className={styles.text}>
        Моменты с оценкой ниже порога не попадают в список. Слабые моменты не пропадают: понизьте
        порог, и они появятся без повторной обработки.
      </p>

      {isLoading && (
        <p className={styles.muted} role="status">
          Загружаем настройки…
        </p>
      )}
      {loadError && (
        <Notice
          tone="error"
          title="Не удалось загрузить настройки"
          action={
            <Button variant="secondary" size="sm" onClick={() => void refetch()}>
              Повторить
            </Button>
          }
        >
          {getErrorMessage(loadError)}
        </Notice>
      )}

      {value !== undefined && (
        <form
          className={styles.form}
          onSubmit={(event) => {
            event.preventDefault();
            if (draft === null || saving) return;
            void update({ min_score: draft }).then((result) => {
              if (!result.error) setDraft(null);
            });
          }}
        >
          <MinScoreControl
            value={value}
            disabled={saving}
            onChange={(next) => {
              setDraft(next);
              if (saveError || isSuccess) reset();
            }}
          />
          {saveError && (
            <Notice tone="error" title="Не удалось сохранить порог">
              {getErrorMessage(saveError)}
            </Notice>
          )}
          {isSuccess && !changed && <Notice title="Порог сохранён" />}
          <div>
            <Button type="submit" loading={saving} disabled={!changed}>
              Сохранить
            </Button>
          </div>
        </form>
      )}
    </section>
  );
}
