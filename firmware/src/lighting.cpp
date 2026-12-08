#include "lighting.hpp"

#include <NimBLEDevice.h>
#include <Preferences.h>
#include "device_config.hpp"

namespace {
// Philips Hue community GATT protocol. See firmware/README.md for provenance.
constexpr char ControlService[] = "932c32bd-0000-47a2-835a-a8d455b859dd";
constexpr char Power[] = "932c32bd-0002-47a2-835a-a8d455b859dd";
constexpr char Brightness[] = "932c32bd-0003-47a2-835a-a8d455b859dd";
constexpr char Temperature[] = "932c32bd-0004-47a2-835a-a8d455b859dd";
constexpr char Capability[] = "932c32bd-0001-47a2-835a-a8d455b859dd";
constexpr uint16_t HueAdvertisement = 0xfe0f;
constexpr auto PreferencesNamespace = "td-hue";
constexpr auto AddressKey = "bulb";

struct StoredAddress {
    char address[18]{};
    uint8_t type = 0;
};

NimBLEAddress savedBulb() {
    Preferences preferences;
    StoredAddress saved;
    if (preferences.begin(PreferencesNamespace, true)
        && preferences.getBytesLength(AddressKey) == sizeof saved
        && preferences.getBytes(AddressKey, &saved, sizeof saved) == sizeof saved
        && saved.address[sizeof saved.address - 1] == '\0' && saved.type <= BLE_ADDR_RANDOM) {
        NimBLEAddress bulb(saved.address, saved.type);
        if (!bulb.isNull()) return bulb;
    }
    return *device.hueAddress ? NimBLEAddress(device.hueAddress, device.hueAddressType) : NimBLEAddress{};
}

bool rememberBulb(const NimBLEAddress &bulb) {
    StoredAddress record;
    strlcpy(record.address, bulb.toString().c_str(), sizeof record.address);
    record.type = bulb.getType();
    Preferences preferences;
    return preferences.begin(PreferencesNamespace, false)
        && preferences.putBytes(AddressKey, &record, sizeof record) == sizeof record;
}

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

struct Connection {
    NimBLERemoteCharacteristic *power = nullptr;
    NimBLERemoteCharacteristic *brightness = nullptr;
    NimBLERemoteCharacteristic *temperature = nullptr;
    LampState lamp;
};

bool openBulbLink(NimBLEClient &client, const NimBLEAddress &bulb, bool commissioning) {
    constexpr int EstablishmentFailed = BLE_HS_ERR_HCI_BASE + BLE_ERR_CONN_ESTABLISHMENT;
    const unsigned attempts = commissioning ? 3 : 1;
    for (unsigned attempt = 1; attempt <= attempts; ++attempt) {
        // Hue lamp controls and device metadata fit the default ATT MTU.
        if (client.connect(bulb, true, false, false)) return true;
        const int error = client.getLastError();
        if (commissioning)
            Serial.printf("Hue BLE connection attempt %u/%u failed (%d)\n", attempt, attempts, error);
        // This worker owns the BLE central. Clear an unfinished attempt before
        // retrying so the controller can accept a new connection request.
        if (error == BLE_HS_EALREADY) client.cancelConnect();
        else if (error != EstablishmentFailed && error != BLE_HS_ETIMEOUT) break;
        if (attempt == attempts) break;
        vTaskDelay(pdMS_TO_TICKS(600));
    }
    return false;
}

HueSetupStatus connectBulb(NimBLEClient &client, const NimBLEAddress &bulb, Connection &link,
                           bool commissioning = false) {
    if (!openBulbLink(client, bulb, commissioning)) return HueSetupStatus::ConnectionFailed;
    auto *service = client.getService(ControlService);
    if (!service) {
        if (commissioning) Serial.println("Hue control service not found");
        return HueSetupStatus::LampUnreadable;
    }
    const auto security = client.getConnInfo();
    if (!security.isEncrypted() || !security.isBonded()) client.secureConnection();
    const auto bonded = client.getConnInfo();
    if (!bonded.isEncrypted() || !bonded.isBonded()) {
        if (commissioning) Serial.printf("Hue encrypted bond rejected (%d)\n", client.getLastError());
        return HueSetupStatus::BondRejected;
    }
    link.power = service->getCharacteristic(Power);
    link.brightness = service->getCharacteristic(Brightness);
    link.temperature = service->getCharacteristic(Temperature);
    if (!usable(link.brightness)) link.brightness = nullptr;
    if (usable(link.temperature)) temperatureRange(service->getCharacteristic(Capability), link.lamp);
    if (!link.lamp.cool) link.temperature = nullptr;
    if (!usable(link.power) || !readback(link.power, link.brightness, link.temperature, link.lamp)) {
        if (commissioning) Serial.println("Hue lamp state could not be read");
        return HueSetupStatus::LampUnreadable;
    }
    auto *info = client.getService("180a");
    metadata(info, "2a24", link.lamp.model);
    metadata(info, "2a28", link.lamp.firmware);
    if (!link.lamp.firmware[0]) metadata(info, "2a26", link.lamp.firmware);
    return HueSetupStatus::Idle;
}

void findBulbs(NimBLEScan &scan, HueSetup &setup, NimBLEAddress (&candidates)[MaxHueCandidates]) {
    const auto result = scan.getResults(4200, false);
    for (int i = 0; i < result.getCount() && setup.count < MaxHueCandidates; ++i) {
        const auto *advert = result.getDevice(i);
        const NimBLEUUID identifier(HueAdvertisement);
        if (!advert || !advert->isConnectable()
            || (!advert->isAdvertisingService(identifier) && advert->getServiceData(identifier).empty()
                && !advert->isAdvertisingService(NimBLEUUID(ControlService)))) continue;

        const unsigned index = setup.count++;
        candidates[index] = advert->getAddress();
        auto name = advert->getName();
        for (char &ch : name) {
            if (static_cast<unsigned char>(ch) < 32 || static_cast<unsigned char>(ch) > 126) ch = '?';
        }
        const auto address = candidates[index].toString();
        snprintf(setup.names[index], sizeof setup.names[index], "%.23s %s",
                 name.empty() ? "Hue bulb" : name.c_str(), address.c_str() + 12);
    }
    scan.clearResults();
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
    commands_ = xQueueCreate(4, sizeof(Command));
    state_ = xQueueCreate(1, sizeof(LampState));
    setupRequests_ = xQueueCreate(1, sizeof(SetupRequest));
    setupStatus_ = xQueueCreate(1, sizeof(HueSetup));
    if (!savedBulb().isNull()) {
        current_.status = LampStatus::Unavailable;
        startWorker();
    }
#endif
}

bool Lighting::startWorker() {
    if (workerStarted_) return true;
    if (!commands_ || !state_ || !setupRequests_ || !setupStatus_) return false;
    workerStarted_ = true;
    if (xTaskCreate(task, "hue", 6144, this, 1, nullptr) == pdPASS) return true;
    workerStarted_ = false;
    return false;
}

HueSetup Lighting::setupState() {
    HueSetup setup;
    if (setupStatus_) xQueuePeek(setupStatus_, &setup, 0);
    return setup;
}

bool Lighting::scanHue() {
    if (!startWorker()) return false;
    SetupRequest request{SetupAction::Scan, 0, 0};
    return xQueueSend(setupRequests_, &request, 0) == pdPASS;
}

bool Lighting::pairHue(unsigned index, uint32_t scan) {
    if (!setupRequests_) return false;
    SetupRequest request{SetupAction::Pair, index, scan};
    return xQueueSend(setupRequests_, &request, 0) == pdPASS;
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
    auto &lighting = *static_cast<Lighting *>(self);
    lighting.run();
    lighting.workerStarted_ = false;
    vTaskDelete(nullptr);
}

void Lighting::run() {
    HueSetup setup;
    const auto showSetup = [&](HueSetupStatus status) {
        setup.status = status;
        xQueueOverwrite(setupStatus_, &setup);
    };
    if (!NimBLEDevice::init("Together Display")) {
        showSetup(HueSetupStatus::BluetoothUnavailable);
        return;
    }
    NimBLEDevice::setSecurityIOCap(BLE_HS_IO_NO_INPUT_OUTPUT);
    NimBLEDevice::setSecurityAuth(true, false, true);
    auto target = savedBulb();
#if TD_HUE_FORGET_BOND
    if (!target.isNull()) {
        NimBLEDevice::deleteBond(target);
        Serial.println("Removed configured bulb's local bond. Rebuild with TD_HUE_FORGET_BOND set to 0.");
        return;
    }
#endif
    auto *client = NimBLEDevice::createClient();
    if (!client) {
        showSetup(HueSetupStatus::BluetoothUnavailable);
        return;
    }
    client->setConnectTimeout(5000);
    auto *scan = NimBLEDevice::getScan();
    scan->setActiveScan(true);
    scan->setMaxResults(48);
    unsigned backoff = 2000;
    SetupRequest request{};
    bool scanRequested = false;
    for (;;) {
        Connection link;
        bool connected = false;
        if (scanRequested) {
            NimBLEAddress candidates[MaxHueCandidates];
            setup.count = 0;
            ++setup.scan;
            showSetup(HueSetupStatus::Scanning);
            findBulbs(*scan, setup, candidates);
            Serial.printf("Hue scan found %u candidate(s)\n", setup.count);
            if (!setup.count) {
                showSetup(HueSetupStatus::NotFound);
            } else {
                showSetup(HueSetupStatus::Choose);
                if (xQueueReceive(setupRequests_, &request, pdMS_TO_TICKS(120000)) == pdPASS
                    && request.action == SetupAction::Pair && request.scan == setup.scan
                    && request.index < setup.count) {
                    showSetup(HueSetupStatus::Pairing);
                    const auto picked = candidates[request.index];
                    const bool bondedBefore = NimBLEDevice::isBonded(picked);
                    const auto result = connectBulb(*client, picked, link, true);
                    if (result == HueSetupStatus::Idle) {
                        connected = rememberBulb(picked);
                        if (connected) {
                            if (!target.isNull() && target != picked) NimBLEDevice::deleteBond(target);
                            target = picked;
                            showSetup(HueSetupStatus::Idle);
                            Serial.println("Hue pairing saved on this display");
                        } else {
                            showSetup(HueSetupStatus::StorageError);
                        }
                    } else {
                        showSetup(result);
                    }
                    if (!connected && !bondedBefore) {
                        const auto identity = client->isConnected() ? client->getConnInfo().getIdAddress() : picked;
                        if (client->isConnected()) client->disconnect();
                        NimBLEDevice::deleteBond(identity);
                    }
                } else {
                    showSetup(HueSetupStatus::SelectionExpired);
                }
            }
        } else if (!target.isNull()) {
            link.lamp.status = LampStatus::Reconnecting;
            report(link.lamp);
            connected = connectBulb(*client, target, link) == HueSetupStatus::Idle;
        }

        if (connected) {
            auto &lamp = link.lamp;
            backoff = 2000;
            lamp.status = LampStatus::Connected;
            report(lamp);
            Serial.printf("Hue connected | Model %s | Firmware %s\n",
                          lamp.model[0] ? lamp.model : "unknown", lamp.firmware[0] ? lamp.firmware : "unknown");
            while (client->isConnected() && !xQueuePeek(setupRequests_, &request, 0)) {
                Command cmd{};
                const bool queued = xQueueReceive(commands_, &cmd, pdMS_TO_TICKS(2000)) == pdPASS;
                const bool send = queued && int32_t(cmd.until - millis()) >= 0 && client->isConnected();
                if (send) {
                    uint8_t bytes[2] = {uint8_t(cmd.value), uint8_t(cmd.value >> 8)};
                    bool sent = false;
                    if (cmd.control == LampControl::Power)
                        sent = link.power->writeValue(bytes, 1, true);
                    if (cmd.control == LampControl::Brightness && link.brightness) {
                        bytes[0] = uint8_t(constrain(cmd.value * 254 / 100, 1, 254));
                        sent = link.brightness->writeValue(bytes, 1, true);
                    }
                    if (cmd.control == LampControl::Temperature && link.temperature
                        && cmd.value >= lamp.cool && cmd.value <= lamp.warm)
                        sent = link.temperature->writeValue(bytes, 2, true);
                    if (cmd.control == LampControl::Scene && link.brightness) {
                        uint8_t level = uint8_t(constrain(cmd.value * 254 / 100, 1, 254));
                        uint8_t on = 1;
                        sent = link.brightness->writeValue(&level, 1, true) && link.power->writeValue(&on, 1, true);
                    }
                    lamp.commandFailed = !sent;
                }
                if (!client->isConnected() || !readback(link.power, link.brightness, link.temperature, lamp)) break;
                if (send && !lamp.commandFailed)
                    Serial.printf("Hue readback | Power %s | Brightness %d%% | Temperature %d mired\n",
                                  lamp.power ? "on" : "off", lamp.brightness, lamp.mired);
                report(lamp);
            }
        }
        if (client->isConnected()) client->disconnect();
        xQueueReset(commands_);  // Never carry lamp writes across links.
        LampState disconnected;
        disconnected.status = target.isNull() ? LampStatus::Unconfigured : LampStatus::Unavailable;
        report(disconnected);
        const auto wait = target.isNull() ? portMAX_DELAY : pdMS_TO_TICKS(backoff);
        scanRequested = xQueueReceive(setupRequests_, &request, wait) == pdPASS && request.action == SetupAction::Scan;
        backoff = min(30000U, backoff * 2);
    }
}
