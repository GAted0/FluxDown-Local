import FluxDomain
import FluxUI
import SwiftUI

/// S2.6 云功能：多设备协同（云连接状态、在线设备数、重连）。
struct AccountCloudFeatures: View {
    @Environment(AppContainer.self) private var container

    let sections: AgentSections
    let session: AgentSessionDto?

    @State private var reconnecting = false

    var body: some View {
        let state = container.store.state
        let readOnly = state.isReadOnly
        let loggedIn = session != nil
        if state.has(HostCapability.agentRemoteTasks) {
            multiDeviceSection(state: state, loggedIn: loggedIn, readOnly: readOnly)
        }
    }

    private func multiDeviceSection(state: HostState, loggedIn: Bool, readOnly: Bool) -> some View {
        let connection = sections.connection(state)
        let presenceKnown = CloudPresence.isKnown(connection, localReady: !readOnly)
        let online = state.cloudDevices.filter { !$0.isCurrent && $0.isOnline }.count
        return Section {
            Button {
                container.router.tab = .devices
            } label: {
                HStack(spacing: 12) {
                    SettingsTile(symbol: "network", color: .blue)
                    VStack(alignment: .leading, spacing: 2) {
                        Text(L("multiDeviceTitle")).foregroundStyle(.primary)
                        Text(L("multiDeviceDesc"))
                            .font(.footnote)
                            .foregroundStyle(.secondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    Spacer(minLength: 8)
                    if loggedIn {
                        Text(presenceKnown ? L("devicesOnlineCount", ["count": online]) : L("devicePresenceUnknown"))
                            .font(.footnote)
                            .foregroundStyle(.secondary)
                            .multilineTextAlignment(.trailing)
                    }
                    Image(systemName: "chevron.right")
                        .font(.footnote.weight(.semibold))
                        .foregroundStyle(.tertiary)
                        .accessibilityHidden(true)
                }
                .contentShape(.rect)
            }
            .buttonStyle(.plain)
            .accessibilityElement(children: .combine)

            if loggedIn {
                connectionRow(connection: connection, presenceKnown: presenceKnown, readOnly: readOnly)
            }
        } footer: {
            if loggedIn, !presenceKnown {
                Text(L("cloudConnectionStatusHint"))
            }
        }
    }

    private func connectionRow(connection: CloudConnectionDto?, presenceKnown: Bool, readOnly: Bool) -> some View {
        let labelKey = CloudPresence.labelKey(connection, localReady: !readOnly)
        let reasonText = connection?.lastErrorReason.flatMap { AccountRules.errorKey(forReason: $0) }.map { L($0) }
            ?? (connection?.lastError != nil ? L("accountErrorNetwork") : nil)
        return VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 8) {
                Image(systemName: presenceKnown ? FluxSymbol.success : FluxSymbol.cloud)
                    .foregroundStyle(presenceKnown ? Color.fdStatusSeedingText : Color.secondary)
                    .accessibilityHidden(true)
                Text(L(labelKey)).font(.subheadline)
                Spacer(minLength: 8)
                if !presenceKnown {
                    Button {
                        reconnect()
                    } label: {
                        HStack(spacing: 6) {
                            if reconnecting { ProgressView() }
                            Text(L("cloudConnectionRetry"))
                        }
                    }
                    .buttonStyle(.borderless)
                    .disabled(readOnly || reconnecting)
                }
            }
            if !readOnly, let reasonText { AccountErrorLabel(text: reasonText) }
        }
    }

    /// 云连接未建立时重试：先请求立即重连，再刷新设备名册。
    private func reconnect() {
        guard !reconnecting else { return }
        reconnecting = true
        let api = container.agent
        Task {
            defer { reconnecting = false }
            do throws(HostError) {
                try await api.remoteReconnect()
                _ = try await api.deviceList()
                container.toasts.show(text: L("cloudConnectionRetryStarted"), tone: .success)
            } catch {
                container.toasts.show(text: AccountText.error(error), tone: .error)
            }
        }
    }
}
