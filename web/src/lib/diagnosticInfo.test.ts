import { describe, expect, test } from 'bun:test'
import { diagnosticText } from './diagnosticInfo'

describe('diagnosticText', () => {
  test('版本、协议、客户端与语言各占一行', () => {
    expect(diagnosticText({ serviceVersion: '0.6.3', protocolVersion: 28, locale: 'zh', userAgent: 'Mozilla/5.0 X' })).toBe(
      'FluxDown v0.6.3\nProtocol: 28\nClient: web · Mozilla/5.0 X\nLocale: zh',
    )
  })

  test('快照未就绪时仍能复制', () => {
    expect(diagnosticText({ serviceVersion: '', protocolVersion: null, locale: 'en', userAgent: '' })).toBe(
      'FluxDown v?\nClient: web · unknown\nLocale: en',
    )
  })
})
