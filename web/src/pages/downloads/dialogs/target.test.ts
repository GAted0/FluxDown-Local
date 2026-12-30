import { describe, expect, test } from 'bun:test'
import type { LinkDeviceInfo } from '../../../lib/rpc'
import {
  buildLinkTargets,
  checkRemoteSaveDir,
  dispatchSequentially,
  linkDispatchParams,
  resolveTargetValue,
} from './target'

function link(over: Partial<LinkDeviceInfo>): LinkDeviceInfo {
  return { fingerprint: 'fp', name: 'Phone', online: true, pairedAt: 0, lastSeenAt: 0, revoked: false, ...over }
}

describe('目标保存目录校验', () => {
  test('空目录 = 目标默认目录，任何风格都合法', () => {
    expect(checkRemoteSaveDir('  ', 'windows')).toBe('ok')
    expect(checkRemoteSaveDir('', 'posix')).toBe('ok')
  })

  test('按目标路径风格判定绝对路径，而非本机风格', () => {
    expect(checkRemoteSaveDir('D:\\dl', 'windows')).toBe('ok')
    expect(checkRemoteSaveDir('\\\\nas\\share', 'windows')).toBe('ok')
    expect(checkRemoteSaveDir('/home/a', 'windows')).toBe('notAbsolute')
    expect(checkRemoteSaveDir('/home/a', 'posix')).toBe('ok')
    expect(checkRemoteSaveDir('D:\\dl', 'posix')).toBe('notAbsolute')
    expect(checkRemoteSaveDir('relative/dir', 'posix')).toBe('notAbsolute')
  })

  test('风格未知无法本地判定，放行给 agent', () => {
    expect(checkRemoteSaveDir('whatever', null)).toBe('ok')
    expect(checkRemoteSaveDir('whatever', 'unknown')).toBe('ok')
  })
})

describe('link 下发参数', () => {
  test('空目录省略 saveDir；空文件名省略 fileName', () => {
    expect(linkDispatchParams('fp', { url: 'u' }, '')).toEqual({ fingerprint: 'fp', url: 'u' })
    expect(linkDispatchParams('fp', { url: 'u', fileName: ' a.bin ' }, ' /dl ')).toEqual({
      fingerprint: 'fp',
      url: 'u',
      fileName: 'a.bin',
      saveDir: '/dl',
    })
  })
})

describe('link 目标列表', () => {
  test('只列出未撤销的已配对设备，保留路径风格与默认目录', () => {
    const targets = buildLinkTargets(
      [
        link({ fingerprint: 'android', name: 'Phone', platform: 'android', defaultSaveDir: '/sdcard' }),
        link({ fingerprint: 'offline', customName: 'NAS', platform: 'linux', online: false }),
        link({ fingerprint: 'gone', revoked: true }),
      ],
      { local: true },
    )
    expect(targets.map((target) => target.value)).toEqual(['link:android', 'link:offline'])
    expect(targets[0]).toMatchObject({ name: 'Phone', pathStyle: 'posix', defaultSaveDir: '/sdcard', online: true })
    expect(targets[1]).toMatchObject({ name: 'NAS', online: false })
    expect(buildLinkTargets([link({})], { local: false }).map((target) => target.online)).toEqual([null])
  })

  test('旧云目标与缺失 link 值不解析，也不改派到本机或 LAN', () => {
    const targets = buildLinkTargets([link({ fingerprint: 'fp' })], { local: true })
    expect(resolveTargetValue('link:fp', targets)?.value).toBe('link:fp')
    expect(resolveTargetValue('cloud:pc', targets)).toBeNull()
    expect(resolveTargetValue('link:nope', targets)).toBeNull()
    expect(resolveTargetValue('local', targets)).toBeNull()
  })

  test('dispatches a large range in order without queueing against an in-flight request', async () => {
    const urls = Array.from({ length: 600 }, (_, index) => `https://example.com/${index}.zip`)
    const seen: string[] = []
    const failure = new Error('device rejected this URL')
    let busy = false
    const result = await dispatchSequentially(urls, async (url) => {
      if (busy) throw new Error('gateway lane full')
      busy = true
      await Promise.resolve()
      busy = false
      seen.push(url)
      if (url === urls[127]) throw failure
    }, new AbortController().signal, () => {})
    expect(seen).toEqual(urls)
    expect(result).toEqual({ ok: 599, failed: [{ item: urls[127], reason: failure }], unsent: [] })
  })

  test('stops before the next RPC and reports the result of the in-flight request', async () => {
    const controller = new AbortController()
    const urls = ['first', 'second', 'third']
    const progress: number[] = []
    const sent: string[] = []
    const result = await dispatchSequentially(urls, async (url) => {
      sent.push(url)
      await Promise.resolve()
      if (url === 'second') controller.abort()
    }, controller.signal, (done) => progress.push(done))
    expect(sent).toEqual(['first', 'second'])
    expect(progress).toEqual([1, 2])
    expect(result).toEqual({ ok: 2, failed: [], unsent: ['third'] })
  })
})
