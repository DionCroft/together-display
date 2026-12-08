#pragma once

// Copy to device.local.hpp, then build separately with each display's settings.
#define TD_WIFI_SSID ""
#define TD_WIFI_PASSWORD ""
#define TD_MQTT_URI "mqtts://mqtt.example.net:8883"
#define TD_MQTT_PASSWORD ""
#define TD_MQTT_CA ""  // Trusted root PEM as a C++ raw string, with final newline.
#define TD_DEVICE "display-a"
#define TD_BOARD "shared-board"
#define TD_LOCATION "location-a"
#define TD_PERSON "person-a"
#define TD_NAME "Person A"
#define TD_PARTNER "person-b"
#define TD_PARTNER_NAME "Person B"
#define TD_TIMEZONE "GMT0BST,M3.5.0/1,M10.5.0"  // POSIX TZ for Europe/London.
#define TD_PHONE_URL ""  // Private LAN note-form link from the bridge configuration.
#define TD_WIFI_JOIN_QR ""  // Optional complete WIFI: payload for joining guest Wi-Fi by phone.
#define TD_QUICK_ONE "Home by seven"
#define TD_QUICK_TWO "Thinking of you"
#define TD_HUE_ADDRESS ""  // Exact address discovered in commissioning, no wildcard.
#define TD_HUE_ADDRESS_TYPE 1  // 0 public, 1 random; record during commissioning.
#define TD_HUE_SIMULATED 0  // Explicit labelled lamp simulation, no hardware commands.
#define TD_FORMAT_STORAGE_IF_MISSING 0  // Set to 1 only on a fresh device, then restore to 0.
#define TD_HUE_FORGET_BOND 0  // One-time local bond removal and no BLE control that boot.

#define TD_SAVE_DEVICE_CONFIG 0  // Use 1 for a one-time USB provisioning build.
#define TD_OTA_URL ""          // HTTPS URL of the signed release manifest.
#define TD_OTA_CA ""           // Root PEM bundle for the manifest and release download hosts.
#define TD_OTA_PUBLIC_KEY ""   // PEM ECDSA P-256 verification key.
