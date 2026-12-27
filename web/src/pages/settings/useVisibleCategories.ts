// 设置分类显隐：目前无条件分类，全部内置分类始终可选。

import { useAgentSnapshot } from '../../lib/rpc'
import { SETTINGS_CATEGORIES } from './categories'
import type { SettingsCategory } from './categories'

/** `ready=false` 表示快照尚未到达，不能据此判定隐藏（避免直达链接被误重定向）。 */
export function useVisibleCategories(): { ready: boolean; categories: readonly SettingsCategory[] } {
  const snapshot = useAgentSnapshot()
  return { ready: snapshot !== null, categories: SETTINGS_CATEGORIES }
}
