// 云功能：多设备协同在线数（不展示已从 Web 移除的配置同步入口）。

import { Network } from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import { useT } from '../../../../i18n'
import type { CloudConnectionDto, CloudDevice, Entitlements } from '../../../../lib/rpc'
import { cloudPresenceKnown, maxOnlineDevices, onlineDeviceCount } from '../../../../lib/cloud-presence'
import { Badge, Card, Icon } from '../../../../ui'

function RowIcon({ icon }: { icon: LucideIcon }) {
  return (
    <div className="flex size-control shrink-0 items-center justify-center rounded-md bg-muted text-muted-foreground coarse:size-11">
      <Icon icon={icon} />
    </div>
  )
}

export function CloudFeaturesCard({
  loggedIn,
  devices,
  entitlements,
  disabled,
  connection,
}: {
  loggedIn: boolean
  devices: readonly CloudDevice[]
  entitlements: Entitlements | undefined
  disabled: boolean
  connection: CloudConnectionDto | undefined
}) {
  const t = useT()
  const online = onlineDeviceCount(devices)
  const maxOnline = maxOnlineDevices(entitlements)
  return (
    <section className="flex flex-col gap-2">
      <div className="flex flex-col gap-0.5">
        <div className="text-sm font-medium text-foreground">{t('accountGroupCloudFeatures')}</div>
        <div className="text-xs text-muted-foreground">{t('accountCloudFeaturesDesc')}</div>
      </div>
      <Card className="flex w-full flex-col [&>*+*]:border-t [&>*+*]:border-hairline">
        <div className="flex items-center gap-3 px-3 py-2">
          <RowIcon icon={Network} />
          <div className="flex min-w-0 flex-1 flex-col gap-0.5">
            <div className="text-sm font-medium text-foreground">{t('multiDeviceTitle')}</div>
            <div className="text-xs text-muted-foreground">{t('multiDeviceDesc')}</div>
          </div>
          {loggedIn ? (
            <Badge>
              {cloudPresenceKnown(connection, !disabled)
                ? maxOnline === null
                  ? t('devicesOnlineCount', { count: online })
                  : t('devicesOnlineCountOf', { count: online, max: maxOnline })
                : t('devicePresenceUnknown')}
            </Badge>
          ) : null}
        </div>
      </Card>
    </section>
  )
}
