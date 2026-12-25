import { describe, expect, test } from 'bun:test'
import { RpcError } from '../../../lib/rpc'
import {
  beginEnqueue,
  beginResolve,
  cancelResolve,
  classifyResolveError,
  enqueueSucceeded,
  initialMediaResolveState,
  resolveFailed,
  resolveSucceeded,
  selectFormat,
  selectedFormat,
} from './mediaResolve'
import type { YtdlpResolveResponse } from '../../../lib/rpc'

const preview: YtdlpResolveResponse = {
  title: 'Demo',
  webpageUrl: 'https://example.test/watch?v=1',
  defaultIndex: 0,
  formats: [
    {
      formatId: '18',
      label: '360p',
      ext: 'mp4',
      url: 'https://cdn.example.test/18',
      bandwidth: 700,
      width: 640,
      height: 360,
      hasVideo: true,
      hasAudio: true,
    },
    {
      formatId: '137',
      label: '1080p',
      ext: 'mp4',
      url: 'https://cdn.example.test/137',
      bandwidth: 3000,
      width: 1920,
      height: 1080,
      hasVideo: true,
      hasAudio: false,
    },
  ],
}

describe('media resolve state', () => {
  test('preview is read-only and rejects stale responses', () => {
    const first = beginResolve(initialMediaResolveState, 1)
    const second = beginResolve(first, 2)
    expect(resolveSucceeded(second, 1, preview)).toBe(second)
    const ready = resolveSucceeded(second, 2, preview)
    expect(ready.phase).toBe('ready')
    expect(ready.selectedFormatId).toBe('18')
    expect(selectedFormat(ready)?.formatId).toBe('18')
  })

  test('cancel invalidates late responses and duplicate confirmation', () => {
    const loading = beginResolve(initialMediaResolveState, 7)
    const cancelled = cancelResolve(loading)
    expect(resolveSucceeded(cancelled, 7, preview)).toBe(cancelled)
    const ready = resolveSucceeded(beginResolve(cancelled, 8), 8, preview)
    const pending = beginEnqueue(ready, 'https://example.test/watch?v=1', '/downloads', 'main', 'b1')
    expect(pending).not.toBeNull()
    if (!pending) return
    expect(pending.params.formatId).toBe('18')
    expect(beginEnqueue(pending.state, 'https://example.test/watch?v=1', '/downloads', 'main', 'b2')).toBeNull()
    expect(enqueueSucceeded(pending.state).phase).toBe('submitted')
  })

  test('supports manual format selection and distinct error phases', () => {
    const ready = resolveSucceeded(beginResolve(initialMediaResolveState, 1), 1, preview)
    const selected = selectFormat(ready, '137')
    expect(selectedFormat(selected)?.formatId).toBe('137')
    expect(classifyResolveError(new RpcError({ code: -32000, message: 'no', data: { code: 'unauthorized', retryable: false } }))).toBe('permission')
    expect(classifyResolveError(new RpcError({ code: -32000, message: 'no', data: { code: 'timeout', retryable: true } }))).toBe('timeout')
    expect(classifyResolveError(new RpcError({ code: -32000, message: 'no', data: { code: 'notFound', retryable: false } }))).toBe('missingTool')
    expect(resolveFailed(beginResolve(initialMediaResolveState, 2), 2, new Error('yt-dlp is missing')).phase).toBe('missingTool')
    expect(resolveFailed(beginResolve(initialMediaResolveState, 3), 3, new Error('empty')).phase).toBe('failed')
  })
})
