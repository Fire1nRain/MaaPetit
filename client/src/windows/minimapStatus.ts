/** 悬浮小地图状态栏文案解析（纯函数，便于回归空闲态与无缓存态的判定）。 */
import type { MinimapSnapshot } from './minimapTypes';

export interface MinimapStatusLabels {
  idle: string;
  noCache: string;
}

export function resolveMinimapStatus(
  snapshot: Pick<MinimapSnapshot, 'active' | 'status_text' | 'phase' | 'planet_name' | 'island_id'> | null,
  cachedPlanetName: string | undefined,
  captureNotice: string,
  labels: MinimapStatusLabels,
): string {
  if (captureNotice) return captureNotice;
  if (snapshot?.active) return snapshot.status_text || snapshot.phase;
  // 悬浮窗可能在岛屿初始化之前就打开：岛屿列表是启动快照，此时以快照自带的岛名/摘要兜底，
  // 避免已经生成缓存还继续显示「无缓存，请先运行自动化任务」。
  if (snapshot?.island_id && snapshot.status_text) return snapshot.status_text;
  const planet = cachedPlanetName || (snapshot?.island_id ? snapshot.planet_name : '');
  return planet ? `${planet} (${labels.idle})` : labels.noCache;
}
