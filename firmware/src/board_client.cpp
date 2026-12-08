#include "board_client.hpp"

#include <LittleFS.h>
#include <lvgl.h>
#include <WiFi.h>
#include <esp_system.h>
#include <strings.h>
#include <new>
#include "device_config.hpp"

namespace {
constexpr int MaxSnapshot = 16384;
constexpr int MaxResult = 2048;
constexpr int MaxOutbox = 8;
constexpr char BoardPath[] = "/board.json";
constexpr char FeedPath[] = "/feed.json";
constexpr char OutboxPath[] = "/outbox.json";
constexpr char Offline[] = "{\"schema_version\":1,\"online\":false}";
constexpr char Online[] = "{\"schema_version\":1,\"online\":true}";

String requestId() {
    uint8_t bytes[16];
    esp_fill_random(bytes, sizeof(bytes));
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    char id[37];
    char *next = id;
    for (unsigned index = 0; index < sizeof(bytes); ++index) {
        if (index == 4 || index == 6 || index == 8 || index == 10) *next++ = '-';
        sprintf(next, "%02x", bytes[index]);
        next += 2;
    }
    return id;
}
}

bool clockReady() { return time(nullptr) >= 1735689600; }

time_t utcTime(const char *text) {
    struct tm value {};
    if (!text || strlen(text) != 20 || !strptime(text, "%Y-%m-%dT%H:%M:%SZ", &value)) return 0;
    // UTC conversion without changing the process's configured local timezone.
    int year = value.tm_year + 1900;
    const int month = value.tm_mon + 1;
    year -= month <= 2;
    const int era = year / 400;
    const int yearOfEra = year - era * 400;
    const int dayOfYear = (153 * (month + (month > 2 ? -3 : 9)) + 2) / 5 + value.tm_mday - 1;
    const int days = era * 146097 + yearOfEra * 365 + yearOfEra / 4 - yearOfEra / 100 + dayOfYear - 719468;
    return time_t(int64_t(days) * 86400 + value.tm_hour * 3600 + value.tm_min * 60 + value.tm_sec);
}

String localTime(const char *timestamp) {
    const auto utc = utcTime(timestamp);
    if (!utc) return "Time unavailable";
    struct tm value {};
    if (!localtime_r(&utc, &value)) return String(timestamp);
    char rendered[32];
    if (!strftime(rendered, sizeof(rendered), "%d %b %H:%M %Z", &value)) return String(timestamp);
    return rendered;
}

void BoardClient::begin() {
    feedSaveAt_ = millis();
    setenv("TZ", device.timezone, 1);
    tzset();
    const String devicePath = String("together/v1/devices/") + device.id + "/";
    requests_ = devicePath + "requests";
    results_ = devicePath + "results";
    presence_ = devicePath + "availability";
    photoRequest_ = devicePath + "photo-request";
    photoChunk_ = devicePath + "photo-chunk";
    boardTopic_ = String("together/v1/boards/") + device.board + "/snapshot";
    bridgeStatus_ = String("together/v1/boards/") + device.board + "/availability";
    feedTopic_ = String("together/v1/feeds/") + device.location + "/snapshot";
    // Auto-format only when explicitly requested during initial provisioning.
#if TD_FORMAT_STORAGE_IF_MISSING
    disk_ = LittleFS.begin(true);
#else
    disk_ = LittleFS.begin(false);
#endif
    if (disk_) {
        load(BoardPath, board_, MaxSnapshot);
        load(FeedPath, feed_, MaxSnapshot);
        if (strcmp(board_["board_id"] | "", device.board) != 0) board_.clear();
        if (strcmp(feed_["location_id"] | "", device.location) != 0) feed_.clear();
        else serializeJson(feed_, rawFeed_);
        load(OutboxPath, outbox_, MaxSnapshot);
        if (outbox_.size() > MaxOutbox || !outbox_.is<JsonArray>()) outbox_.clear();
        for (auto item : outbox_.as<JsonArrayConst>()) {
            if (strcmp(item["device_id"] | "", device.id) || strcmp(item["board_id"] | "", device.board)) {
                outbox_.clear();
                break;
            }
        }
    } else notice_ = "Storage unavailable";
    if (!outbox_.is<JsonArray>()) outbox_.to<JsonArray>();
    inbox_ = xQueueCreate(6, sizeof(Incoming *));
    if (device.wifiSsid[0]) {
        WiFi.persistent(false);
        WiFi.mode(WIFI_STA);
        WiFi.setAutoReconnect(true);
        WiFi.begin(device.wifiSsid, device.wifiPassword);
    }
}

void BoardClient::load(const char *path, JsonDocument &doc, size_t limit) const {
    File file = LittleFS.open(path, "r");
    if (file && file.size() <= limit && deserializeJson(doc, file, DeserializationOption::NestingLimit(8)))
        doc.clear();
}

bool BoardClient::save(const char *path, JsonDocument const &doc) const {
    if (!disk_) return false;
    String temporary = String(path) + ".tmp";
    File file = LittleFS.open(temporary, "w");
    if (!file) return false;
    const size_t expected = measureJson(doc);
    const size_t written = serializeJson(doc, file);
    // Arduino's VFS uses buffered stdio. Check the on-disk size after flushing.
    file.flush();
    const bool complete = written == expected && file.size() == expected;
    file.close();
    if (complete && LittleFS.rename(temporary, path)) return true;
    LittleFS.remove(temporary);
    return false;
}

bool BoardClient::online() const {
    return mqttOnline_.load() && heartbeat_ && uint32_t(millis() - heartbeatAt_) < 16000;
}

void BoardClient::startMqtt() {
    if (!inbox_ || !*device.mqttPassword || !*device.mqttCa || !String(device.mqttUri).startsWith("mqtts://")) return;
    esp_mqtt_client_config_t cfg {};
    cfg.uri = device.mqttUri;
    cfg.client_id = device.id;
    cfg.username = device.id;
    cfg.password = device.mqttPassword;
    cfg.cert_pem = device.mqttCa;
    cfg.lwt_topic = presence_.c_str();
    cfg.lwt_msg = Offline;
    cfg.lwt_qos = 1;
    cfg.lwt_retain = 1;
    cfg.keepalive = 15;
    cfg.buffer_size = 2048;
    cfg.reconnect_timeout_ms = 5000;
    cfg.network_timeout_ms = 5000;
    mqtt_ = esp_mqtt_client_init(&cfg);
    if (mqtt_) {
        esp_mqtt_client_register_event(mqtt_, MQTT_EVENT_ANY, event, this);
        if (esp_mqtt_client_start(mqtt_) != ESP_OK) {
            esp_mqtt_client_destroy(mqtt_);
            mqtt_ = nullptr;
        }
    }
}

void BoardClient::event(void *self, esp_event_base_t, int32_t, void *eventData) {
    static_cast<BoardClient *>(self)->onEvent(static_cast<esp_mqtt_event_handle_t>(eventData));
}

void BoardClient::onEvent(esp_mqtt_event_handle_t event) {
    if (event->event_id == MQTT_EVENT_CONNECTED) {
        mqttOnline_ = true;
        for (const auto *topic : {&results_, &boardTopic_, &bridgeStatus_, &feedTopic_, &photoChunk_})
            esp_mqtt_client_subscribe(event->client, topic->c_str(), 1);
        esp_mqtt_client_enqueue(event->client, presence_.c_str(), Online, 0, 1, 1, true);
    } else if (event->event_id == MQTT_EVENT_DISCONNECTED) {
        mqttOnline_ = false;
        incomingLength_ = 0;
    } else if (event->event_id == MQTT_EVENT_DATA) {
        if (event->current_data_offset == 0) {
            incomingLength_ = event->total_data_len;
            assembling_.payload = "";
            String topic;
            if (event->topic_len < 128) topic.concat(event->topic, event->topic_len);
            if (topic == boardTopic_) assembling_.kind = MessageKind::Board;
            else if (topic == feedTopic_) assembling_.kind = MessageKind::Feed;
            else if (topic == bridgeStatus_) assembling_.kind = MessageKind::Heartbeat;
            else if (topic == results_) assembling_.kind = MessageKind::Result;
            else if (topic == photoChunk_) assembling_.kind = MessageKind::Photo;
            else incomingLength_ = 0;
            const int limit = (topic == boardTopic_ || topic == feedTopic_) ? MaxSnapshot
                : topic == photoChunk_ ? 3072 : MaxResult;
            if (incomingLength_ <= 0 || incomingLength_ > limit ||
                !assembling_.payload.reserve(incomingLength_)) incomingLength_ = 0;
        }
        if (incomingLength_ <= 0 || event->data_len < 0 ||
            event->current_data_offset != int(assembling_.payload.length()) ||
            event->data_len > incomingLength_ - event->current_data_offset) return;
        if (!assembling_.payload.concat(event->data, event->data_len)) { incomingLength_ = 0; return; }
        if (int(assembling_.payload.length()) == incomingLength_) {
            auto *packet = new (std::nothrow) Incoming(std::move(assembling_));
            if (packet && xQueueSend(inbox_, &packet, 0) != pdPASS) delete packet;
            incomingLength_ = 0;
        }
    }
}

void BoardClient::receive(Incoming const &incoming) {
    if (incoming.kind == MessageKind::Feed && incoming.payload == rawFeed_) return;
    JsonDocument data;
    if (deserializeJson(data, incoming.payload, DeserializationOption::NestingLimit(8)) ||
        (data["schema_version"] | 0) != 1) return;
    switch (incoming.kind) {
    case MessageKind::Photo:
        photo_.receive(data.as<JsonObjectConst>());
        break;
    case MessageKind::Heartbeat: {
        time_t at = utcTime(data["at"] | "");
        heartbeat_ = data["online"] == true && at && llabs(int64_t(time(nullptr) - at)) < 20;
        heartbeatAt_ = millis();
        break;
    }
    case MessageKind::Board:
        if (strcmp(data["board_id"] | "", device.board) == 0 && data["notes"].is<JsonArray>() &&
            data["notes"].size() <= 12 && (data["revision"] | int64_t(-1)) > (board_["revision"] | int64_t(-1))) {
            board_ = std::move(data);
            if (!save(BoardPath, board_)) notice_ = "Could not save board cache";
            ++changes_;
        }
        break;
    case MessageKind::Feed:
        if (strcmp(data["location_id"] | "", device.location) == 0) {
            feed_ = std::move(data);
            rawFeed_ = incoming.payload;
            feedDirty_ = disk_;
            ++feedChanges_;
        }
        break;
    case MessageKind::Result: {
        const char *id = data["request_id"] | "";
        if (!*id || strcmp(id, outbox_[0]["request_id"] | "")) break;
        const char *status = data["status"] | "";
        const bool accepted = strcmp(status, "accepted") == 0;
        if (!accepted && strcmp(status, "rejected")) break;
        JsonDocument updated = outbox_;
        if (updated.overflowed() || updated.size() != outbox_.size()) {
            notice_ = "Result received. Local memory unavailable";
            ++changes_;
            break;
        }
        updated.as<JsonArray>().remove(0);
        if (save(OutboxPath, updated)) {
            outbox_ = std::move(updated);
            notice_ = accepted ? String("Server accepted") : String("Failed: ") + (data["error"] | "rejected");
            retryAt_ = millis();
            retryDelay_ = 1000;
        } else notice_ = "Result saved on server. Local storage unavailable";
        ++changes_;
        break;
    }
    }
}

bool BoardClient::enqueue(const char *operation, const char *value, int64_t revision) {
    const bool create = strcmp(operation, "note.create") == 0;
    if (create && (!*value || strlen(value) > 640 || _lv_txt_get_encoded_length(value) > 160)) {
        ++changes_;
        notice_ = "Enter a note of up to 160 characters";
        return false;
    }
    JsonDocument command;
    command[create ? "body" : "note_id"] = String(value);
    if (revision) command["expected_revision"] = revision;
    return queueCommand(command, operation);
}

bool BoardClient::enqueueStatus(unsigned minutes) {
    JsonDocument command;
    command["minutes"] = minutes;
    return queueCommand(command, "status.set");
}

bool BoardClient::enqueueReminder(const char *body, const char *target, unsigned delay) {
    if (!*body || strlen(body) > 320 || _lv_txt_get_encoded_length(body) > 80) {
        ++changes_;
        notice_ = "Enter a reminder of up to 80 characters";
        return false;
    }
    JsonDocument command;
    command["body"] = String(body);
    command["target"] = target;
    command["delay_minutes"] = delay;
    return queueCommand(command, "reminder.create");
}

bool BoardClient::queueCommand(JsonDocument &command, const char *operation) {
    ++changes_;
    if (outbox_.size() >= MaxOutbox) { notice_ = "Offline queue full"; return false; }
    auto request = command.as<JsonObject>();
    request["schema_version"] = 1;
    request["request_id"] = requestId();
    request["device_id"] = String(device.id);
    request["board_id"] = String(device.board);
    request["operation"] = operation;
    auto array = outbox_.as<JsonArray>();
    const auto count = array.size();
    if (command.overflowed() || !array.add(command.as<JsonObjectConst>())) {
        if (array.size() > count) array.remove(count);
        notice_ = "Not enough memory to queue";
        return false;
    }
    if (outbox_.overflowed() || !save(OutboxPath, outbox_)) {
        array.remove(array.size() - 1);
        notice_ = "Could not save request";
        return false;
    }
    notice_ = "Queued for server";
    return true;
}

void BoardClient::tick() {
    const uint32_t now = millis();
    if (inbox_) {
        Incoming *message = nullptr;
        while (xQueueReceive(inbox_, &message, 0) == pdPASS) {
            receive(*message);
            delete message;
        }
    }
    // Arrival predictions refresh much more often than the disk cache needs.
    if (feedDirty_ && int32_t(now - feedSaveAt_) >= 0) {
        feedDirty_ = !save(FeedPath, feed_);
        feedSaveAt_ = now + 300000;
    }
    if (WiFi.status() == WL_CONNECTED) {
        if (!ntpStarted_) {
            configTzTime(device.timezone, "pool.ntp.org", "time.cloudflare.com");
            ntpStarted_ = true;
        }
        if (!mqtt_ && clockReady()) startMqtt();
    }
    if (!mqttOnline_) heartbeat_ = false;
    photo_.tick(mqtt_, photoRequest_.c_str(), online());
    if (online() && outbox_.size() && int32_t(now - retryAt_) >= 0) {
        String payload;
        serializeJson(outbox_[0], payload);
        esp_mqtt_client_enqueue(mqtt_, requests_.c_str(), payload.c_str(), payload.length(), 1, 0, true);
        retryAt_ = now + retryDelay_;
        retryDelay_ = min(retryDelay_ * 2, uint32_t(16000));
    }
}
