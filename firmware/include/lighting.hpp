#pragma once

#include <Arduino.h>
#include <atomic>
#include <freertos/queue.h>

enum class LampStatus { Unconfigured, Reconnecting, Unavailable, Connected, Simulation };
enum class LampControl { Power, Brightness, Temperature, Scene };
enum class HueSetupStatus {
    Idle, Scanning, Choose, Pairing, NotFound, SelectionExpired, BluetoothUnavailable,
    ConnectionFailed, BondRejected, LampUnreadable, StorageError
};
constexpr unsigned MaxHueCandidates = 4;

struct HueSetup {
    HueSetupStatus status = HueSetupStatus::Idle;
    uint32_t scan = 0;
    unsigned count = 0;
    char names[MaxHueCandidates][33] = {};
};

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
    bool scanHue();
    bool pairHue(unsigned index, uint32_t scan);
    HueSetup setupState();

private:
    struct Command { LampControl control; int value; uint32_t until; };
    enum class SetupAction { Scan, Pair };
    struct SetupRequest { SetupAction action; unsigned index; uint32_t scan; };
    bool startWorker();
    static void task(void *);
    void run();
    void report(LampState const &);

    QueueHandle_t commands_ = nullptr;
    QueueHandle_t state_ = nullptr;
    QueueHandle_t setupRequests_ = nullptr;
    QueueHandle_t setupStatus_ = nullptr;
    std::atomic<bool> workerStarted_{false};
    LampState current_{};
};
