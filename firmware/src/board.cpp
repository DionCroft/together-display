#include <Arduino.h>
#include <lvgl.h>
#include "board.hpp"

#ifdef TOGETHER_GUITION_4848S040
#include <algorithm>
#include <Arduino_GFX_Library.h>
#include <TAMC_GT911.h>
#include <Wire.h>
#include <esp_heap_caps.h>
#include "board_lvgl_memory.h"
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
constexpr uint8_t ResetPanel[] = {BEGIN_WRITE, WRITE_COMMAND_8, 0x01, END_WRITE, DELAY, 120};
constexpr uint8_t DisableInversion[] = {BEGIN_WRITE, WRITE_COMMAND_8, 0x20, END_WRITE};
uint8_t panelInit[sizeof(st7701_type1_init_operations) + sizeof(ResetPanel) + 2 + sizeof(DisableInversion)];
Arduino_ESP32RGBPanel bus(
    39 /* CS */, 48 /* SCK */, 47 /* SDA */,
    18 /* DE */, 17 /* VSYNC */, 16 /* HSYNC */, 21 /* PCLK */,
    11, 12, 13, 14, 0 /* red */, 8, 20, 3, 46, 9, 10 /* green */,
    4, 5, 6, 7, 15 /* blue */);
Arduino_ST7701_RGBPanel panel(&bus, GFX_NOT_DEFINED, 0, false, Width, Height,
    panelInit, sizeof(panelInit), true,
    10, 8, 50 /* horizontal front/pulse/back */, 10, 8, 20 /* vertical */);
TAMC_GT911 touch(19, 45, -1, -1, Width, Height);
lv_indev_drv_t inputDriver;
void *lvglPool;

bool preparePanelInit() {
    // Guition's bundled driver resets the panel, clears MDT and sends INV OFF.
    // Apply the vendor's changes to the pinned upstream type-1 table.
    const auto *table = st7701_type1_init_operations;
    const auto *end = table + sizeof(st7701_type1_init_operations);
    constexpr uint8_t modeCommand[] = {WRITE_C8_D8, 0xCD, 0x08};
    constexpr uint8_t sleepOutCommand[] = {WRITE_COMMAND_8, 0x11, END_WRITE};
    const auto *mode = std::search(table, end, modeCommand, modeCommand + sizeof(modeCommand));
    const auto *sleepOut = std::search(table, end, sleepOutCommand, sleepOutCommand + sizeof(sleepOutCommand));
    if (mode == end || sleepOut == end || mode >= sleepOut) return false;

    auto *cursor = std::copy_n(ResetPanel, sizeof(ResetPanel), panelInit);
    std::copy(table, sleepOut, cursor);
    cursor[mode - table + 2] = 0x00;
    cursor += sleepOut - table;
    *cursor++ = DELAY;
    *cursor++ = 10;
    cursor = std::copy(sleepOut, end, cursor);
    std::copy_n(DisableInversion, sizeof(DisableInversion), cursor);
    return true;
}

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

#ifdef TOGETHER_GUITION_4848S040
void *together_lvgl_pool(size_t) { return lvglPool; }
#endif

bool startBoard() {
#ifdef TOGETHER_GUITION_4848S040
    if (!psramFound() || !preparePanelInit()) return false;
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
    // Keep the UI pool in PSRAM so MQTT and OTA can allocate TLS buffers in internal RAM.
    lvglPool = heap_caps_malloc(LV_MEM_SIZE, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!lvglPool) return false;
#endif
    lv_init();
    lv_disp_draw_buf_init(&buffer, pixels, nullptr, Width * Rows);
    lv_disp_drv_init(&displayDriver);
    displayDriver.hor_res = Width;
    displayDriver.ver_res = Height;
    displayDriver.flush_cb = flush;
    displayDriver.draw_buf = &buffer;
#ifdef TOGETHER_GUITION_4848S040
    // LVGL names the clockwise case rotation. The image turns anticlockwise,
    // and LVGL converts native GT911 coordinates to match it.
    displayDriver.sw_rotate = 1;
    displayDriver.rotated = LV_DISP_ROT_90;
#endif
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
