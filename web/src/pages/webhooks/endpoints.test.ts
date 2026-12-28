import { describe, expect, test } from 'bun:test'
import { WEBHOOK_EVENTS } from './endpoints'

describe('webhook event catalog', () => {
  test('local webhooks can subscribe queue.started', () => {
    expect(WEBHOOK_EVENTS.some((event) => event.wire === 'queue.started')).toBe(true)
  })
})
