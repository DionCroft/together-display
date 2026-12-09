#include "wifi_setup.hpp"

#include <DNSServer.h>
#include <Preferences.h>
#include <WebServer.h>
#include <WiFi.h>
#include <esp_system.h>
#include <atomic>
#include "device_config.hpp"

namespace {
constexpr auto Namespace = "td-wifi";
constexpr auto Key = "credentials";
constexpr uint32_t SetupTimeout = 300000;
constexpr uint32_t JoinTimeout = 30000;
const IPAddress SetupIp(192, 168, 4, 1);
const IPAddress SetupMask(255, 255, 255, 0);
constexpr auto SetupUrl = "http://192.168.4.1/";

struct Credentials {
    char ssid[33];
    char password[65];
};

Credentials current{};
std::atomic<WifiSetup> state{WifiSetup::Idle};
std::atomic<bool> cancelled{false};
char qr[96];
char network[25];
char passphrase[21];
char formToken[33];

void randomHex(char *buffer, size_t size) {
    static constexpr char Hex[] = "0123456789abcdef";
    for (size_t i = 0; i < size - 1; ++i) buffer[i] = Hex[esp_random() & 15];
    buffer[size - 1] = '\0';
}

bool join(const Credentials &credentials) {
    if (!credentials.ssid[0]) return WiFi.mode(WIFI_OFF);
    if (!WiFi.mode(WIFI_STA)) return false;
    WiFi.setAutoReconnect(true);
    return WiFi.begin(credentials.ssid, credentials.password) != WL_CONNECT_FAILED;
}

bool parseCredentials(WebServer &server, Credentials &result) {
    const String ssid = server.arg("ssid"), password = server.arg("password");
    if (!ssid.length() || ssid.length() >= sizeof result.ssid || strlen(ssid.c_str()) != ssid.length()
        || password.length() < 8 || password.length() >= sizeof result.password)
        return false;
    for (unsigned i = 0; i < password.length(); ++i) {
        const unsigned char c = password[i];
        if (c < 32 || c > 126 || (password.length() == 64 && !isxdigit(c))) return false;
    }
    strlcpy(result.ssid, ssid.c_str(), sizeof result.ssid);
    strlcpy(result.password, password.c_str(), sizeof result.password);
    return true;
}

bool save(const Credentials &next) {
    Preferences store;
    return store.begin(Namespace, false) && store.putBytes(Key, &next, sizeof next) == sizeof next;
}

void respond(WebServer &server, int status, const String &body) {
    server.sendHeader("Cache-Control", "no-store");
    server.sendHeader("Content-Security-Policy", "default-src 'none'; form-action 'self'; frame-ancestors 'none'");
    server.send(status, "text/html; charset=UTF-8", body);
}

bool getCredentials(Credentials &next) {
    DNSServer dns;
    dns.start(53, "*", SetupIp);
    WebServer server(SetupIp, 80);
    bool submitted = false;
    server.on("/", HTTP_GET, [&] {
        String form = "<!doctype html><html lang=en><meta charset=utf-8>"
                      "<meta name=viewport content=\"width=device-width,initial-scale=1\">"
                      "<title>Together Display setup</title><h1>Connect your display</h1>"
                      "<p>Enter the name and password of your home’s 2.4 GHz Wi-Fi.</p>"
                      "<form method=post action=/join><input type=hidden name=token value=";
        form += formToken;
        form += "><p><label>Wi-Fi name <input name=ssid maxlength=32 required autocapitalize=off></label></p>"
                "<p><label>Wi-Fi password <input name=password type=password minlength=8 maxlength=64 required></label></p>"
                "<button>Connect display</button></form></html>";
        respond(server, 200, form);
    });
    server.on("/join", HTTP_POST, [&] {
        if (server.arg("token") != formToken) {
            respond(server, 403, "<p>Open the setup page again from the display’s Wi-Fi network.</p>");
            return;
        }
        if (!parseCredentials(server, next)) {
            respond(server, 400, "<p>Check the Wi-Fi name and password, then <a href=/>try again</a>.</p>");
            return;
        }
        respond(server, 200, "<p>The display is joining Wi-Fi. Check its screen for the result. "
                             "Your phone can now return to your home Wi-Fi.</p>");
        submitted = true;
    });
    server.onNotFound([&] {
        // Redirect captive-network probes to the form's own origin.
        server.sendHeader("Location", SetupUrl);
        server.send(302);
    });
    server.begin();
    state = WifiSetup::Scanning;
    const uint32_t started = millis();
    while (!submitted && !cancelled && millis() - started < SetupTimeout) {
        dns.processNextRequest();
        server.handleClient();
        delay(10);
    }
    if (submitted && !cancelled) {
        state = WifiSetup::Joining;
        delay(600);
    }
    server.stop();
    dns.stop();
    return submitted && !cancelled;
}

WifiSetup runSetup() {
    WiFi.setAutoReconnect(false);
    WiFi.mode(WIFI_AP);
    randomHex(formToken, sizeof formToken);
    if (!WiFi.softAPConfig(SetupIp, SetupIp, SetupMask)
        || !WiFi.softAP(network, passphrase, 1, false, 1)) {
        join(current);
        return WifiSetup::Unavailable;
    }
    Credentials next{};
    const bool submitted = getCredentials(next);
    WiFi.softAPdisconnect(true);
    if (!submitted) {
        join(current);
        return cancelled ? WifiSetup::Idle : WifiSetup::Expired;
    }

    join(next);
    const uint32_t started = millis();
    while (!cancelled && !wifiConnected() && millis() - started < JoinTimeout) delay(100);
    if (!cancelled && wifiConnected()) {
        if (save(next)) {
            current = next;
            return WifiSetup::Saved;
        }
        WiFi.disconnect();
        join(current);
        return WifiSetup::Unavailable;
    }
    WiFi.disconnect();
    join(current);
    return cancelled ? WifiSetup::Idle : WifiSetup::Rejected;
}

void worker(void *) {
    state = runSetup();
    vTaskDelete(nullptr);
}

bool setupBusy(WifiSetup status) {
    return status == WifiSetup::Starting || status == WifiSetup::Scanning || status == WifiSetup::Joining
        || status == WifiSetup::Disconnecting || status == WifiSetup::Reconnecting;
}

bool paused(WifiSetup status) {
    return status == WifiSetup::Paused || status == WifiSetup::ReconnectFailed;
}

void toggleWorker(void *) {
    if (state == WifiSetup::Disconnecting) {
        WiFi.setAutoReconnect(false);
        if (WiFi.mode(WIFI_OFF)) {
            Serial.println("Wi-Fi disabled at the display");
            state = WifiSetup::Paused;
        } else {
            WiFi.setAutoReconnect(true);
            state = WifiSetup::DisconnectFailed;
        }
    } else {
        const bool started = join(current);
        if (started) Serial.println("Wi-Fi reconnect requested");
        state = started ? WifiSetup::Idle : WifiSetup::ReconnectFailed;
    }
    vTaskDelete(nullptr);
}
}

void startWifi() {
    strlcpy(current.ssid, device.wifiSsid, sizeof current.ssid);
    strlcpy(current.password, device.wifiPassword, sizeof current.password);
    Preferences store;
    Credentials saved{};
    if (store.begin(Namespace, true) && store.getBytesLength(Key) == sizeof saved
        && store.getBytes(Key, &saved, sizeof saved) == sizeof saved
        && saved.ssid[0] && saved.ssid[sizeof saved.ssid - 1] == '\0'
        && saved.password[sizeof saved.password - 1] == '\0') current = saved;
    WiFi.persistent(false);
    join(current);
}

bool hasWifiSettings() { return current.ssid[0]; }
bool wifiConnected() { return WiFi.status() == WL_CONNECTED; }

void beginWifiSetup() {
    const auto active = state.load();
    if (setupBusy(active) || paused(active)) return;
    // Enable radio entropy before generating a fresh, one-session access point password.
    WiFi.mode(*current.ssid ? WIFI_AP_STA : WIFI_AP);
    char suffix[7];
    randomHex(suffix, sizeof suffix);
    randomHex(passphrase, sizeof passphrase);
    snprintf(network, sizeof network, "Together-%s", suffix);
    snprintf(qr, sizeof qr, "WIFI:T:WPA;S:%s;P:%s;;", network, passphrase);
    cancelled = false;
    state = WifiSetup::Starting;
    if (xTaskCreate(worker, "td-wifi", 8192, nullptr, 1, nullptr) != pdPASS) {
        join(current);
        state = WifiSetup::Unavailable;
    }
}

void cancelWifiSetup() { cancelled = true; }
void toggleSavedWifi() {
    const auto previous = state.load();
    if (setupBusy(previous) || !hasWifiSettings()) return;
    const bool reconnecting = paused(previous);
    state = reconnecting ? WifiSetup::Reconnecting : WifiSetup::Disconnecting;
    if (xTaskCreate(toggleWorker, "td-wifi-link", 4096, nullptr, 1, nullptr) != pdPASS)
        state = reconnecting ? WifiSetup::ReconnectFailed : WifiSetup::DisconnectFailed;
}

WifiSetup wifiSetup() { return state.load(); }
const char *wifiSetupCode() { return qr; }
