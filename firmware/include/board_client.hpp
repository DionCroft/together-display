#pragma once

#include <Arduino.h>
#include <ArduinoJson.h>
#include <atomic>
#include <mqtt_client.h>
#include <freertos/queue.h>
#include "photo.hpp"

time_t utcTime(const char *text);
bool clockReady();
String localTime(const char *timestamp);

class BoardClient {
public:
    void begin();
    void tick();
    Photo &photo() { return photo_; }
    void openPhoto(JsonObjectConst note) { photo_.open(note, disk_); }
    bool online() const;
    bool enqueue(const char *operation, const char *value, int64_t revision = 0);
    bool enqueueStatus(unsigned minutes);
    bool enqueueReminder(const char *body, const char *target, unsigned delay);
    JsonObjectConst board() const { return board_.as<JsonObjectConst>(); }
    JsonObjectConst feed() const { return feed_.as<JsonObjectConst>(); }
    JsonArrayConst pending() const { return outbox_.as<JsonArrayConst>(); }
    const String &notice() const { return notice_; }
    unsigned changes() const { return changes_; }
    unsigned feedChanges() const { return feedChanges_; }

private:
    enum class MessageKind { Board, Feed, Result, Heartbeat, Photo };
    struct Incoming { MessageKind kind; String payload; };
    static void event(void *, esp_event_base_t, int32_t, void *);
    void onEvent(esp_mqtt_event_handle_t);
    void receive(Incoming const &);
    bool queueCommand(JsonDocument &command, const char *operation);
    bool save(const char *, JsonDocument const &) const;
    void load(const char *, JsonDocument &, size_t) const;
    void startMqtt();

    String requests_, results_, presence_, boardTopic_, feedTopic_, bridgeStatus_, photoRequest_, photoChunk_;
    Photo photo_;
    JsonDocument board_, feed_, outbox_;
    String rawFeed_, notice_;
    Incoming assembling_{};
    int incomingLength_ = 0;
    QueueHandle_t inbox_ = nullptr;
    esp_mqtt_client_handle_t mqtt_ = nullptr;
    std::atomic<bool> mqttOnline_{false};
    bool disk_ = false;
    bool feedDirty_ = false;
    uint32_t feedSaveAt_ = 0;
    bool ntpStarted_ = false;
    bool heartbeat_ = false;
    uint32_t heartbeatAt_ = 0;
    uint32_t retryAt_ = 0;
    uint32_t retryDelay_ = 1000;
    unsigned changes_ = 0;
    unsigned feedChanges_ = 0;
};
