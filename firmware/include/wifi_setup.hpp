#pragma once

enum class WifiSetup { Idle, Starting, Scanning, Joining, Saved, Rejected, Unavailable, Expired };

void startWifi();
bool hasWifiSettings();
bool wifiConnected();
void beginWifiSetup();
void cancelWifiSetup();
WifiSetup wifiSetup();
const char *wifiSetupCode();
