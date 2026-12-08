#include "lighting.hpp"

#include <NimBLEDevice.h>
#include "device_config.hpp"

namespace {
// Philips Hue community GATT protocol. See firmware/README.md for provenance.
constexpr char ControlService[] = "932c32bd-0000-47a2-835a-a8d455b859dd";
constexpr char Power[] = "932c32bd-0002-47a2-835a-a8d455b859dd";
constexpr char Brightness[] = "932c32bd-0003-47a2-835a-a8d455b859dd";
constexpr char Temperature[] = "932c32bd-0004-47a2-835a-a8d455b859dd";
constexpr char Capability[] = "932c32bd-0001-47a2-835a-a8d455b859dd";

bool usable(NimBLERemoteCharacteristic *c) { return c && c->canRead() && c->canWrite(); }

int littleEndian(const uint8_t *bytes) { return bytes[0] | (int(bytes[1]) << 8); }

void temperatureRange(NimBLERemoteCharacteristic *characteristic, LampState &lamp) {
    if (!characteristic || !characteristic->canRead()) return;
    auto data = characteristic->readValue();
    int minMired = 0, maxMired = 0;
    for (size_t offset = 0; offset + 2 <= data.size();) {
        const auto tag = data.data()[offset++];
        const auto length = data.data()[offset++];
        if (length > data.size() - offset) return;
        if (length == 2 && tag == 1) minMired = littleEndian(data.data() + offset);
        if (length == 2 && tag == 2) maxMired = littleEndian(data.data() + offset);
        offset += length;
    }
    if (minMired >= 100 && maxMired <= 650 && minMired < maxMired) {
        lamp.cool = minMired;
        lamp.warm = maxMired;
    }
}

void metadata(NimBLERemoteService *info, const char *uuid, char (&value)[24]) {
    if (!info) return;
    auto *attr = info->getCharacteristic(uuid);
    if (!attr || !attr->canRead()) return;
    auto data = attr->readValue();
    const size_t length = std::min<size_t>(data.size(), sizeof(value) - 1);
    for (size_t i = 0; i < length; ++i) {
        const auto byte = data.data()[i];
        value[i] = byte >= 32 && byte <= 126 ? char(byte) : '?';
    }
    value[length] = '\0';
}

bool readback(NimBLERemoteCharacteristic *power, NimBLERemoteCharacteristic *brightness,
              NimBLERemoteCharacteristic *temperature, LampState &lamp) {
    auto on = power->readValue();
    if (on.size() != 1 || on.data()[0] > 1) return false;
    lamp.power = on.data()[0] == 1;
    lamp.brightness = 0;
    if (brightness) {
        auto level = brightness->readValue();
        if (level.size() != 1) return false;
        lamp.brightness = constrain((int(level.data()[0]) * 100 + 127) / 254, 1, 100);
    }
    lamp.mired = 0;
    if (temperature) {
        auto color = temperature->readValue();
        if (color.size() != 2) return false;
        const int value = littleEndian(color.data());
        if (value >= lamp.cool && value <= lamp.warm) lamp.mired = value;
    }
    return true;
}
}

void Lighting::begin() {
#if TD_HUE_SIMULATED
    current_.status = LampStatus::Simulation;
    current_.brightness = 75;
    current_.cool = 153;
    current_.warm = 500;
    current_.mired = 300;
#else
    if (!device.hueAddress[0]) return;
    commands_ = xQueueCreate(4, sizeof(Command));
    state_ = xQueueCreate(1, sizeof(LampState));
    current_.status = LampStatus::Unavailable;
    if (commands_ && state_) xTaskCreate(task, "hue", 6144, this, 1, nullptr);
#endif
}

LampState Lighting::state() {
    if (state_) xQueuePeek(state_, &current_, 0);
    return current_;
}

bool Lighting::set(LampControl control, int value) {
    auto lamp = state();
    if (lamp.status == LampStatus::Simulation) {
        if (control == LampControl::Power || control == LampControl::Scene)
            current_.power = value != 0;
        if (control == LampControl::Brightness || control == LampControl::Scene)
            current_.brightness = constrain(value, 1, 100);
        if (control == LampControl::Temperature) current_.mired = constrain(value, lamp.cool, lamp.warm);
        return true;
    }
    if (!commands_ || lamp.status != LampStatus::Connected) return false;
    if ((control == LampControl::Brightness || control == LampControl::Scene) && !lamp.brightness) return false;
    if (control == LampControl::Temperature && (lamp.cool == 0 || value < lamp.cool || value > lamp.warm))
        return false;
    Command command{control, value, millis() + 1500};
    return xQueueSend(commands_, &command, 0) == pdPASS;
}

void Lighting::report(LampState const &lamp) { xQueueOverwrite(state_, &lamp); }
void Lighting::task(void *self) {
    static_cast<Lighting *>(self)->run();
    vTaskDelete(nullptr);
}

void Lighting::run() {
    if (!NimBLEDevice::init("Together Display")) return;
    NimBLEDevice::setSecurityIOCap(BLE_HS_IO_NO_INPUT_OUTPUT);
    NimBLEDevice::setSecurityAuth(true, false, true);
    NimBLEAddress target(device.hueAddress, device.hueAddressType);
    if (target.isNull()) return;
#if TD_HUE_FORGET_BOND
    NimBLEDevice::deleteBond(target);
    Serial.println("Removed configured bulb's local bond. Rebuild with TD_HUE_FORGET_BOND set to 0.");
    return;
#endif
    auto *client = NimBLEDevice::createClient();
    if (!client) return;
    client->setConnectTimeout(4000);
    auto *scan = NimBLEDevice::getScan();
    scan->setActiveScan(false);
    scan->setMaxResults(24);
    unsigned backoff = 2000;
    for (;;) {
        LampState lamp;
        lamp.status = LampStatus::Reconnecting;
        report(lamp);
        auto found = scan->getResults(2200, false);
        bool visible = false;
        for (int index = 0; index < found.getCount(); ++index) {
            const auto *device = found.getDevice(index);
            if (device && device->getAddress() == target) { visible = true; break; }
        }
        scan->clearResults();
        if (visible && client->connect(target) && client->secureConnection() &&
            client->getConnInfo().isEncrypted() && client->getConnInfo().isBonded()) {
            auto *service = client->getService(ControlService);
            if (service) {
                auto *power = service->getCharacteristic(Power);
                auto *brightness = service->getCharacteristic(Brightness);
                auto *temp = service->getCharacteristic(Temperature);
                if (!usable(brightness)) brightness = nullptr;
                if (usable(temp)) temperatureRange(service->getCharacteristic(Capability), lamp);
                if (!lamp.cool) temp = nullptr;
                if (usable(power) && readback(power, brightness, temp, lamp)) {
                    backoff = 2000;
                    auto *info = client->getService("180a");
                    metadata(info, "2a24", lamp.model);
                    metadata(info, "2a28", lamp.firmware);
                    lamp.status = LampStatus::Connected;
                    report(lamp);
                    while (client->isConnected()) {
                        Command cmd{};
                        bool queued = xQueueReceive(commands_, &cmd, pdMS_TO_TICKS(2600)) == pdPASS;
                        if (queued && int32_t(cmd.until - millis()) >= 0 && client->isConnected()) {
                            uint8_t bytes[2] = {uint8_t(cmd.value), uint8_t(cmd.value >> 8)};
                            bool sent = false;
                            if (cmd.control == LampControl::Power)
                                sent = power->writeValue(bytes, 1, true);
                            if (cmd.control == LampControl::Brightness && brightness) {
                                bytes[0] = uint8_t(constrain(cmd.value * 254 / 100, 1, 254));
                                sent = brightness->writeValue(bytes, 1, true);
                            }
                            if (cmd.control == LampControl::Temperature && temp && cmd.value >= lamp.cool && cmd.value <= lamp.warm)
                                sent = temp->writeValue(bytes, 2, true);
                                if (cmd.control == LampControl::Scene && brightness) {
                                  uint8_t level = uint8_t(constrain(cmd.value * 254 / 100, 1, 254));
                                  uint8_t on = 1;
                                  sent = brightness->writeValue(&level, 1, true) && power->writeValue(&on, 1, true);
                              }
                          lamp.commandFailed = !sent;
                        }
                        if (!client->isConnected() || !readback(power, brightness, temp, lamp)) break;
                        report(lamp);
                    }
                }
            }
        }
        if (client->isConnected()) client->disconnect();
        xQueueReset(commands_);  // Never carry lamp writes across links.
        lamp.status = LampStatus::Unavailable;
        report(lamp);
        vTaskDelay(pdMS_TO_TICKS(backoff));
        backoff = min(30000U, backoff * 2);
    }
}
