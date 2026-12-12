import { useEffect, useMemo } from 'react';
import { invoke } from '@tauri-apps/api/core';
import { useShallow } from 'zustand/react/shallow';

import { useExplorationStore } from '@/services/explorationService';
import { useAppStore } from '@/stores/appStore';
import type { WindowPinSettings } from '@/types/config';
import type { Instance } from '@/types/interface';
import { isTauri } from '@/utils/paths';
import { loggers } from '@/utils/logger';

type AssistStatus = ReturnType<typeof useExplorationStore.getState>['status'];

/**
 * 判断当前是否有自动化在跑（实例任务或常驻辅助）。
 *
 * 只有自动化在跑的时候才启用鼠标穿透：游戏窗口化全屏时，置顶的主窗口如果压住
 * 点击坐标，借用的系统光标就会点到主窗口上而不是游戏里。手动玩的时候保持可交互，
 * 避免用户莫名其妙点不动界面。
 */
export function isAutomationActive(
  instances: ReadonlyArray<Pick<Instance, 'isRunning'>>,
  assistStatus: AssistStatus,
): boolean {
  if (assistStatus === 'running' || assistStatus === 'starting' || assistStatus === 'stopping') {
    return true;
  }
  return instances.some((instance) => instance.isRunning);
}

/** 计算真正下发给 Rust 的穿透开关：未置顶或用户关掉该选项时一律不穿透。 */
export function shouldPinClickThrough(
  pin: Pick<WindowPinSettings, 'enabled' | 'clickThrough'>,
  automationActive: boolean,
): boolean {
  return pin.enabled && pin.clickThrough && automationActive;
}

/**
 * 在桌面端主窗口中同步主窗口置顶状态、置顶态透明度与自动化期间的鼠标穿透。
 */
export function useWindowPinSync(ready: boolean) {
  const { windowPin, instances } = useAppStore(
    useShallow((state) => ({
      windowPin: state.windowPin,
      instances: state.instances,
    })),
  );
  const assistStatus = useExplorationStore((state) => state.status);

  const automationActive = useMemo(
    () => isAutomationActive(instances, assistStatus),
    [instances, assistStatus],
  );

  useEffect(() => {
    if (!isTauri() || !ready) return;

    void invoke('sync_window_pin', {
      options: {
        enabled: windowPin.enabled,
        opacity: windowPin.opacity / 100,
        clickThrough: shouldPinClickThrough(windowPin, automationActive),
      },
    }).catch((err) => {
      loggers.app.warn('同步主窗口置顶状态失败:', err);
    });
  }, [ready, windowPin, automationActive]);
}
