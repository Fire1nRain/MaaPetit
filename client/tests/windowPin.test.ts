import { describe, expect, it } from 'vitest';

import { normalizeWindowPinSettings } from '@/stores/appStore';
import { defaultWindowPinSettings } from '@/types/config';

describe('window pin settings', () => {
  it('starts unpinned and fully opaque', () => {
    // 置顶与透明度都不持久化，冷启动必须回到这个状态。
    expect(defaultWindowPinSettings.enabled).toBe(false);
    expect(defaultWindowPinSettings.opacity).toBe(100);
  });

  it('clamps opacity into 40-100', () => {
    expect(normalizeWindowPinSettings({ opacity: 5 }).opacity).toBe(40);
    expect(normalizeWindowPinSettings({ opacity: 400 }).opacity).toBe(100);
  });

  it('falls back to opaque for non-finite opacity', () => {
    expect(normalizeWindowPinSettings({ opacity: Number.NaN }).opacity).toBe(100);
    expect(normalizeWindowPinSettings({ opacity: Number.POSITIVE_INFINITY }).opacity).toBe(100);
  });

  it('rounds opacity to integers', () => {
    expect(normalizeWindowPinSettings({ opacity: 83.6 }).opacity).toBe(84);
  });

  it('drops unknown legacy fields instead of leaking them', () => {
    const normalized = normalizeWindowPinSettings({
      enabled: true,
      opacity: 70,
      clickThrough: true,
    } as Parameters<typeof normalizeWindowPinSettings>[0]);

    expect(normalized).toEqual({ enabled: true, opacity: 70 });
  });

  it('returns defaults for missing or invalid input', () => {
    expect(normalizeWindowPinSettings(undefined)).toEqual(defaultWindowPinSettings);
    expect(normalizeWindowPinSettings(null)).toEqual(defaultWindowPinSettings);
  });
});
