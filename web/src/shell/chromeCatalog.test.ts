import { describe, expect, test } from 'bun:test'
import { ACTIVITY_ENTRIES } from './activity'
import { CHROME_CATALOG, getChromeCatalog, setPluginChromeSpecs, subscribeChromeCatalog } from './chromeCatalog'
import { normalizeLayout } from './chromeLayout'

describe('dynamic chrome catalog', () => {
  test('plugin specs append to railTop by default and keep stored positions', () => {
    let notified = 0
    const off = subscribeChromeCatalog(() => notified++)
    const spec = { id: 'plugin:a@x:dash', defaultZone: 'railTop' as const, families: ['rail', 'title'] as const }
    setPluginChromeSpecs([spec])
    setPluginChromeSpecs([spec])
    expect(notified).toBe(1)
    expect(getChromeCatalog().length).toBe(CHROME_CATALOG.length + 1)
    expect(normalizeLayout(null, getChromeCatalog()).railTop).toEqual(['downloads', 'rss', 'webhooks', 'plugin:a@x:dash'])
    // 存储里把插件项放到标题栏，目录带着它时被找回
    const stored = { titleLeading: ['plugin:a@x:dash'] }
    expect(normalizeLayout(stored, getChromeCatalog()).titleLeading.includes('plugin:a@x:dash')).toBe(true)
    // 不能放进状态栏
    expect(normalizeLayout({ statusLeading: ['plugin:a@x:dash'] }, getChromeCatalog()).statusLeading.includes('plugin:a@x:dash')).toBe(false)
    setPluginChromeSpecs([])
    expect(getChromeCatalog().length).toBe(CHROME_CATALOG.length)
    off()
  })

  test('downloads, settings and plugin specs are all hideable', () => {
    expect(CHROME_CATALOG.filter((spec) => spec.fixed).map((spec) => spec.id)).toEqual([])
    const spec = { id: 'plugin:a@x:dash', defaultZone: 'railTop' as const, families: ['rail', 'title'] as const }
    setPluginChromeSpecs([spec])
    const layout = normalizeLayout({ hidden: ['plugin:a@x:dash', 'downloads', 'settings', 'rss'] }, getChromeCatalog())
    // 存储值没摆放 diskFree：默认隐藏条目按目录顺序加入。
    expect(layout.hidden).toEqual(['downloads', 'rss', 'settings', 'diskFree', 'plugin:a@x:dash'])
    setPluginChromeSpecs([])
  })
})

describe('static chrome catalog', () => {
  test('云账号入口与旧 account 布局项被移除，其他本地入口保留', () => {
    expect(CHROME_CATALOG.some((spec) => spec.id === 'account')).toBe(false)
    expect(ACTIVITY_ENTRIES.some((entry) => entry.id === 'account')).toBe(false)
    const layout = normalizeLayout(
      { railBottom: ['account', 'settings'], hidden: ['account', 'downloads'] },
      CHROME_CATALOG,
    )
    expect(layout.railBottom).toEqual(['settings'])
    expect(layout.hidden).toEqual(['downloads', 'diskFree'])
    expect(CHROME_CATALOG.some((spec) => spec.id === 'settings')).toBe(true)
  })

  test('assistantPanel 和旧 assistant 条目都不再出现在 chrome catalog', () => {
    const ids = CHROME_CATALOG.map((spec) => spec.id)
    expect(ids.includes('assistant')).toBe(false)
    expect(ids.includes('assistantPanel')).toBe(false)
  })

  test('旧布局里的 assistant 和 assistantPanel 被丢弃，其他顺序保留且不生成空入口', () => {
    const layout = normalizeLayout(
      { railTop: ['downloads', 'assistant', 'assistantPanel', 'rss'], statusTrailing: ['downloadLimit', 'assistantPanel', 'appVersion'] },
      CHROME_CATALOG,
    )
    expect(layout.railTop.includes('assistant')).toBe(false)
    expect(layout.railTop.includes('assistantPanel')).toBe(false)
    expect(layout.railTop).toEqual(['downloads', 'rss', 'webhooks'])
    expect(layout.statusTrailing).toEqual(['downloadLimit', 'uploadLimit', 'proxy', 'diskFree', 'appVersion'])
  })
})
