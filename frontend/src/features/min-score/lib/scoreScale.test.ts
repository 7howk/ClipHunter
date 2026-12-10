import { describe, expect, it } from 'vitest';

import { describeScore, parseScore } from './scoreScale';

describe('describeScore', () => {
  it.each([
    [0, 'обычная реплика'],
    [39, 'обычная реплика'],
    [40, 'требует контекста'],
    [59, 'требует контекста'],
    [60, 'интересный момент'],
    [79, 'интересный момент'],
    [80, 'сильный момент'],
    [100, 'сильный момент'],
  ])('оценка %i — %s', (score, label) => {
    expect(describeScore(score)).toBe(label);
  });
});

describe('parseScore', () => {
  it('округляет и ограничивает диапазоном', () => {
    expect(parseScore('55.6')).toBe(56);
    expect(parseScore('-5')).toBe(0);
    expect(parseScore('250')).toBe(100);
  });

  it('не принимает пустое и нечисловое', () => {
    expect(parseScore('')).toBeNull();
    expect(parseScore('abc')).toBeNull();
  });
});
