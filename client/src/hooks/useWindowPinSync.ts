import { useEffect } from 'react';
import { invoke } from '@tauri-apps/api/core';
import { useShallow } from 'zustand/react/shallow';

import { useAppStore } from '@/stores/appStore';
import { DEFAULT_PIN_CLICK_THROUGH_OPACITY } from '@/types/config';
import { isTauri } from '@/utils/paths';
import { loggers } from '@/utils/logger';

/**
 * 把主窗口的置顶状态、置顶态透明度与穿透偏好同步给 Rust 侧。
 *
 * 穿透只在置顶时真正生效（Rust 内部做 `enabled && click_through`）；按住 `Alt` 由
 * Rust 的跟踪线程临时恢复交互。置顶与透明度都不持久化，冷启动时 store 回到默认值，
 * 这里会顺带把窗口复位。
 */
export function useWindowPinSync(ready: boolean) {
  const { windowPin, setWindowPin } = useAppStore(
    useShallow((state) => ({
      windowPin: state.windowPin,
      setWindowPin: state.setWindowPin,
    })),
  );

  const clickThroughActive = windowPin.enabled && windowPin.clickThrough;

  // 穿透生效时自动带上半透明：用户没手动调过就用默认 80%，调过就保留自己的值。
  useEffect(() => {
    if (!ready || !clickThroughActive || windowPin.opacityCustomized) return;
    if (windowPin.opacity === DEFAULT_PIN_CLICK_THROUGH_OPACITY) return;

    setWindowPin({
      opacity: DEFAULT_PIN_CLICK_THROUGH_OPACITY,
      opacityCustomized: false,
    });
  }, [ready, clickThroughActive, windowPin.opacity, windowPin.opacityCustomized, setWindowPin]);

  useEffect(() => {
    if (!isTauri() || !ready) return;

    void invoke('sync_window_pin', {
      options: {
        enabled: windowPin.enabled,
        opacity: windowPin.opacity / 100,
        clickThrough: windowPin.clickThrough,
      },
    }).catch((err) => {
      loggers.app.warn('同步主窗口置顶状态失败:', err);
    });
  }, [ready, windowPin]);
}
