#ifdef TOGETHER_PANEL_CHECK
#include <Arduino.h>
#include <Wire.h>
#include <lvgl.h>
#include "board.hpp"

namespace {
struct Corner {
    lv_align_t alignment;
    const char *name;
    int x, y;
};
constexpr Corner corners[] = {
    {LV_ALIGN_TOP_LEFT, "Top left", 14, 76},
    {LV_ALIGN_TOP_RIGHT, "Top right", -14, 76},
    {LV_ALIGN_BOTTOM_LEFT, "Bottom left", 14, -14},
    {LV_ALIGN_BOTTOM_RIGHT, "Bottom right", -14, -14},
};
uint32_t previous, lastReport;
unsigned taps = 0, touched = 0;
lv_obj_t *status;
char product[5] = {};

void readTouchId() {
    constexpr uint8_t address = 0x5d;
    Wire.beginTransmission(address);
    Wire.write(0x81);
    Wire.write(0x40);
    if (Wire.endTransmission(false) != 0 || Wire.requestFrom(address, uint8_t(4)) != 4) return;
    for (unsigned i = 0; i < 4; ++i) {
        const char value = Wire.read();
        if (value >= '0' && value <= '9') product[i] = value;
        else break;
    }
}

void report() {
    Serial.printf("Panel ready 480x480 | PSRAM %u bytes | touch I2C 0x5D product %s | corner mask 0x%X | taps %u\n",
                  ESP.getPsramSize(), product[0] ? product : "unread", touched, taps);
}
}

void setup() {
    Serial.begin(115200);
    if (!startBoard()) {
        Serial.println("Panel initialization failed");
        return;
    }
    readTouchId();
    auto *screen = lv_scr_act();
    lv_obj_set_style_bg_color(screen, lv_color_hex(0x11304b), 0);
    status = lv_label_create(screen);
    lv_label_set_text(status, "480 x 480 panel check");
    lv_obj_set_style_text_color(status, lv_color_white(), 0);
    lv_obj_align(status, LV_ALIGN_TOP_MID, 0, 28);
    for (unsigned i = 0; i < 4; ++i) {
        const auto &corner = corners[i];
        auto *button = lv_btn_create(screen);
        auto *caption = lv_label_create(button);
        lv_label_set_text(caption, corner.name);
        lv_obj_set_size(button, 116, 62);
        lv_obj_align(button, corner.alignment, corner.x, corner.y);
        lv_obj_center(caption);
        lv_obj_add_event_cb(button, [](lv_event_t *event) {
            auto index = reinterpret_cast<uintptr_t>(lv_event_get_user_data(event));
            touched |= 1U << index;
            ++taps;
            lv_label_set_text_fmt(status, "Touch count: %u", taps);
            Serial.printf("Touch: %s\n", corners[index].name);
            report();
        }, LV_EVENT_CLICKED, reinterpret_cast<void *>(static_cast<uintptr_t>(i)));
    }
    constexpr uint32_t rgb[] = {0xff0000, 0x00ff00, 0x0000ff};
    for (unsigned i = 0; i < 3; ++i) {
        auto *bar = lv_obj_create(screen);
        lv_obj_set_size(bar, 108, 100);
        lv_obj_set_style_radius(bar, 0, 0);
        lv_obj_set_style_border_width(bar, 0, 0);
        lv_obj_set_style_bg_color(bar, lv_color_hex(rgb[i]), 0);
        lv_obj_clear_flag(bar, LV_OBJ_FLAG_SCROLLABLE);
        lv_obj_align(bar, LV_ALIGN_CENTER, (int(i) - 1) * 112, 0);
    }
    previous = lastReport = millis();
    report();
}

void loop() {
    if (!lv_disp_get_default()) { delay(1000); return; }
    const auto now = millis();
    lv_tick_inc(now - previous);
    previous = now;
    if (now - lastReport >= 3000) {
        lastReport = now;
        report();
    }
    lv_timer_handler();
    delay(5);
}
#endif
