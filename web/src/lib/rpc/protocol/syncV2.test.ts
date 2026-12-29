// 云同步 v2：后端 Rust 定义仍保留；Web 客户端已移除 agent.sync.* 方法与 TS DTO。
import { describe, expect, test } from 'bun:test'
import { METHOD } from './method'

// tsconfig 未引入 Bun 类型，仅声明测试用到的最小接口。
declare const Bun: { file(path: URL): { text(): Promise<string> } }

const rust = (relative: string) => Bun.file(new URL(`../../../../../native/protocol/src/${relative}`, import.meta.url)).text()
const ts = (relative: string) => Bun.file(new URL(relative, import.meta.url)).text()

const camel = (name: string) => name.replace(/_([a-z0-9])/g, (_, letter: string) => letter.toUpperCase())
const lowerFirst = (name: string) => name.charAt(0).toLowerCase() + name.slice(1)

function rustFields(source: string, name: string): string[] {
  const body = new RegExp(`pub struct ${name} \\{([\\s\\S]*?)\\n\\}`).exec(source)?.[1]
  expect(body === undefined).toBe(false)
  return [...(body as string).matchAll(/^ {4}pub (\w+):/gm)].map((match) => camel(match[1] as string))
}

function tsFields(source: string, name: string): string[] {
  const body = new RegExp(`export interface ${name} \\{([\\s\\S]*?)\\n\\}`).exec(source)?.[1]
  expect(body === undefined).toBe(false)
  return [...(body as string).matchAll(/^ {2}(\w+)\??:/gm)].map((match) => match[1] as string)
}

function rustVariants(source: string, name: string): string[] {
  const body = new RegExp(`pub enum ${name} \\{([\\s\\S]*?)\\n\\}`).exec(source)?.[1]
  expect(body === undefined).toBe(false)
  return [...(body as string).matchAll(/^ {4}([A-Z]\w*),/gm)].map((match) => lowerFirst(match[1] as string))
}

function tsUnion(source: string, name: string): string[] {
  const body = new RegExp(`export type ${name} =([\\s\\S]*?);`).exec(source)?.[1]
  expect(body === undefined).toBe(false)
  return [...(body as string).matchAll(/'(\w+)'/g)].map((match) => match[1] as string)
}

const sorted = (values: string[]) => [...values].sort()

const REMOVED_WEB_SYNC_METHODS = [
  'AGENT_SYNC_GET',
  'AGENT_SYNC_ENABLE',
  'AGENT_SYNC_DISABLE',
  'AGENT_SYNC_NOW',
  'AGENT_SYNC_SET_LOCAL_ONLY',
  'AGENT_SYNC_SCOPE',
  'AGENT_SYNC_SET_COLLECTION_POLICY',
  'AGENT_SYNC_PENDING',
  'AGENT_SYNC_ACCEPT_PENDING',
  'AGENT_SYNC_DISMISS_PENDING',
  'AGENT_SYNC_OVERWRITE_CLOUD',
  'AGENT_SYNC_RESTORE_FROM_CLOUD',
  'AGENT_SYNC_HISTORY',
  'AGENT_SYNC_REVERT',
] as const

const RETAINED_SYNC_METHODS = ['DAEMON_PLUGIN_REMOVALS'] as const

describe('云同步 v2 服务器契约与 Web 客户端移除', () => {
  test('Rust 方法定义与 ALL_METHODS 保留，Web 方法表不含 agent.sync.*', async () => {
    const source = await rust('method.rs')
    const all = /pub const ALL_METHODS: &\[&str\] = &\[([\s\S]*?)\];/.exec(source)?.[1] ?? ''
    for (const name of [...REMOVED_WEB_SYNC_METHODS, ...RETAINED_SYNC_METHODS]) {
      const wire = new RegExp(`pub const ${name}: &str = "([^"]+)"`).exec(source)?.[1]
      expect(wire === undefined).toBe(false)
      expect(all.includes(name)).toBe(true)
    }
    for (const name of REMOVED_WEB_SYNC_METHODS) {
      expect(Object.prototype.hasOwnProperty.call(METHOD, name)).toBe(false)
    }
    for (const name of RETAINED_SYNC_METHODS) {
      const wire = new RegExp(`pub const ${name}: &str = "([^"]+)"`).exec(source)?.[1]
      expect((METHOD as Record<string, unknown>)[name]).toBe(wire as string)
    }
  })

  test('Rust 云同步 DTO / 参数 / 枚举仍保留', async () => {
    const source = await rust('agent.rs')
    for (const name of [
      'SyncStatusDto',
      'SyncScopeDto',
      'SyncScopeGroupDto',
      'SyncScopeItemDto',
      'SyncCollectionPolicyDto',
      'SyncPendingDto',
      'SyncBulkPlanDto',
      'SyncBulkChangeDto',
      'SyncHistoryEntryDto',
    ]) {
      expect(source.includes(`pub struct ${name} `)).toBe(true)
    }
    for (const name of [
      'SyncCollectionPolicyParams',
      'SyncPendingIdParams',
      'SyncAcceptPendingParams',
      'SyncBulkParams',
      'SyncHistoryRevertParams',
      'SyncLocalOnlyParams',
    ]) {
      expect(source.includes(`pub struct ${name} `)).toBe(true)
    }
    for (const name of ['SyncScopeItemKind', 'SyncScopeItemState', 'SyncPendingKind', 'SyncIncoming', 'SyncDeletes', 'SyncPrefer']) {
      expect(source.includes(`pub enum ${name} `)).toBe(true)
    }
  })

  test('daemon.rs 插件同步 DTO 与 plugin.ts 同名', async () => {
    const rs = await rust('daemon.rs')
    const mirror = await ts('./plugin.ts')
    for (const name of ['PluginRemovalsDto', 'PluginSettingsUpdateResultDto', 'PluginSettingRejectionDto']) {
      expect(sorted(tsFields(mirror, name))).toEqual(sorted(rustFields(rs, name)))
    }
    expect(tsFields(mirror, 'PluginDto').includes('origin')).toBe(true)
    expect(rustFields(rs, 'PluginDto').includes('origin')).toBe(true)
    expect(tsFields(mirror, 'SettingFieldDto').includes('sync')).toBe(true)
    expect(rustFields(rs, 'SettingFieldDto').includes('sync')).toBe(true)
    expect(sorted(tsUnion(mirror, 'PluginOrigin'))).toEqual(['dev', 'legacy', 'local', 'market', 'private'])
  })
})
