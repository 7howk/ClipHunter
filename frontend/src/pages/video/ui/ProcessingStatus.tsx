import { Check } from 'lucide-react';

import { DOWNLOAD_STEP, PIPELINE_STEPS, getPipelineStepIndex } from '@/entities/video';
import type { VideoStage, VideoStatus } from '@/shared/api';
import { Mascot } from '@/shared/ui';

import styles from './ProcessingStatus.module.css';

interface ProcessingStatusProps {
  status: VideoStatus;
  stage?: VideoStage;
}

/** Пока идёт обработка: Бобби «работает», а рядом — этапы pipeline. */
export function ProcessingStatus({ status, stage }: ProcessingStatusProps) {
  const current = getPipelineStepIndex(status, stage);
  // Пока worker не взял задачу, backend не присылает этап
  const queued = !stage;
  const importing = status === 'importing';
  const steps = importing
    ? [DOWNLOAD_STEP, ...PIPELINE_STEPS.slice(1, -1)]
    : PIPELINE_STEPS.slice(0, -1);

  return (
    <section className={styles.panel} aria-labelledby="processing-title">
      <div className={styles.mascot}>
        <Mascot anchorX={0.5} backdrop={false} label="Бобби обрабатывает запись" />
      </div>
      <div className={styles.body}>
        <h2 id="processing-title" className={styles.title}>
          {importing
            ? 'Бобби скачивает видео'
            : queued
              ? 'Запись в очереди'
              : 'Бобби смотрит запись'}
        </h2>
        <p className={styles.hint}>
          Страницу можно не обновлять: статус проверяется сам. Длинный стрим скачивается и
          обрабатывается долго, поэтому можно закрыть вкладку и вернуться позже.
        </p>
        <ol className={styles.steps} aria-live="polite">
          {steps.map((step, index) => {
            const state =
              index < current ? 'done' : index === current && !queued ? 'current' : 'next';
            return (
              <li key={step.id} className={styles.step} data-state={state}>
                <span className={styles.marker} aria-hidden="true">
                  {state === 'done' && <Check />}
                </span>
                <span className={styles.label}>
                  {step.label}
                  {state === 'current' && <span className="visually-hidden">, сейчас</span>}
                </span>
                <span className={styles.stepHint}>{step.hint}</span>
              </li>
            );
          })}
        </ol>
      </div>
    </section>
  );
}
