import { useUpdateSettingsMutation } from '@/entities/user';
import { MinScoreControl } from '@/features/min-score';
import { getErrorMessage } from '@/shared/api';
import { Button } from '@/shared/ui';

import styles from './ThresholdBar.module.css';

interface ThresholdBarProps {
  value: number;
  /** Порог по умолчанию из настроек; пока не загружен — undefined. */
  saved: number | undefined;
  onChange: (value: number) => void;
}

/** Порог над списком моментов: меняет выдачу сразу, в настройки попадает только по кнопке. */
export function ThresholdBar({ value, saved, onChange }: ThresholdBarProps) {
  const [update, { isLoading, error }] = useUpdateSettingsMutation();

  return (
    <section className={styles.bar} aria-label="Порог интересности">
      <MinScoreControl value={value} onChange={onChange} compact />
      <Button
        variant="secondary"
        size="sm"
        loading={isLoading}
        disabled={saved === undefined || saved === value}
        onClick={() => void update({ min_score: value })}
      >
        Сделать порогом по умолчанию
      </Button>
      {error && (
        <p className={styles.error} role="alert">
          Не удалось сохранить порог. {getErrorMessage(error)}
        </p>
      )}
    </section>
  );
}
