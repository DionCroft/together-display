#pragma once

#include "config.hpp"

struct DeviceConfig {
    const char *wifiSsid = TD_WIFI_SSID, *wifiPassword = TD_WIFI_PASSWORD;
    const char *mqttUri = TD_MQTT_URI, *mqttPassword = TD_MQTT_PASSWORD, *mqttCa = TD_MQTT_CA;
    const char *id = TD_DEVICE, *board = TD_BOARD, *location = TD_LOCATION;
    const char *person = TD_PERSON, *name = TD_NAME, *partner = TD_PARTNER, *partnerName = TD_PARTNER_NAME;
    const char *timezone = TD_TIMEZONE, *phoneUrl = TD_PHONE_URL, *wifiQr = TD_WIFI_JOIN_QR;
    const char *quickOne = TD_QUICK_ONE, *quickTwo = TD_QUICK_TWO, *hueAddress = TD_HUE_ADDRESS;
    const char *otaUrl = TD_OTA_URL, *otaCa = TD_OTA_CA, *otaKey = TD_OTA_PUBLIC_KEY;
    unsigned hueAddressType = TD_HUE_ADDRESS_TYPE;
};

extern DeviceConfig device;
void loadDeviceConfig();
