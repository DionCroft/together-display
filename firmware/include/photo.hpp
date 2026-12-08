#pragma once

#include <Arduino.h>
#include <ArduinoJson.h>
#include <FS.h>
#include <lvgl.h>
#include <mqtt_client.h>

class Photo {
public:
    void open(JsonObjectConst note, bool storageReady);
    void close();
    void receive(JsonObjectConst chunk);
    void tick(esp_mqtt_client_handle_t, const char *topic, bool online);
    const char *status() const { return status_; }
    const char *id() const { return id_.c_str(); }
    bool loading() const { return loading_; }
    bool ready() const { return ready_; }
    const lv_img_dsc_t *image();
private:
    void fail(const char *);
    bool validate(const char *) const;
    String id_, hash_;
    fs::File stage_;
    lv_img_dsc_t image_{};
    size_t size_ = 0, received_ = 0;
    uint32_t retryAt_ = 0;
    unsigned attempts_ = 0;
    bool loading_ = false, ready_ = false;
    const char *status_ = "";
};
