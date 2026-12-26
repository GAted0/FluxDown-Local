import { describe, expect, test } from 'bun:test'
import { ACTIVITY_ENTRIES } from './activity'
import { CHROME_CATALOG } from './chromeCatalog'
import { normalizeLayout } from './chromeLayout'
import { getAssistantPanel, resetAssistantPanel } from './assistantPanelStore'

describe('Web assistant removal', () => {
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

  test('assistant panel state remains closed and no entry can target it', () => {
    resetAssistantPanel()
    const layout = normalizeLayout(null, CHROME_CATALOG)
    expect(Object.values(layout).flat()).not.toContain('assistantPanel')
    expect(Object.values(layout).flat()).not.toContain('assistant')
    expect(getAssistantPanel().open).toBe(false)
  })
})
