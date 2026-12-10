const pad = (value: number) => String(value).padStart(2, '0');

/** 75 → «1:15», 3725 → «1:02:05». Секунды отбрасываются до целых. */
export function formatTimecode(totalSeconds: number): string {
  const safe = Math.max(0, Math.floor(totalSeconds));
  const hours = Math.floor(safe / 3600);
  const minutes = Math.floor((safe % 3600) / 60);
  const seconds = safe % 60;
  return hours > 0 ? `${hours}:${pad(minutes)}:${pad(seconds)}` : `${minutes}:${pad(seconds)}`;
}

/** Длина фрагмента для подписи: «38 с», «1 мин 12 с». */
export function formatSpan(seconds: number): string {
  const safe = Math.max(0, Math.round(seconds));
  if (safe < 60) return `${safe} с`;
  const minutes = Math.floor(safe / 60);
  const rest = safe % 60;
  return rest ? `${minutes} мин ${rest} с` : `${minutes} мин`;
}

const UNITS = ['Б', 'КБ', 'МБ', 'ГБ'] as const;

export function formatBytes(bytes: number): string {
  let value = Math.max(0, bytes);
  let unit = 0;
  while (value >= 1024 && unit < UNITS.length - 1) {
    value /= 1024;
    unit += 1;
  }
  const digits = value >= 100 || unit === 0 ? 0 : 1;
  return `${value.toFixed(digits).replace('.', ',')} ${UNITS[unit]}`;
}

/** Русское склонение: plural(3, ['клип', 'клипа', 'клипов']) → «клипа». */
export function plural(count: number, forms: readonly [string, string, string]): string {
  const mod10 = count % 10;
  const mod100 = count % 100;
  if (mod10 === 1 && mod100 !== 11) return forms[0];
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return forms[1];
  return forms[2];
}

/** Лимит размера для подписи: 20480 → «20 ГБ», 500 → «500 МБ». */
export function formatSizeLimitMb(megabytes: number): string {
  if (megabytes < 1024) return `${megabytes} МБ`;
  const gigabytes = Math.round((megabytes / 1024) * 10) / 10;
  return `${String(gigabytes).replace('.', ',')} ГБ`;
}

/** Лимит длительности для подписи: 43200 → «12 часов», 1800 → «30 минут». */
export function formatDurationLimit(seconds: number): string {
  if (seconds >= 3600) {
    const hours = Math.round((seconds / 3600) * 10) / 10;
    return `${String(hours).replace('.', ',')} ${plural(Math.floor(hours), ['час', 'часа', 'часов'])}`;
  }
  const minutes = Math.max(1, Math.round(seconds / 60));
  return `${minutes} ${plural(minutes, ['минута', 'минуты', 'минут'])}`;
}
