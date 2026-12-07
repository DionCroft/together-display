#pragma once

#include <optional>

enum class EnvironmentStatus { Disabled, NotConnected, WarmingUp, Ready, Stale, Error };
struct EnvironmentReading {
    EnvironmentStatus status = EnvironmentStatus::Disabled;
    std::optional<float> temperatureC;
    std::optional<float> humidityPercent;
    std::optional<float> pressureHpa;
    std::optional<float> gasOhms;
};

class EnvironmentSensor {
public:
    virtual ~EnvironmentSensor() = default;
    virtual EnvironmentReading reading() const = 0;
};

class DisabledSensor final : public EnvironmentSensor {
public:
    EnvironmentReading reading() const override { return {}; }
};
