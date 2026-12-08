#include <LittleFS.h>
#include <memory>
#include <mbedtls/base64.h>
#include <mbedtls/sha256.h>
#include <src/extra/libs/sjpg/tjpgd.h>
#include "photo.hpp"

namespace {
constexpr size_t Chunk = 2048, MaxImage = 65536, MaxEdge = 416;
constexpr char Cache[] = "/photo.jpg";
constexpr char Temporary[] = "/photo.tmp";

struct Decode {
    fs::File file;
    lv_color_t *pixels = nullptr;
};

size_t readImage(JDEC *decoder, uint8_t *buffer, size_t size) {
    auto &file = static_cast<Decode *>(decoder->device)->file;
    if (buffer) return file.read(buffer, size);
    return file.seek(file.position() + size) ? size : 0;
}

int drawImage(JDEC *decoder, void *bitmap, JRECT *area) {
    auto *pixels = static_cast<Decode *>(decoder->device)->pixels;
    const auto *rgb = static_cast<const uint8_t *>(bitmap);
    for (unsigned y = area->top; y <= area->bottom; ++y) {
        for (unsigned x = area->left; x <= area->right; ++x) {
            pixels[y * decoder->width + x] = lv_color_make(rgb[0], rgb[1], rgb[2]);
            rgb += 3;
        }
    }
    return 1;
}
}

void Photo::open(JsonObjectConst note, bool storageReady) {
    close();
    id_ = note["note_id"] | "";
    size_ = note["photo"]["size"] | size_t{0};
    hash_ = note["photo"]["sha256"] | "";
    if (!storageReady || id_.length() != 36 || !size_ || size_ > MaxImage || hash_.length() != 64) {
        fail("Photo unavailable");
        return;
    }
    if (validate(Cache)) {
        ready_ = true;
        status_ = "";
        return;
    }
    stage_ = LittleFS.open(Temporary, "w");
    if (!stage_) {
        fail("Could not open photo storage");
        return;
    }
    loading_ = true;
    status_ = "Loading photo";
}

void Photo::close() {
    if (stage_) stage_.close();
    if (loading_) LittleFS.remove(Temporary);
    free(const_cast<uint8_t *>(image_.data));
    image_ = {};
    id_ = "";
    received_ = attempts_ = 0;
    retryAt_ = millis();
    loading_ = ready_ = false;
    status_ = "";
}

void Photo::fail(const char *message) {
    if (stage_) {
        stage_.close();
        LittleFS.remove(Temporary);
    }
    loading_ = ready_ = false;
    status_ = message;
}

bool Photo::validate(const char *path) const {
    fs::File file = LittleFS.open(path, "r");
    if (!file || file.size() != size_) return false;
    mbedtls_sha256_context digest;
    mbedtls_sha256_init(&digest);
    bool ok = !mbedtls_sha256_starts_ret(&digest, 0);
    uint8_t block[512], sum[32];
    size_t left = size_;
    while (ok && left) {
        const size_t want = min(left, sizeof(block));
        ok = file.read(block, want) == want && !mbedtls_sha256_update_ret(&digest, block, want);
        left -= want;
    }
    ok = ok && !mbedtls_sha256_finish_ret(&digest, sum);
    mbedtls_sha256_free(&digest);
    char hex[65] = {};
    for (unsigned i = 0; ok && i < sizeof(sum); ++i)
        snprintf(hex + i * 2, 3, "%02x", sum[i]);
    return ok && hash_ == hex;
}

void Photo::receive(JsonObjectConst chunk) {
    if (!loading_ || id_ != (chunk["note_id"] | "")
        || (chunk["offset"] | SIZE_MAX) != received_) return;
    const char *encoded = chunk["data"] | "";
    uint8_t bytes[Chunk];
    size_t count = 0;
    const size_t wanted = min(Chunk, size_ - received_);
    if (!*encoded || mbedtls_base64_decode(bytes, sizeof(bytes), &count,
                    reinterpret_cast<const uint8_t *>(encoded), strlen(encoded)) || count != wanted) {
        fail("Photo unavailable");
        return;
    }
    if (stage_.write(bytes, count) != count) {
        fail("Could not save photo");
        return;
    }
    received_ += count;
    attempts_ = 0;
    retryAt_ = millis();
    if (received_ != size_) return;
    stage_.close();
    if (!validate(Temporary) || !LittleFS.rename(Temporary, Cache)) {
        LittleFS.remove(Temporary);
        fail("Invalid photo data");
        return;
    }
    loading_ = false;
    ready_ = true;
    status_ = "";
}

void Photo::tick(esp_mqtt_client_handle_t mqtt, const char *topic, bool online) {
    if (!loading_) return;
    if (!online) {
        status_ = "Photo waiting for connection";
        return;
    }
    if (int32_t(millis() - retryAt_) < 0) return;
    if (attempts_ >= 4) {
        fail("Photo download timed out");
        return;
    }
    status_ = "Loading photo";
    char request[100];
    int length = snprintf(request, sizeof(request), "{\"note_id\":\"%s\",\"offset\":%u}",
                          id_.c_str(), unsigned(received_));
    esp_mqtt_client_enqueue(mqtt, topic, request, length, 1, 0, true);
    ++attempts_;
    retryAt_ = millis() + 2000;
}

const lv_img_dsc_t *Photo::image() {
    if (!ready_) return nullptr;
    if (image_.data) return &image_;

    Decode source{LittleFS.open(Cache, "r")};
    JDEC decoder{};
    std::unique_ptr<uint8_t[]> work(new (std::nothrow) uint8_t[4096]);
    if (!source.file || !work || jd_prepare(&decoder, readImage, work.get(), 4096, &source) != JDR_OK
        || !decoder.width || !decoder.height || decoder.width > MaxEdge || decoder.height > MaxEdge) {
        fail("Could not read photo");
        return nullptr;
    }
    const size_t size = size_t(decoder.width) * decoder.height * sizeof(lv_color_t);
    source.pixels = static_cast<lv_color_t *>(ps_malloc(size));
    if (!source.pixels || jd_decomp(&decoder, drawImage, 0) != JDR_OK) {
        free(source.pixels);
        fail("Could not draw photo");
        return nullptr;
    }
    image_.header.cf = LV_IMG_CF_TRUE_COLOR;
    image_.header.w = decoder.width;
    image_.header.h = decoder.height;
    image_.data_size = size;
    image_.data = reinterpret_cast<uint8_t *>(source.pixels);
    return &image_;
}
