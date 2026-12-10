import { describe, expect, it } from 'vitest';

import { validateVideoUrl } from './validateVideoUrl';

describe('validateVideoUrl', () => {
  it('пропускает ссылки http и https', () => {
    expect(validateVideoUrl('https://www.youtube.com/watch?v=abc')).toBeNull();
    expect(validateVideoUrl(' http://twitch.tv/videos/1 ')).toBeNull();
  });

  it('просит ссылку, если поле пустое', () => {
    expect(validateVideoUrl('  ')).toMatch(/Вставьте ссылку/);
  });

  it('отклоняет не ссылку и чужие схемы', () => {
    expect(validateVideoUrl('youtube')).toMatch(/не похоже на ссылку/);
    expect(validateVideoUrl('ftp://example.com/a.mp4')).toMatch(/http/);
  });
});
