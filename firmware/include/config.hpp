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
