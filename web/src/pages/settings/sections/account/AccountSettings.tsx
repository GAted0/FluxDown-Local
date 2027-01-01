// 本机与已配对局域网设备。FluxCloud 账号页面与登录入口已从 Web 移除；
// 该分类保留给本地配对设备管理，旧 /settings/account 路径仍落到此本地页。

import { useT } from '../../../../i18n'
import { useAgent, useConnection } from '../../../../lib/rpc'
import type { LinkDeviceInfo } from '../../../../lib/rpc'
import { SettingsPage } from '../../kit'
import { PairedDevicesCard } from './PairedDevicesCard'

const NO_LINKED: readonly LinkDeviceInfo[] = []

export function AccountSettings() {
  const t = useT()
  const linked = useAgent((snapshot) => snapshot.linkedDevices, NO_LINKED)
  const disabled = useConnection().phase !== 'ready'
  return (
    <SettingsPage title={t('linkedDevicesTitle')} description={t('linkedDevicesDesc')}>
      <PairedDevicesCard devices={linked} disabled={disabled} />
    </SettingsPage>
  )
}
