/** Только http(s): остальное backend всё равно отклонит, а здесь ошибка видна сразу. */
export function validateVideoUrl(value: string): string | null {
  const trimmed = value.trim();
  if (!trimmed) return 'Вставьте ссылку на видео';
  try {
    const { protocol } = new URL(trimmed);
    if (protocol !== 'http:' && protocol !== 'https:') {
      return 'Ссылка должна начинаться с http:// или https://';
    }
  } catch {
    return 'Это не похоже на ссылку. Скопируйте адрес видео из браузера целиком';
  }
  return null;
}
