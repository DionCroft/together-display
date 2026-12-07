#ifdef TOGETHER_PANEL_CHECK
#include <Arduino.h>
#include <lvgl.h>
#include "board.hpp"

namespace {
unsigned taps = 0;
uint32_t previous;
}

void setup() {
    Serial.begin(115200);
    if (!startBoard()) {
        Serial.println("Panel initialization failed");
        return;
    }
    auto *screen = lv_scr_act();
    lv_obj_set_style_bg_color(screen, lv_color_hex(0x11304b), 0);
    auto *label = lv_label_create(screen);
    lv_label_set_text(label, "480 x 480 panel check");
    lv_obj_set_style_text_color(label, lv_color_white(), 0);
    lv_obj_align(label, LV_ALIGN_TOP_MID, 0, 28);
    for (auto align : {LV_ALIGN_TOP_LEFT, LV_ALIGN_TOP_RIGHT, LV_ALIGN_BOTTOM_LEFT, LV_ALIGN_BOTTOM_RIGHT}) {
        auto *button = lv_btn_create(screen);
        auto *caption = lv_label_create(button);
        lv_label_set_text(caption, "Tap");
        lv_obj_set_size(button, 90, 62);
        int x = (align == LV_ALIGN_TOP_LEFT || align == LV_ALIGN_BOTTOM_LEFT) ? 14 : -14;
        int y = (align == LV_ALIGN_TOP_LEFT || align == LV_ALIGN_TOP_RIGHT) ? 76 : -14;
        lv_obj_align(button, align, x, y);
        lv_obj_center(caption);
        lv_obj_add_event_cb(button, [](lv_event_t *e) {
            ++taps;
            lv_label_set_text_fmt(static_cast<lv_obj_t *>(lv_event_get_user_data(e)), "Touch count: %u", taps);
        }, LV_EVENT_CLICKED, label);
    }
    previous = millis();
}

void loop() {
    if (!lv_disp_get_default()) { delay(1000); return; }
    const auto now = millis();
    lv_tick_inc(now - previous);
    previous = now;
    lv_timer_handler();
    delay(5);
}
#endif
