// 状态栏版本条目（chrome 布局 `appVersion`，GPUI `crates/settings/src/version_button.rs`）：
// 显示当前版本号，单击展开菜单：复制诊断信息、导出日志、关于。
// 官方更新入口（检查更新 / 下载 / 安装 / 跳过此版本）已移除。

import { useNavigate } from '@tanstack/react-router'
import { Copy, FileDown, Info } from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import { useState } from 'react'
import { useI18n, useT } from '../i18n'
import { cn } from '../lib/cn'
import { copyText } from '../lib/copy'
import { diagnosticText } from '../lib/diagnosticInfo'
import { exportLogs, useConnection, useRpcSelector } from '../lib/rpc'
import { rpcErrorText } from '../lib/rpcErrorText'
import { popoverSide, resolveSide } from '../pages/downloads/statusbar/widget'
import type { WidgetProps } from '../pages/downloads/statusbar/widget'
import { Icon, Popover, Tooltip, toast } from '../ui'

function MenuRow({ icon, label, onClick, disabled }: { icon: LucideIcon; label: string; onClick: () => void; disabled?: boolean }) {
  return (
    <button
      type="button"
      role="menuitem"
      disabled={disabled}
      onClick={onClick}
      className="flex min-h-control w-full items-center gap-2 rounded-sm px-2 py-1 text-left text-sm text-foreground hover:bg-nav-hover disabled:pointer-events-none disabled:opacity-50 coarse:min-h-touch"
    >
      <Icon icon={icon} className="text-muted-foreground" />
      <span className="min-w-0 flex-1 truncate">{label}</span>
    </button>
  )
}

export function VersionControl({ orientation = 'horizontal', side }: WidgetProps) {
  const t = useT()
  const { locale } = useI18n()
  const navigate = useNavigate()
  const hello = useRpcSelector((state) => state.hello)
  const connected = useConnection().phase === 'ready'
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)

  const version = hello?.serviceVersion ?? ''
  const versionLabel = version ? `v${version}` : 'v—'
  const title = `FluxDown ${versionLabel}`

  const run = async (action: () => Promise<unknown>) => {
    if (busy) return
    setBusy(true)
    try {
      await action()
    } catch (error) {
      toast.error(rpcErrorText(error, t))
    } finally {
      setBusy(false)
    }
  }
  const openAbout = () => void navigate({ to: '/settings/$category', params: { category: 'about' } })
  const copyDiagnostics = () => {
    copyText(diagnosticText({ serviceVersion: version, protocolVersion: hello?.protocolVersion ?? null, status: null, locale, userAgent: navigator.userAgent }))
    toast.success(t('diagnosticInfoCopied'))
  }

  return (
    <Popover
      title={title}
      side={popoverSide(orientation)}
      align="end"
      open={open}
      onOpenChange={setOpen}
      trigger={
        <Tooltip content={title} side={resolveSide(orientation, side)}>
          <button
            type="button"
            aria-label={title}
            aria-haspopup="menu"
            aria-expanded={open}
            className={cn(
              'inline-flex h-status-control min-w-status-control max-w-64 shrink-0 items-center justify-center gap-1 whitespace-nowrap rounded-sm px-1.5 text-caption tabular-nums hover:bg-nav-hover coarse:min-h-touch',
              'text-muted-foreground hover:text-foreground',
            )}
          >
            <span>{versionLabel}</span>
          </button>
        </Tooltip>
      }
    >
      {(close) => {
        const act = (then: () => void) => () => {
          close()
          then()
        }
        return (
          <div role="menu" aria-label={title} className="flex w-64 max-w-full flex-col p-1">
            <div className="px-2 pb-1.5 pt-1">
              <div className="truncate text-sm tabular-nums text-foreground">{title}</div>
            </div>
            <div className="mt-1 flex flex-col border-t border-hairline pt-1">
              <MenuRow icon={Copy} label={t('copyDiagnosticInfo')} onClick={act(copyDiagnostics)} />
              <MenuRow icon={FileDown} label={t('logExportButton')} disabled={!connected} onClick={act(() => void run(exportLogs))} />
              <MenuRow icon={Info} label={t('menuAbout')} onClick={act(openAbout)} />
            </div>
          </div>
        )
      }}
    </Popover>
  )
}
