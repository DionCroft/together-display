#include <Arduino.h>
#include <ArduinoJson.h>
#include <Preferences.h>
#include <memory>
#include "device_config.hpp"

DeviceConfig device;
namespace {
constexpr size_t MaxProvisioning = 12000;
constexpr const char *Key = "settings";
JsonDocument saved;
struct Field {
    const char *name;
    const char *DeviceConfig::*member;
};
constexpr Field Fields[] = {
    {"ssid", &DeviceConfig::wifiSsid}, {"wifi_key", &DeviceConfig::wifiPassword},
    {"broker", &DeviceConfig::mqttUri}, {"mqtt_key", &DeviceConfig::mqttPassword},
    {"mqtt_ca", &DeviceConfig::mqttCa}, {"device", &DeviceConfig::id},
    {"board", &DeviceConfig::board}, {"location", &DeviceConfig::location},
    {"person", &DeviceConfig::person}, {"name", &DeviceConfig::name},
    {"partner", &DeviceConfig::partner}, {"partner_name", &DeviceConfig::partnerName},
    {"timezone", &DeviceConfig::timezone}, {"phone_url", &DeviceConfig::phoneUrl},
    {"wifi_qr", &DeviceConfig::wifiQr}, {"quick_one", &DeviceConfig::quickOne},
    {"quick_two", &DeviceConfig::quickTwo}, {"hue_address", &DeviceConfig::hueAddress},
    {"ota_url", &DeviceConfig::otaUrl}, {"ota_ca", &DeviceConfig::otaCa}, {"ota_key", &DeviceConfig::otaKey},
};
}

void loadDeviceConfig() {
    Preferences store;
    if (!store.begin("td-device", !TD_SAVE_DEVICE_CONFIG)) return;
#if TD_SAVE_DEVICE_CONFIG
    JsonDocument provisioning;
    provisioning["schema"] = 1;
    for (const auto &field : Fields) provisioning[field.name] = device.*field.member;
    provisioning["hue_type"] = device.hueAddressType;
    String encoded;
    serializeJson(provisioning, encoded);
    if (provisioning.overflowed() || !encoded.length() || encoded.length() > MaxProvisioning
        || store.putBytes(Key, encoded.c_str(), encoded.length()) != encoded.length())
        Serial.println("Could not save device provisioning");
#else
    const size_t size = store.getBytesLength(Key);
    if (size && size <= MaxProvisioning) {
        std::unique_ptr<char[]> data(new (std::nothrow) char[size]);
        if (data && store.getBytes(Key, data.get(), size) == size
            && !deserializeJson(saved, static_cast<const char *>(data.get()), size)
            && saved["schema"] == 1) {
            for (const auto &field : Fields) {
                if (const char *value = saved[field.name] | static_cast<const char *>(nullptr))
                    device.*field.member = value;
            }
            device.hueAddressType = saved["hue_type"] | device.hueAddressType;
        }
    }
#endif
    store.end();
}
