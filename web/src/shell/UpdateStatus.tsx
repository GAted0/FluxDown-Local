// 安装 / 重启中的全屏遮罩（官方更新入口已移除；仍覆盖服务重启恢复期间的 `connection.restarting`）。
// `connection.restarting` 来自 rpc 连接层（关闭原因 service-restart），新版本握手成功后由连接层刷新页面
// （见 lib/rpc/reload.ts）。

import { useT } from '../i18n'
import { useConnection } from '../lib/rpc'
import { Spinner } from '../ui'

/** 安装中 / 服务重启中的全屏遮罩；页面在新版本就绪后自动刷新。 */
export function UpdateRestartOverlay() {
  const t = useT()
  const connection = useConnection()
  if (!connection.restarting) return null
  return (
    <div
      role="alertdialog"
      aria-modal="true"
      aria-live="polite"
      className="fixed inset-0 z-[80] flex flex-col items-center justify-center gap-4 bg-background/95 px-6 text-center backdrop-blur-sm"
    >
      <Spinner />
      <h2 className="text-title font-semibold text-foreground">{t('updateRestartingTitle')}</h2>
      <p className="max-w-md text-sm text-muted-foreground">{t('updateRestartingBody')}</p>
    </div>
  )
}
