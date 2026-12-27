// 关于（GPUI `crates/settings/src/sections/about.rs`）：版本、日志导出、浏览器扩展与捐赠链接。
// 桌面专属的「打开日志目录」不在 Web 出现；软件更新入口已移除（不再检查/下载/安装官方更新）。

import { useState } from 'react'
import { useI18n, useT } from '../../../../i18n'
import { copyText } from '../../../../lib/copy'
import { diagnosticText } from '../../../../lib/diagnosticInfo'
import { byteUnit, useFileSizeUnits } from '../../../../lib/fileSizeUnits'
import { exportLogs, useRpcSelector } from '../../../../lib/rpc'
import { Button, toast } from '../../../../ui'
import { rpcErrorText } from '../../../../lib/rpcErrorText'
import { DaemonNumberRow, PrefDropdownRow, SettingsPage, SettingsRow, SettingsSection, useSettingsReadOnly } from '../../kit'

const CHROME_STORE = 'https://chromewebstore.google.com/detail/fluxdown/meleenglfggcmcajknpeeeiobnpfmahc'
const FIREFOX_STORE = 'https://addons.mozilla.org/firefox/addon/fluxdown/'
const EDGE_STORE = 'https://microsoftedge.microsoft.com/addons/detail/fluxdown/nglkkjbogjghekbhhcnccnpfedjbdhhd'
const DONATE = 'https://fluxdown.com/sponsor'
const WEBSITE = 'https://fluxdown.com'
/** 对端国家：DB-IP lite 地理库（CC BY 4.0 署名）与国旗图标（flag-icons，MIT）。 */
const DB_IP = 'https://db-ip.com'
const FLAG_ICONS = 'https://github.com/lipis/flag-icons'

function openUrl(url: string) {
  window.open(url, '_blank', 'noopener,noreferrer')
}

function LinkButtons({ links }: { links: readonly { label: string; url: string }[] }) {
  return (
    <div className="flex flex-wrap gap-2">
      {links.map((link) => (
        <Button key={link.url} onClick={() => openUrl(link.url)}>
          {link.label}
        </Button>
      ))}
    </div>
  )
}

const HOST_LOG_LEVEL_PREF = 'diagnostics.log_level'

function HostLogLevelRow() {
  const t = useT()
  const level = useRpcSelector((state) => state.snapshot?.preferences.values[HOST_LOG_LEVEL_PREF])
  const options = [
    { value: 'auto', label: t('diagnosticsLogLevelAuto') },
    { value: 'debug', label: t('diagnosticsLogLevelDebug') },
    { value: 'info', label: t('diagnosticsLogLevelInfo') },
    { value: 'warn', label: t('diagnosticsLogLevelWarn') },
    { value: 'error', label: t('diagnosticsLogLevelError') },
  ]
  // Supporting hosts publish the value even when it is set to Automatic.
  if (!options.some(({ value }) => value === level)) return null
  return (
    <PrefDropdownRow
      prefKey={HOST_LOG_LEVEL_PREF}
      fallback="auto"
      titleKey="diagnosticsLogLevel"
      descKey="diagnosticsLogLevelDesc"
      options={options}
      immediate
    />
  )
}

function ExportRow() {
  const t = useT()
  const disabled = useSettingsReadOnly()
  const [busy, setBusy] = useState(false)
  const exportNow = async () => {
    if (busy) return
    setBusy(true)
    try {
      await exportLogs()
    } catch (error) {
      toast.error(rpcErrorText(error, t), t('logExportFailed'))
    } finally {
      setBusy(false)
    }
  }
  return (
    <SettingsRow title={t('logExportButton')}>
      <div className="flex desktop:justify-end">
        <Button variant="primary" loading={busy} disabled={disabled} onClick={() => void exportNow()}>
          {t('logExportButton')}
        </Button>
      </div>
    </SettingsRow>
  )
}

export function AboutSettings() {
  const units = useFileSizeUnits()
  const t = useT()
  const { locale } = useI18n()
  const hello = useRpcSelector((state) => state.hello)
  const version = hello?.serviceVersion ?? ''

  return (
    <SettingsPage title={t('settingsCatAbout')} description={t('settingsCatAboutDesc')}>
      <SettingsSection title="FluxDown">
        <SettingsRow title={t('currentVersion')}>
          <div className="flex flex-wrap items-center gap-2 desktop:justify-end">
            <span className="text-sm tabular text-foreground">{version ? `v${version}` : '—'}</span>
            <Button
              onClick={() => {
                copyText(diagnosticText({ serviceVersion: version, protocolVersion: hello?.protocolVersion ?? null, status: null, locale, userAgent: navigator.userAgent }))
                toast.success(t('diagnosticInfoCopied'))
              }}
            >
              {t('copyDiagnosticInfo')}
            </Button>
          </div>
        </SettingsRow>
      </SettingsSection>
      <SettingsSection title={t('logExport')} subtitle={t('logExportDesc')}>
        <HostLogLevelRow />
        <DaemonNumberRow configKey="log_max_size_mb" titleKey="logMaxSize" descKey="logMaxSizeDesc" unit={byteUnit(2, units)} />
        <ExportRow />
      </SettingsSection>
      <SettingsSection title={t('extensionCardTitle')} subtitle={t('extensionCardDesc')}>
        <SettingsRow title={t('extensionCardTitle')}>
          <LinkButtons
            links={[
              { label: 'Chrome', url: CHROME_STORE },
              { label: 'Firefox', url: FIREFOX_STORE },
              { label: 'Edge', url: EDGE_STORE },
            ]}
          />
        </SettingsRow>
        <SettingsRow title={t('donateTitle')}>
          <LinkButtons
            links={[
              { label: t('donateButton'), url: DONATE },
              { label: t('officialWebsite'), url: WEBSITE },
            ]}
          />
        </SettingsRow>
      </SettingsSection>
      <SettingsSection title={t('mobileOpenSource')}>
        <SettingsRow title="IP Geolocation by DB-IP">
          <LinkButtons links={[{ label: 'db-ip.com', url: DB_IP }]} />
        </SettingsRow>
        <SettingsRow title="flag-icons (MIT)">
          <LinkButtons links={[{ label: 'GitHub', url: FLAG_ICONS }]} />
        </SettingsRow>
      </SettingsSection>
    </SettingsPage>
  )
}
