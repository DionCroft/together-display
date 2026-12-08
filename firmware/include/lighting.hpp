#pragma once

#include <Arduino.h>
#include <freertos/queue.h>

enum class LampStatus { Unconfigured, Reconnecting, Unavailable, Connected, Simulation };
enum class LampControl { Power, Brightness, Temperature, Scene };
struct LampState {
    LampStatus status = LampStatus::Unconfigured;
    bool power = false;
    int brightness = 0;  // Percent, zero means unavailable.
    int mired = 0;
    int cool = 0;
    int warm = 0;
    char model[24] = {};
    char firmware[24] = {};
    bool commandFailed = false;
};

class Lighting {
public:
    void begin();
    LampState state();
    bool set(LampControl control, int value);

private:
    struct Command { LampControl control; int value; uint32_t until; };
    static void task(void *);
    void run();
    void report(LampState const &);

    QueueHandle_t commands_ = nullptr;
    QueueHandle_t state_ = nullptr;
    LampState current_{};
};
