import { useId, useState } from 'react';

import { describeScore, MIN_SCORE_LIMITS, parseScore, SCORE_SCALE } from '../lib/scoreScale';

import styles from './MinScoreControl.module.css';

interface MinScoreControlProps {
  value: number;
  onChange: (value: number) => void;
  label?: string;
  /** Компактный вид без шкалы: для панели над списком моментов. */
  compact?: boolean;
  disabled?: boolean;
}

/** Ползунок и числовое поле порога 0..100 с подписью шкалы оценки. */
export function MinScoreControl({
  value,
  onChange,
  label = 'Порог интересности',
  compact = false,
  disabled = false,
}: MinScoreControlProps) {
  const id = useId();
  // Пока поле пустое или не дописано, показываем ввод как есть
  const [draft, setDraft] = useState<string | null>(null);

  return (
    <div className={styles.control} data-compact={compact || undefined}>
      <div className={styles.row}>
        <label htmlFor={`${id}-number`} className={styles.label}>
          {label}
        </label>
        <input
          id={`${id}-number`}
          className={styles.number}
          type="number"
          inputMode="numeric"
          min={MIN_SCORE_LIMITS.min}
          max={MIN_SCORE_LIMITS.max}
          step={1}
          value={draft ?? value}
          disabled={disabled}
          onChange={(event) => {
            setDraft(event.target.value);
            const parsed = parseScore(event.target.value);
            if (parsed !== null) onChange(parsed);
          }}
          onBlur={() => setDraft(null)}
        />
        <input
          className={styles.range}
          type="range"
          aria-label={`${label}, ползунок`}
          aria-valuetext={`${value}, ${describeScore(value)}`}
          min={MIN_SCORE_LIMITS.min}
          max={MIN_SCORE_LIMITS.max}
          step={1}
          value={value}
          disabled={disabled}
          onChange={(event) => {
            setDraft(null);
            onChange(Number(event.target.value));
          }}
        />
        <span className={styles.band}>{describeScore(value)}</span>
      </div>
      {!compact && (
        <ul className={styles.scale} aria-label="Шкала оценки">
          {SCORE_SCALE.map((item) => (
            <li key={item.from} data-active={(value >= item.from && value <= item.to) || undefined}>
              <span className={styles.scaleRange}>
                {item.from}–{item.to}
              </span>{' '}
              {item.label}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
