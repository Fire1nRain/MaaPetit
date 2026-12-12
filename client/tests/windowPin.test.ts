import { describe, expect, it } from 'vitest';

import { isAutomationActive, shouldPinClickThrough } from '@/hooks/useWindowPinSync';

describe('window pin helpers', () => {
  it('treats running resident assist as automation', () => {
    expect(isAutomationActive([], 'running')).toBe(true);
    expect(isAutomationActive([], 'starting')).toBe(true);
    expect(isAutomationActive([], 'stopping')).toBe(true);
  });

  it('treats a running instance as automation', () => {
    expect(isAutomationActive([{ isRunning: true }, { isRunning: false }], 'off')).toBe(true);
  });

  it('reports idle when nothing is running', () => {
    expect(isAutomationActive([{ isRunning: false }], 'off')).toBe(false);
    expect(isAutomationActive([], 'paused')).toBe(false);
  });

  it('only enables click-through when pinned, opted in, and automating', () => {
    const pin = { enabled: true, clickThrough: true };
    expect(shouldPinClickThrough(pin, true)).toBe(true);
    expect(shouldPinClickThrough(pin, false)).toBe(false);
    expect(shouldPinClickThrough({ enabled: false, clickThrough: true }, true)).toBe(false);
    expect(shouldPinClickThrough({ enabled: true, clickThrough: false }, true)).toBe(false);
  });
});
