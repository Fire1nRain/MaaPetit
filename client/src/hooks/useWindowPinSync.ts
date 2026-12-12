import { useEffect } from 'react';
import { invoke } from '@tauri-apps/api/core';
import { useShallow } from 'zustand/react/shallow';

import { useAppStore } from '@/stores/appStore';
import { isTauri } from '@/utils/paths';
import { loggers } from '@/utils/logger';

/**
 * 把主窗口的置顶状态与置顶态透明度同步给 Rust 侧。
 *
 * 穿透不由前端开关：置顶即整窗穿透（点击直接落到下面的游戏），按住 `Alt` 临时恢复交互。
 * 置顶与透明度都不做持久化，冷启动时 store 回到默认值，这里会顺带把窗口复位。
 */
export function useWindowPinSync(ready: boolean) {
  const { windowPin } = useAppStore(
    useShallow((state) => ({
      windowPin: state.windowPin,
    })),
  );

  useEffect(() => {
    if (!isTauri() || !ready) return;

    void invoke('sync_window_pin', {
      options: {
        enabled: windowPin.enabled,
        opacity: windowPin.opacity / 100,
      },
    }).catch((err) => {
      loggers.app.warn('同步主窗口置顶状态失败:', err);
    });
  }, [ready, windowPin]);
}
