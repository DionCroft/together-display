#include <Arduino.h>
#include <lvgl.h>
#include "board.hpp"

#ifdef TOGETHER_GUITION_4848S040
#include <Arduino_GFX_Library.h>
#include <TAMC_GT911.h>
#include <Wire.h>
#endif

namespace {
constexpr int Width = 480;
constexpr int Height = 480;
constexpr int Rows = 16;
lv_color_t pixels[Width * Rows];
lv_disp_draw_buf_t buffer;
lv_disp_drv_t displayDriver;

#ifdef TOGETHER_GUITION_4848S040
// Guition 4.0_LvglWidgets vendor demo. Confirm PCB and LCD flex before flashing.
constexpr int Backlight = 38;
constexpr int Pwm = 0;
Arduino_ESP32RGBPanel bus(
    39 /* CS */, 48 /* SCK */, 47 /* SDA */,
    18 /* DE */, 17 /* VSYNC */, 16 /* HSYNC */, 21 /* PCLK */,
    11, 12, 13, 14, 0 /* red */, 8, 20, 3, 46, 9, 10 /* green */,
    4, 5, 6, 7, 15 /* blue */);
Arduino_ST7701_RGBPanel panel(&bus, GFX_NOT_DEFINED, 0, true, Width, Height,
    st7701_type1_init_operations, sizeof(st7701_type1_init_operations), true,
    10, 8, 50 /* horizontal front/pulse/back */, 10, 8, 20 /* vertical */);
TAMC_GT911 touch(19, 45, -1, -1, Width, Height);
lv_indev_drv_t inputDriver;

void touchRead(lv_indev_drv_t *, lv_indev_data_t *data) {
    touch.read();
    data->state = touch.isTouched ? LV_INDEV_STATE_PR : LV_INDEV_STATE_REL;
    if (touch.isTouched) {
        data->point.x = constrain(map(touch.points[0].x, Width, 0, 0, Width - 1), 0, Width - 1);
        data->point.y = constrain(map(touch.points[0].y, Height, 0, 0, Height - 1), 0, Height - 1);
    }
}
#endif

void flush(lv_disp_drv_t *driver, const lv_area_t *area, lv_color_t *colors) {
#ifdef TOGETHER_GUITION_4848S040
    panel.draw16bitRGBBitmap(area->x1, area->y1, &colors->full,
                            lv_area_get_width(area), lv_area_get_height(area));
#else
    (void)area;
    (void)colors;
#endif
    lv_disp_flush_ready(driver);
}
}

bool startBoard() {
#ifdef TOGETHER_GUITION_4848S040
    if (!psramFound()) return false;
    panel.begin(16000000);
    if (!panel.getFramebuffer()) return false;
    panel.fillScreen(0);
    Wire.begin(19, 45);
    Wire.setTimeOut(10);
    touch.begin();
    touch.setRotation(ROTATION_NORMAL);
    ledcSetup(Pwm, 12000, 8);
    ledcAttachPin(Backlight, Pwm);
    screenBrightness(78);
#endif
    lv_init();
    lv_disp_draw_buf_init(&buffer, pixels, nullptr, Width * Rows);
    lv_disp_drv_init(&displayDriver);
    displayDriver.hor_res = Width;
    displayDriver.ver_res = Height;
    displayDriver.flush_cb = flush;
    displayDriver.draw_buf = &buffer;
    if (!lv_disp_drv_register(&displayDriver)) return false;
#ifdef TOGETHER_GUITION_4848S040
    lv_indev_drv_init(&inputDriver);
    inputDriver.type = LV_INDEV_TYPE_POINTER;
    inputDriver.read_cb = touchRead;
    lv_indev_drv_register(&inputDriver);
#endif
    return true;
}

bool hasScreenBrightness() {
#ifdef TOGETHER_GUITION_4848S040
    return true;
#else
    return false;
#endif
}

void screenBrightness(unsigned percent) {
#ifdef TOGETHER_GUITION_4848S040
    ledcWrite(Pwm, min(percent, 100U) * 255U / 100U);
#else
    (void)percent;
#endif
}
