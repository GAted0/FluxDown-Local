import { RpcError } from '../../../lib/rpc'
import type { YtdlpEnqueueParams, YtdlpFormatDto, YtdlpResolveResponse } from '../../../lib/rpc'

export type MediaResolvePhase =
  | 'idle'
  | 'resolving'
  | 'ready'
  | 'empty'
  | 'missingTool'
  | 'permission'
  | 'timeout'
  | 'failed'
  | 'submitting'
  | 'submitted'

export interface MediaResolveState {
  phase: MediaResolvePhase
  requestId: number
  response: YtdlpResolveResponse | null
  selectedFormatId: string | null
  error: string | null
}

export const initialMediaResolveState: MediaResolveState = {
  phase: 'idle',
  requestId: 0,
  response: null,
  selectedFormatId: null,
  error: null,
}

export function beginResolve(_state: MediaResolveState, requestId: number): MediaResolveState {
  return {
    phase: 'resolving',
    requestId,
    response: null,
    selectedFormatId: null,
    error: null,
  }
}

export function cancelResolve(state: MediaResolveState): MediaResolveState {
  return {
    ...initialMediaResolveState,
    requestId: state.requestId + 1,
  }
}

export function resolveSucceeded(
  state: MediaResolveState,
  requestId: number,
  response: YtdlpResolveResponse,
): MediaResolveState {
  if (requestId !== state.requestId || state.phase !== 'resolving') return state
  if (response.formats.length === 0) {
    return { ...state, phase: 'empty', response, selectedFormatId: null, error: null }
  }
  const selected = response.formats[response.defaultIndex] ?? response.formats[0]
  return {
    ...state,
    phase: 'ready',
    response,
    selectedFormatId: selected?.formatId ?? null,
    error: null,
  }
}

export function resolveFailed(
  state: MediaResolveState,
  requestId: number,
  error: unknown,
): MediaResolveState {
  if (requestId !== state.requestId || state.phase !== 'resolving') return state
  const phase = classifyResolveError(error)
  if (phase === 'idle') {
    return { ...initialMediaResolveState, requestId: state.requestId }
  }
  return {
    ...state,
    phase,
    response: null,
    selectedFormatId: null,
    error: error instanceof Error ? error.message : String(error),
  }
}

export function classifyResolveError(error: unknown): MediaResolvePhase {
  if (error instanceof RpcError) {
    if (error.appCode === 'cancelled') return 'idle'
    if (error.appCode === 'unauthorized') return 'permission'
    if (error.appCode === 'timeout') return 'timeout'
    if (error.appCode === 'notFound') return 'missingTool'
  }
  const text = (error instanceof Error ? error.message : String(error)).toLowerCase()
  if (text.includes('cancel')) return 'idle'
  if (text.includes('permission') || text.includes('unauthorized')) return 'permission'
  if (text.includes('timeout')) return 'timeout'
  if (text.includes('yt-dlp') && (text.includes('missing') || text.includes('not configured'))) {
    return 'missingTool'
  }
  return 'failed'
}

export function selectFormat(state: MediaResolveState, formatId: string): MediaResolveState {
  if (state.phase !== 'ready' || !state.response?.formats.some((format) => format.formatId === formatId)) {
    return state
  }
  return { ...state, selectedFormatId: formatId }
}

export function selectedFormat(state: MediaResolveState): YtdlpFormatDto | null {
  return state.response?.formats.find((format) => format.formatId === state.selectedFormatId) ?? null
}

export function beginEnqueue(
  state: MediaResolveState,
  url: string,
  saveDir: string,
  queueId: string,
  batchId: string,
): { state: MediaResolveState; params: YtdlpEnqueueParams } | null {
  if (state.phase !== 'ready' || !state.selectedFormatId) return null
  return {
    state: { ...state, phase: 'submitting', error: null },
    params: {
      batchId,
      url,
      saveDir,
      queueId,
      formatId: state.selectedFormatId,
      startPaused: false,
    },
  }
}

export function enqueueSucceeded(state: MediaResolveState): MediaResolveState {
  return { ...state, phase: 'submitted', error: null }
}

export function enqueueFailed(state: MediaResolveState, error: unknown): MediaResolveState {
  const phase = classifyResolveError(error)
  return {
    ...state,
    phase: phase === 'idle' ? 'failed' : phase,
    error: error instanceof Error ? error.message : String(error),
  }
}
