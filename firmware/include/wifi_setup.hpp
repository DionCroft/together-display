#pragma once

enum class WifiSetup {
    Idle, Starting, Scanning, Joining, Saved, Rejected, Unavailable, Expired,
    Disconnecting, Paused, Reconnecting, DisconnectFailed, ReconnectFailed
};

void startWifi();
bool hasWifiSettings();
bool wifiConnected();
void beginWifiSetup();
void cancelWifiSetup();
void toggleSavedWifi();
WifiSetup wifiSetup();
const char *wifiSetupCode();
