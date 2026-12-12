import { beforeEach, describe, expect, it } from 'vitest';

import { normalizeWindowPinSettings, useAppStore } from '@/stores/appStore';
import { DEFAULT_PIN_CLICK_THROUGH_OPACITY, defaultWindowPinSettings } from '@/types/config';

describe('window pin settings', () => {
  beforeEach(() => {
    useAppStore.setState({ windowPin: { ...defaultWindowPinSettings } });
  });

  it('starts unpinned, opaque, click-through on', () => {
    // 置顶与透明度不持久化，冷启动必须回到这个状态；穿透是持久化偏好，默认开启。
    expect(defaultWindowPinSettings.enabled).toBe(false);
    expect(defaultWindowPinSettings.opacity).toBe(100);
    expect(defaultWindowPinSettings.clickThrough).toBe(true);
    expect(defaultWindowPinSettings.opacityCustomized).toBe(false);
  });

  it('uses 80% as the automatic opacity once click-through kicks in', () => {
    expect(DEFAULT_PIN_CLICK_THROUGH_OPACITY).toBe(80);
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

  it('keeps the persisted click-through preference', () => {
    expect(normalizeWindowPinSettings({ clickThrough: false }).clickThrough).toBe(false);
    expect(normalizeWindowPinSettings({ clickThrough: true }).clickThrough).toBe(true);
    // 缺省时回到默认开启，而不是被 Boolean(undefined) 判成关闭
    expect(normalizeWindowPinSettings({}).clickThrough).toBe(true);
  });

  it('returns defaults for missing or invalid input', () => {
    expect(normalizeWindowPinSettings(undefined)).toEqual(defaultWindowPinSettings);
    expect(normalizeWindowPinSettings(null)).toEqual(defaultWindowPinSettings);
  });

  it('marks opacity as user-customized only when the slider moves it', () => {
    const { setWindowPin } = useAppStore.getState();

    setWindowPin({ opacity: 65 });
    expect(useAppStore.getState().windowPin.opacityCustomized).toBe(true);

    // 自动套用默认值时会显式带 opacityCustomized，不能把自己标成“手动设置过”
    useAppStore.setState({ windowPin: { ...defaultWindowPinSettings } });
    setWindowPin({ opacity: 80, opacityCustomized: false });
    expect(useAppStore.getState().windowPin.opacityCustomized).toBe(false);
  });
});
