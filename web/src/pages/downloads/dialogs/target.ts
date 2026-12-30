// 新建下载「下载到」目标：本服务器 / 已配对局域网设备（仅 link 直连；不读取或路由云设备）。

import { effectivePathStyle, isAbsolutePath } from '../../../lib/rpc'
import type { LinkDeviceInfo, LinkDispatchParams, PathStyle } from '../../../lib/rpc'

export const LOCAL_TARGET = 'local'

/** 下拉里的一个已配对局域网目标。`value = link:<fingerprint>`。 */
export interface LinkTarget {
  value: string
  id: string
  name: string
  online: boolean | null
  defaultSaveDir: string | null
  pathStyle: PathStyle | null
  fingerprint: string
}

export function buildLinkTargets(
  linkedDevices: readonly LinkDeviceInfo[],
  presence: { local: boolean },
): LinkTarget[] {
  return linkedDevices
    .filter((device) => !device.revoked && device.fingerprint !== '')
    .map((device) => ({
      value: `link:${device.fingerprint}`,
      id: device.fingerprint,
      name: (device.customName || device.name || device.fingerprint).trim(),
      online: presence.local ? device.online : null,
      defaultSaveDir: device.defaultSaveDir?.trim() || null,
      pathStyle: effectivePathStyle(device),
      fingerprint: device.fingerprint,
    }))
}

/** 仅解析当前已配对设备；旧云目标或旧挂接值不猜测、不改派到本机。 */
export function resolveTargetValue(value: string, targets: readonly LinkTarget[]): LinkTarget | null {
  return targets.find((item) => item.value === value) ?? null
}

export type SaveDirCheck = 'ok' | 'notAbsolute'

/** 空 = 使用目标默认目录；风格未知无法本地判定，放行交给 agent；否则必须是目标风格的绝对路径。 */
export function checkRemoteSaveDir(saveDir: string, style: PathStyle | null): SaveDirCheck {
  const dir = saveDir.trim()
  if (dir === '' || style === null || style === 'unknown') return 'ok'
  return isAbsolutePath(style, dir) ? 'ok' : 'notAbsolute'
}

/** 校验失败提示里的路径示例。 */
export function pathExample(style: PathStyle | null): string {
  return style === 'windows' ? 'D:\\Downloads' : '/home/user/Downloads'
}

interface DispatchInput {
  url: string
  fileName?: string
}

function optionalFields(input: DispatchInput, saveDir: string): { fileName?: string; saveDir?: string } {
  const fields: { fileName?: string; saveDir?: string } = {}
  const name = input.fileName?.trim()
  if (name) fields.fileName = name
  const dir = saveDir.trim()
  if (dir !== '') fields.saveDir = dir
  return fields
}

export function linkDispatchParams(fingerprint: string, input: DispatchInput, saveDir: string): LinkDispatchParams {
  return { fingerprint, url: input.url, ...optionalFields(input, saveDir) }
}

/** Each dispatch uses the same serial gateway lane. Await its reply before sending the next. */
export async function dispatchSequentially<T>(
  items: readonly T[],
  send: (item: T) => Promise<unknown>,
  signal: AbortSignal,
  onProgress: (done: number, failed: number) => void,
) {
  const failed: { item: T; reason: unknown }[] = []
  let done = 0
  for (const item of items) {
    if (signal.aborted) break
    try {
      await send(item)
    } catch (reason) {
      failed.push({ item, reason })
    }
    onProgress(++done, failed.length)
  }
  return { ok: done - failed.length, failed, unsent: items.slice(done) }
}
