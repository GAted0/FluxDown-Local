import { useEffect, useRef, useState } from 'react'
import { useT } from '../../../i18n'
import { rpc } from '../../../lib/rpc'
import { Button, FieldError, FieldHint, Spinner } from '../../../ui'
import {
  beginEnqueue,
  beginResolve,
  cancelResolve,
  enqueueFailed,
  enqueueSucceeded,
  initialMediaResolveState,
  resolveFailed,
  resolveSucceeded,
  selectFormat,
  selectedFormat,
} from './mediaResolve'

export function MediaResolvePanel({
  url,
  saveDir,
  queueId,
  disabled,
}: {
  url: string
  saveDir: string
  queueId: string
  disabled: boolean
}) {
  const t = useT()
  const [state, setState] = useState(initialMediaResolveState)
  const requestId = useRef(0)
  const abort = useRef<AbortController | null>(null)

  useEffect(() => {
    return () => abort.current?.abort()
  }, [])

  useEffect(() => {
    abort.current?.abort()
    setState((current) => cancelResolve(current))
  }, [url])

  const start = () => {
    if (disabled || url === '') return
    abort.current?.abort()
    requestId.current += 1
    const id = requestId.current
    const controller = new AbortController()
    abort.current = controller
    setState((current) => beginResolve(current, id))
    void rpc.daemon.ytdlp
      .resolve({ url }, controller.signal)
      .then((response) => setState((current) => resolveSucceeded(current, id, response)))
      .catch((error: unknown) => setState((current) => resolveFailed(current, id, error)))
  }

  const cancel = () => {
    abort.current?.abort()
    setState((current) => cancelResolve(current))
  }

  const confirm = () => {
    const pending = beginEnqueue(state, url, saveDir, queueId, crypto.randomUUID())
    if (!pending) return
    abort.current?.abort()
    const controller = new AbortController()
    abort.current = controller
    setState(pending.state)
    void rpc.daemon.ytdlp
      .enqueue(pending.params, controller.signal)
      .then(() => setState((current) => enqueueSucceeded(current)))
      .catch((error: unknown) => setState((current) => enqueueFailed(current, error)))
  }

  const format = selectedFormat(state)
  const unknown = t('newDownloadMediaUnknown')
  const message = (() => {
    switch (state.phase) {
      case 'resolving':
        return t('newDownloadMediaResolving')
      case 'empty':
        return t('newDownloadMediaEmpty')
      case 'missingTool':
        return t('newDownloadMediaMissingTool')
      case 'permission':
        return t('newDownloadMediaPermission')
      case 'timeout':
        return t('newDownloadMediaTimeout')
      case 'failed':
        return t('newDownloadMediaFailed')
      case 'submitted':
        return t('newDownloadMediaSubmitted')
      default:
        return null
    }
  })()

  return (
    <div className="flex flex-col gap-2 rounded-md border border-border/60 p-2">
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="ghost" disabled={disabled || url === '' || state.phase === 'resolving' || state.phase === 'submitting'} onClick={start}>
          {t('newDownloadMediaResolve')}
        </Button>
        {state.phase === 'resolving' ? <Spinner size="sm" /> : null}
        {state.phase === 'resolving' ? (
          <Button variant="ghost" onClick={cancel}>
            {t('cancel')}
          </Button>
        ) : null}
      </div>
      {message ? <FieldHint>{message}</FieldHint> : null}
      {state.phase === 'failed' && state.error ? <FieldError>{state.error}</FieldError> : null}
      {state.phase === 'ready' && state.response ? (
        <div className="flex flex-col gap-1">
          <FieldHint>{state.response.title}</FieldHint>
          <div className="flex flex-wrap gap-1">
            {state.response.formats.map((option) => (
              <Button
                key={option.formatId}
                variant={state.selectedFormatId === option.formatId ? 'primary' : 'outline'}
                onClick={() => setState((current) => selectFormat(current, option.formatId))}
              >
                {option.formatId} · {option.label} · {option.width > 0 && option.height > 0 ? `${option.width}x${option.height}` : unknown} · {option.ext} · {option.videoCodec ?? unknown}/{option.audioCodec ?? unknown} · {option.totalBytes !== undefined ? `${option.totalBytes} B` : unknown} · {option.fileName ?? unknown}{option.audioUrl ? ` · ${t('newDownloadMediaAudioTrack')}` : ''}
              </Button>
            ))}
          </div>
          <Button disabled={!format || state.phase !== 'ready'} onClick={confirm}>
            {t('newDownloadMediaConfirm')}
          </Button>
        </div>
      ) : null}
    </div>
  )
}
