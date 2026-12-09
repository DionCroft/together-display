#include <Arduino.h>
#include <ArduinoJson.h>
#include <WiFi.h>
#include <esp_heap_caps.h>
#include <esp_http_client.h>
#include <esp_ota_ops.h>
#include <mbedtls/base64.h>
#include <mbedtls/pk.h>
#include <mbedtls/sha256.h>
#include <atomic>
#include "board_client.hpp"
#include "device_config.hpp"
#include "ota.hpp"

namespace {
enum class Status { Disabled, Waiting, Checking, Current, Downloading, Failure };
std::atomic<Status> status{Status::Disabled};
constexpr size_t MaxManifest = 2048;
constexpr uint32_t Interval = 300000;

class HttpsReader {
public:
    ~HttpsReader() { if (client_) esp_http_client_cleanup(client_); }

    int open(const char *url) {
        if (!url || strncmp(url, "https://", 8) != 0) return -1;
        esp_http_client_config_t config{};
        config.url = url;
        config.cert_pem = device.otaCa;
        config.timeout_ms = 6000;
        config.disable_auto_redirect = true;
        client_ = esp_http_client_init(&config);
        if (!client_) return -1;

        for (unsigned attempt = 0; attempt < 4; ++attempt) {
            if (esp_http_client_open(client_, 0) != ESP_OK) return -1;
            const auto length = esp_http_client_fetch_headers(client_);
            const auto statusCode = esp_http_client_get_status_code(client_);
            if (statusCode == 200) return length;
            if (statusCode != 301 && statusCode != 302 && statusCode != 303
                && statusCode != 307 && statusCode != 308) return -1;
            char redirected[1024];
            if (esp_http_client_set_redirection(client_) != ESP_OK
                || esp_http_client_get_url(client_, redirected, sizeof(redirected)) != ESP_OK
                || strncmp(redirected, "https://", 8) != 0) return -1;
            esp_http_client_close(client_);
        }
        return -1;
    }

    bool read(void *buffer, size_t size) const {
        return esp_http_client_read_response(client_, static_cast<char *>(buffer), size) == int(size);
    }

private:
    esp_http_client_handle_t client_ = nullptr;
};

bool manifest(JsonDocument &out) {
    char data[MaxManifest];
    int size;
    {
        HttpsReader stream;
        size = stream.open(device.otaUrl);
        if (size <= 0 || size > MaxManifest || !stream.read(data, static_cast<size_t>(size))) return false;
    }

    JsonDocument envelope;
    if (deserializeJson(envelope, data, size, DeserializationOption::NestingLimit(3))) return false;
    const char *payload = envelope["payload"] | "";
    const char *encoded = envelope["signature"] | "";
    unsigned char body[1024], signature[96], digest[32];
    size_t bodySize = 0, signatureSize = 0;
    if (mbedtls_base64_decode(body, sizeof(body), &bodySize, (const unsigned char *)payload, strlen(payload))
        || mbedtls_base64_decode(signature, sizeof(signature), &signatureSize,
                                 (const unsigned char *)encoded, strlen(encoded))
        || !bodySize || !signatureSize || mbedtls_sha256_ret(body, bodySize, digest, 0))
        return false;

    mbedtls_pk_context key;
    mbedtls_pk_init(&key);
    bool verified = !mbedtls_pk_parse_public_key(&key, (const unsigned char *)device.otaKey, strlen(device.otaKey) + 1)
        && mbedtls_pk_can_do(&key, MBEDTLS_PK_ECDSA)
        && !mbedtls_pk_verify(&key, MBEDTLS_MD_SHA256, digest, sizeof(digest), signature, signatureSize);
    mbedtls_pk_free(&key);
    return verified && !deserializeJson(out, static_cast<const unsigned char *>(body), bodySize,
                                         DeserializationOption::NestingLimit(3));
}

bool download(const char *url, size_t size, const char *hash) {
    const auto *partition = esp_ota_get_next_update_partition(nullptr);
    if (!partition || size < 1024 || size > partition->size || strlen(hash) != 64) return false;
    for (size_t i = 0; i < 64; ++i)
        if (!strchr("0123456789abcdef", hash[i])) return false;

    HttpsReader stream;
    esp_ota_handle_t ota;
    if (stream.open(url) != int(size) || esp_ota_begin(partition, size, &ota) != ESP_OK) return false;
    mbedtls_sha256_context digest;
    mbedtls_sha256_init(&digest);
    bool ok = !mbedtls_sha256_starts_ret(&digest, 0);
    uint8_t block[2048], sum[32];
    const uint32_t started = millis();
    while (ok && size > 0 && millis() - started < 150000) {
        const size_t expected = std::min(size, sizeof(block));
        ok = stream.read(block, expected) && !mbedtls_sha256_update_ret(&digest, block, expected)
            && esp_ota_write(ota, block, expected) == ESP_OK;
        if (!ok) break;
        size -= expected;
        delay(1);
    }
    ok = ok && !size && !mbedtls_sha256_finish_ret(&digest, sum);
    mbedtls_sha256_free(&digest);
    char hex[65] = {};
    for (unsigned i = 0; ok && i < sizeof(sum); ++i)
        snprintf(hex + i * 2, 3, "%02x", sum[i]);
    if (!ok || strcmp(hex, hash) != 0) {
        esp_ota_abort(ota);
        return false;
    }
    return esp_ota_end(ota) == ESP_OK && esp_ota_set_boot_partition(partition) == ESP_OK;
}

void poll() {
    status = Status::Checking;
    constexpr auto Caps = MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT;
    Serial.printf("OTA check | Internal heap %u bytes | Largest block %u bytes\n",
                  static_cast<unsigned>(heap_caps_get_free_size(Caps)),
                  static_cast<unsigned>(heap_caps_get_largest_free_block(Caps)));
    JsonDocument release;
    if (!manifest(release) || release["schema"] != 1
        || strcmp(release["target"] | "", "guition-4848s040")
        || !release["sequence"].is<unsigned long>() || !release["size"].is<size_t>()) {
        status = Status::Failure;
        Serial.println("OTA check failed | Signed manifest unavailable or invalid");
        return;
    }
    if (release["sequence"].as<unsigned long>() <= updateSequence()) {
        status = Status::Current;
        Serial.printf("OTA current | Build %lu\n", updateSequence());
        return;
    }
    status = Status::Downloading;
    if (!download(release["url"] | "", release["size"].as<size_t>(), release["sha256"] | "")) {
        status = Status::Failure;
        Serial.println("OTA download failed | Existing app unchanged");
        return;
    }
    Serial.printf("Verified Together Display update | Build %lu | Restarting\n",
                  release["sequence"].as<unsigned long>());
    delay(800);
    ESP.restart();
}

void worker(void *) {
    for (;;) {
        while (WiFi.status() != WL_CONNECTED || !clockReady()) {
            status = Status::Waiting;
            delay(5000);
        }
        poll();
        delay(Interval);
    }
}
}

unsigned long updateSequence() { return TD_RELEASE_SEQUENCE; }

const char *updateStatus() {
    switch (status.load()) {
    case Status::Disabled: return "Automatic updates not configured";
    case Status::Waiting: return "Updates waiting for network";
    case Status::Checking: return "Checking for update";
    case Status::Current: return "Firmware is up to date";
    case Status::Downloading: return "Downloading update";
    case Status::Failure: return "Update check failed";
    }
    return "";
}

void startUpdates() {
#ifdef TOGETHER_GUITION_4848S040
    if (!*device.otaUrl || !*device.otaCa || !*device.otaKey) return;
    if (xTaskCreate(worker, "td-ota", 16384, nullptr, 1, nullptr) == pdPASS)
        status = Status::Waiting;
    else status = Status::Failure;
#endif
}
