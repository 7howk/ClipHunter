export const MIN_SCORE_LIMITS = { min: 0, max: 100 } as const;

/** Шкала оценки, по которой LLM оценивает моменты. */
export const SCORE_SCALE = [
  { from: 0, to: 39, label: 'обычная реплика' },
  { from: 40, to: 59, label: 'требует контекста' },
  { from: 60, to: 79, label: 'интересный момент' },
  { from: 80, to: 100, label: 'сильный момент' },
] as const;

/** Подпись диапазона, в который попадает оценка. */
export function describeScore(score: number): string {
  const band = SCORE_SCALE.find((item) => score >= item.from && score <= item.to);
  return band?.label ?? SCORE_SCALE[0].label;
}

/** Приводит ввод к целому 0..100; пустую и нечисловую строку считает отсутствием значения. */
export function parseScore(raw: string): number | null {
  if (raw.trim() === '') return null;
  const value = Number(raw);
  if (!Number.isFinite(value)) return null;
  return Math.min(MIN_SCORE_LIMITS.max, Math.max(MIN_SCORE_LIMITS.min, Math.round(value)));
}
