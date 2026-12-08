#pragma once

#if __has_include("device.local.hpp")
#include "device.local.hpp"
#else
#include "device.local.example.hpp"
#endif

#ifndef TD_PHONE_URL
#define TD_PHONE_URL ""
#endif
#ifndef TD_QUIET_START_MINUTE
#define TD_QUIET_START_MINUTE 1350
#endif
#ifndef TD_QUIET_END_MINUTE
#define TD_QUIET_END_MINUTE 420
#endif
#ifndef TD_WIFI_JOIN_QR
#define TD_WIFI_JOIN_QR ""
#endif

#ifndef TD_SAVE_DEVICE_CONFIG
#define TD_SAVE_DEVICE_CONFIG 0
#endif
#ifndef TD_OTA_URL
#define TD_OTA_URL ""
#endif
#ifndef TD_OTA_CA
#define TD_OTA_CA ""
#endif
#ifndef TD_OTA_PUBLIC_KEY
#define TD_OTA_PUBLIC_KEY ""
#endif
#ifndef TD_RELEASE_SEQUENCE
#define TD_RELEASE_SEQUENCE 0
#endif
