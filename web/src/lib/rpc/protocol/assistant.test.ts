// 助手专属协议已移除：保留方法表、错误原因和协议版本的行为级防回归。
import { describe, expect, test } from 'bun:test'
import { METHOD } from './method'
import { PROTOCOL_VERSION } from './rpc'

declare const Bun: { file(path: URL): { text(): Promise<string> } }

const read = (relative: string) =>
  Bun.file(new URL(`../../../../../native/protocol/src/${relative}`, import.meta.url)).text()

describe('removed assistant protocol', () => {
  test('Rust 与 Web 方法表都不再包含 agent.assistant.*', async () => {
    const source = await read('method.rs')
    const all = /pub const ALL_METHODS: &\[&str\] = &\[([\s\S]*?)\];/.exec(source)?.[1] ?? ''
    expect(source.includes('AGENT_ASSISTANT_')).toBe(false)
    expect(all.includes('AGENT_ASSISTANT_')).toBe(false)
    expect(Object.keys(METHOD).some((key) => key.startsWith('AGENT_ASSISTANT_'))).toBe(false)
  })

  test('协议版本与 rpc.rs 一致', async () => {
    const source = await read('rpc.rs')
    const version = /pub const PROTOCOL_VERSION: u32 = (\d+);/.exec(source)?.[1]
    expect(Number(version)).toBe(PROTOCOL_VERSION)
  })

  test('三个助手专属错误原因已从 Rust 与 Web 移除', async () => {
    const source = await read('error.rs')
    for (const name of ['AssistantQuotaExceeded', 'AssistantConfirmExpired', 'AssistantSessionLimit']) {
      expect(source.includes(name)).toBe(false)
    }
  })
})
