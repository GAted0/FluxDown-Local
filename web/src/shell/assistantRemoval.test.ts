import { describe, expect, test } from 'bun:test'
import { ACTIVITY_ENTRIES } from './activity'
import { CHROME_CATALOG } from './chromeCatalog'
import { normalizeLayout } from './chromeLayout'
import { agent } from '../lib/rpc/methods/agent'

describe('Web assistant removal', () => {
  test('agent RPC client no longer exports an assistant wrapper', () => {
    expect(Object.prototype.hasOwnProperty.call(agent, 'assistant')).toBe(false)
    expect((agent as unknown as Record<string, unknown>).assistant).toBeUndefined()
  })

  test('assistant entries are absent from activity and chrome catalogs', () => {
    expect(ACTIVITY_ENTRIES.some((entry) => entry.id === 'assistantPanel')).toBe(false)
    expect(ACTIVITY_ENTRIES.some((entry) => entry.id === 'assistant')).toBe(false)
    expect(CHROME_CATALOG.some((entry) => entry.id === 'assistantPanel')).toBe(false)
    expect(CHROME_CATALOG.some((entry) => entry.id === 'assistant')).toBe(false)
  })

  test('legacy assistant layout entries are dropped without changing surviving order', () => {
    const layout = normalizeLayout(
      {
        railTop: ['downloads', 'assistantPanel', 'assistant', 'rss', 'webhooks'],
        statusTrailing: ['downloadLimit', 'assistantPanel', 'appVersion'],
        hidden: ['assistantPanel', 'rss'],
      },
      CHROME_CATALOG,
    )
    expect(layout.railTop).toEqual(['downloads', 'rss', 'webhooks'])
    expect(layout.statusTrailing).toEqual(['downloadLimit', 'uploadLimit', 'proxy', 'diskFree', 'appVersion'])
    expect(layout.hidden).toEqual(['rss', 'diskFree'])
  })

  test('no restored layout entry can target the removed assistant panel', () => {
    const layout = normalizeLayout(null, CHROME_CATALOG)
    expect(Object.values(layout).flat().includes('assistantPanel')).toBe(false)
    expect(Object.values(layout).flat().includes('assistant')).toBe(false)
  })
})
