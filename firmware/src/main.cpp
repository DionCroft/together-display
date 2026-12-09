#include <Arduino.h>
#include <Preferences.h>
#include <lvgl.h>
#include "board.hpp"
#include "board_client.hpp"
#include "device_config.hpp"
#include "environment.hpp"
#include "lighting.hpp"
#include "ota.hpp"
#include "wifi_setup.hpp"

namespace {
BoardClient client;
Lighting lamp;
DisabledSensor environment;
lv_obj_t *status, *notes, *notice, *entry, *keyboard, *weather, *travel, *demo;
lv_obj_t *commute, *commuteRoute, *weatherValue, *reminders, *remindEntry, *remindKeyboard, *target, *delayChoice, *remindNotice;
lv_obj_t *scenes, *quietLabel, *quietButton;
lv_obj_t *photoView, *photoCaption, *photoSeen, *picture;
Preferences roomSettings;
bool saveRoomSettings = false, quietEnabled = true;
unsigned quietStart = TD_QUIET_START_MINUTE, quietEnd = TD_QUIET_END_MINUTE, manualBrightness = 78;
unsigned appliedBrightness = 0;
time_t nextRoutineAt = 0;
lv_obj_t *lampStatus, *powerButton, *powerLabel, *brightness, *temperature, *brightnessLabel, *temperatureLabel;
lv_obj_t *hueScanButton, *hueSetupHint, *hueChoices[MaxHueCandidates];
uint32_t displayedHueScan;
unsigned boardChanges = ~0U, remindersDue = 0;
uint32_t updatedAt, lastUi;

struct Palette {
    uint32_t background, header, card, field, text, secondary, action, pressed, actionText, border;
    bool dark;
};
constexpr Palette Palettes[] = {
    {0xF5EEE9, 0xF1DDE4, 0xFFFAF3, 0xFFFAF3, 0x2B1D31, 0x594860, 0xE1D3EF, 0xD5BFE6, 0x2B1D31, 0x8A6784, false},
    {0xEAF0E8, 0xDDE9DE, 0xF8FBF6, 0xF8FBF6, 0x182B24, 0x3D554A, 0xC5DEC9, 0xB5D2BC, 0x182B24, 0x688877, false},
    {0x111B16, 0x2B1B13, 0x3A2518, 0x241B15, 0xFFF0CF, 0xE6C899, 0xF2B84B, 0xFFD78C, 0x1A130A, 0xF2B84B, true},
};
const Palette *palette = &Palettes[2];
unsigned themeIndex = 2, requestedTheme = 2;
lv_obj_t *tabs;
bool redrawBriefing = false;

lv_obj_t *label(lv_obj_t *parent, const char *text, const lv_font_t *font = &lv_font_montserrat_20) {
    auto *item = lv_label_create(parent);
    lv_obj_set_style_text_font(item, font, 0);
    lv_obj_set_style_text_color(item, lv_color_hex(palette->text), 0);
    lv_label_set_text(item, text);
    return item;
}

String displayText(const char *text) {
    String result;
    uint32_t position = 0;
    while (text[position]) {
        auto start = position;
        auto codepoint = _lv_txt_encoded_next(text, &position);
        lv_font_glyph_dsc_t glyph{};
        if (codepoint == '\n' || lv_font_get_glyph_dsc(&lv_font_montserrat_20, &glyph, codepoint, 0))
            result.concat(text + start, position - start);
        else result += '?';
    }
    return result;
}

void setText(lv_obj_t *item, const String &value) {
    if (value != lv_label_get_text(item)) lv_label_set_text(item, value.c_str());
}

void visible(lv_obj_t *obj, bool show) {
    if (show) lv_obj_clear_flag(obj, LV_OBJ_FLAG_HIDDEN);
    else lv_obj_add_flag(obj, LV_OBJ_FLAG_HIDDEN);
}

lv_obj_t *button(lv_obj_t *parent, const char *text, lv_event_cb_t callback, void *arg = nullptr) {
    auto *item = lv_btn_create(parent);
    lv_obj_set_height(item, 44);
    lv_obj_set_style_bg_color(item, lv_color_hex(palette->action), 0);
    lv_obj_set_style_bg_color(item, lv_color_hex(palette->pressed), LV_STATE_PRESSED);
    lv_obj_set_style_opa(item, LV_OPA_COVER, LV_STATE_PRESSED);
    auto *caption = label(item, text);
    lv_obj_set_style_text_color(caption, lv_color_hex(palette->actionText), 0);
    lv_obj_center(caption);
    lv_obj_add_event_cb(item, callback, LV_EVENT_CLICKED, arg);
    return item;
}

lv_obj_t *messageField(lv_obj_t *parent) {
    auto *field = lv_textarea_create(parent);
    lv_obj_set_style_bg_color(field, lv_color_hex(palette->field), 0);
    lv_obj_set_style_text_color(field, lv_color_hex(palette->text), 0);
    lv_obj_set_style_text_color(field, lv_color_hex(palette->secondary), LV_PART_TEXTAREA_PLACEHOLDER);
    lv_obj_set_style_border_color(field, lv_color_hex(palette->border), 0);
    lv_obj_set_style_border_width(field, 1, 0);
    lv_obj_set_style_pad_top(field, 8, 0);
    lv_obj_set_style_pad_bottom(field, 8, 0);
    return field;
}

void layout(lv_obj_t *obj, lv_flex_flow_t flow, unsigned padding = 8) {
    lv_obj_set_flex_flow(obj, flow);
    lv_obj_set_style_pad_all(obj, padding, 0);
    lv_obj_set_style_pad_gap(obj, 8, 0);
}

lv_obj_t *container(lv_obj_t *parent, lv_flex_flow_t flow, lv_coord_t height = LV_SIZE_CONTENT) {
    auto *obj = lv_obj_create(parent);
    lv_obj_set_size(obj, lv_pct(100), height);
    lv_obj_set_style_bg_opa(obj, LV_OPA_TRANSP, 0);
    lv_obj_set_style_border_width(obj, 0, 0);
    layout(obj, flow);
    return obj;
}

lv_obj_t *paragraph(lv_obj_t *parent, const char *text, const lv_font_t *font = &lv_font_montserrat_20) {
    auto *item = label(parent, text, font);
    lv_obj_set_width(item, lv_pct(100));
    lv_label_set_long_mode(item, LV_LABEL_LONG_WRAP);
    return item;
}

lv_obj_t *secondaryText(lv_obj_t *parent, const char *text) {
    auto *item = paragraph(parent, text, &lv_font_montserrat_18);
    lv_obj_set_style_text_color(item, lv_color_hex(palette->secondary), 0);
    return item;
}

lv_obj_t *panel(lv_obj_t *parent) {
    auto *item = container(parent, LV_FLEX_FLOW_COLUMN);
    lv_obj_set_style_bg_color(item, lv_color_hex(palette->card), 0);
    lv_obj_set_style_bg_opa(item, LV_OPA_COVER, 0);
    lv_obj_set_style_radius(item, 10, 0);
    lv_obj_set_style_border_color(item, lv_color_hex(palette->border), 0);
    lv_obj_set_style_border_width(item, 1, 0);
    lv_obj_set_style_pad_gap(item, 4, 0);
    lv_obj_clear_flag(item, LV_OBJ_FLAG_SCROLLABLE);
    return item;
}

lv_obj_t *choice(lv_obj_t *parent, const char *options, lv_coord_t width) {
    auto *item = lv_dropdown_create(parent);
    lv_obj_set_size(item, width, 44);
    lv_obj_set_style_bg_color(item, lv_color_hex(palette->field), 0);
    lv_obj_set_style_text_color(item, lv_color_hex(palette->text), 0);
    lv_obj_set_style_border_color(item, lv_color_hex(palette->border), 0);
    lv_obj_set_style_border_width(item, 1, 0);
    lv_dropdown_set_options(item, options);
    return item;
}

const char *personName(const char *id) {
    if (!strcmp(id, device.person)) return device.name;
    if (!strcmp(id, device.partner)) return device.partnerName;
    return id;
}

String seenText(JsonObjectConst row) {
    String seen;
    for (JsonPairConst who : row["seen_at"].as<JsonObjectConst>()) {
        if (who.value().isNull()) continue;
        seen += seen.length() ? ", " : "Seen by ";
        seen += personName(who.key().c_str());
    }
    return seen;
}

bool isActive(JsonObjectConst row) {
    auto expiry = utcTime(row["expires_at"] | "");
    if (!clockReady()) return true;
    auto now = time(nullptr);
    if (expiry <= now) return false;
    auto due = utcTime(row["due_at"] | "");
    if (due > now && (!nextRoutineAt || due < nextRoutineAt)) nextRoutineAt = due;
    if (!nextRoutineAt || expiry < nextRoutineAt) nextRoutineAt = expiry;
    return true;
}

void routineSeen(lv_event_t *event) {
    auto index = reinterpret_cast<uintptr_t>(lv_event_get_user_data(event));
    auto *card = lv_obj_get_parent(lv_event_get_target(event));
    const char *group = lv_obj_get_parent(card) == reminders ? "reminders" : "updates";
    auto row = client.board()[group][index].as<JsonObjectConst>();
    client.enqueue("note.seen", row["note_id"] | "");
}

void refreshReminders() {
    lv_obj_clean(reminders);
    remindersDue = 0;
    auto rows = client.board()["reminders"].as<JsonArrayConst>();
    unsigned count = 0;
    unsigned index = 0;
    for (JsonObjectConst row : rows) {
        void *key = reinterpret_cast<void *>(static_cast<uintptr_t>(index++));
        const char *recipient = row["recipient"] | "";
        bool shared = !strcmp(recipient, "both");
        bool addressed = shared || !strcmp(recipient, device.person);
        if ((!addressed && strcmp(row["author_id"] | "", device.person)) || !isActive(row)) continue;
        ++count;
        bool due = addressed && clockReady() && utcTime(row["due_at"] | "") <= time(nullptr)
            && row["seen_at"][device.person].isNull();
        auto *card = panel(reminders);
        String heading = due ? "Due | " : "";
        heading += localTime(row["due_at"] | "") + " | " + (shared ? "Both homes" : personName(recipient));
        secondaryText(card, heading.c_str());
        paragraph(card, displayText(row["body"] | "").c_str());
        const String seen = seenText(row);
        if (seen.length()) secondaryText(card, seen.c_str());
        if (due) {
            ++remindersDue;
            button(card, "Seen", routineSeen, key);
        }
    }
    if (!count) secondaryText(reminders, "No active reminders");
    setText(remindNotice, client.notice());
    visible(remindNotice, client.notice().length() != 0);
}

void noteAction(lv_event_t *event) {
    auto *action = static_cast<const char *>(lv_event_get_user_data(event));
    auto *card = lv_obj_get_parent(lv_obj_get_parent(lv_event_get_target(event)));
    unsigned index = lv_obj_get_index(card);
    JsonObjectConst note = client.board()["notes"][index].as<JsonObjectConst>();
    if (note.isNull()) return;
    bool archive = strcmp(action, "note.archive") == 0;
    client.enqueue(action, note["note_id"] | "", archive ? (note["revision"] | int64_t(0)) : 0);
}

void closePhoto() {
    if (photoView) lv_obj_del(photoView);
    photoView = photoSeen = picture = nullptr;
    lv_img_cache_invalidate_src(nullptr);
    client.photo().close();
}

void openPhoto(lv_event_t *event) {
    const auto *actions = lv_obj_get_parent(lv_event_get_target(event));
    const auto index = lv_obj_get_index(lv_obj_get_parent(actions));
    const auto note = client.board()["notes"][index].as<JsonObjectConst>();
    if (note.isNull()) return;
    closePhoto();
    client.openPhoto(note);

    photoView = container(lv_layer_top(), LV_FLEX_FLOW_COLUMN, lv_pct(100));
    lv_obj_set_style_pad_all(photoView, 4, 0);
    lv_obj_set_flex_align(photoView, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    lv_obj_set_style_bg_color(photoView, lv_color_hex(palette->background), 0);
    lv_obj_set_style_bg_opa(photoView, LV_OPA_COVER, 0);
    auto *toolbar = container(photoView, LV_FLEX_FLOW_ROW, 48);
    lv_obj_set_style_pad_all(toolbar, 2, 0);
    button(toolbar, "Back", [](lv_event_t *) { closePhoto(); });
    if (note["seen_at"][device.person].isNull()) {
        photoSeen = button(toolbar, "Seen", [](lv_event_t *) {
            if (client.enqueue("note.seen", client.photo().id())) {
                closePhoto();
            } else {
                setText(photoCaption, client.notice());
                visible(photoCaption, true);
            }
        });
        lv_obj_add_state(photoSeen, LV_STATE_DISABLED);
    }
    photoCaption = paragraph(photoView, client.photo().status());
}

void refreshPhoto() {
    if (!photoView || picture) return;
    if (auto *image = client.photo().image()) {
        picture = lv_img_create(photoView);
        lv_img_set_src(picture, image);
        lv_obj_set_style_align(picture, LV_ALIGN_CENTER, 0);
        visible(photoCaption, false);
        if (photoSeen) lv_obj_clear_state(photoSeen, LV_STATE_DISABLED);
    } else setText(photoCaption, client.photo().status());
}

void refreshBoard() {
    lv_obj_clean(notes);
    auto board = client.board();
    nextRoutineAt = 0;
    auto rows = board["notes"].as<JsonArrayConst>();
    if (photoView && !board.isNull()) {
        bool pinned = false;
        for (JsonObjectConst note : rows)
            if (!strcmp(note["note_id"] | "", client.photo().id())) pinned = true;
        if (!pinned) closePhoto();
    }
    for (JsonObjectConst note : rows) {
        auto *card = panel(notes);
        const char *author = note["author_id"] | "";
        secondaryText(card, (String(personName(author)) + "  |  " + localTime(note["created_at"] | "")).c_str());
        paragraph(card, displayText(note["body"] | "").c_str(), &lv_font_montserrat_22);
        const String acknowledgements = seenText(note);
        if (acknowledgements.length()) secondaryText(card, acknowledgements.c_str());
        auto *actions = container(card, LV_FLEX_FLOW_ROW_WRAP);
        if (!note["photo"].isNull()) button(actions, "Open photo", openPhoto);
        if (note["seen_at"][device.person].isNull())
            button(actions, "Seen", noteAction, const_cast<char *>("note.seen"));
        if (!strcmp(device.person, author))
            button(actions, "Archive", noteAction, const_cast<char *>("note.archive"));
    }
    unsigned index = 0;
    unsigned active = 0;
    for (JsonObjectConst row : board["updates"].as<JsonArrayConst>()) {
        void *key = reinterpret_cast<void *>(static_cast<uintptr_t>(index++));
        if (!isActive(row)) continue;
        ++active;
        auto *card = container(notes, LV_FLEX_FLOW_COLUMN);
        String heading = String(personName(row["author_id"] | "")) + " | Free to talk";
        heading += clockReady() ? " until " + localTime(row["expires_at"] | "") : " | Saved";
        paragraph(card, heading.c_str());
        const String seen = seenText(row);
        if (seen.length()) paragraph(card, seen.c_str());
        if (row["seen_at"][device.person].isNull() && clockReady()) button(card, "Seen", routineSeen, key);
    }
    if (!rows.size() && !active) paragraph(notes, board.isNull() ? "Waiting for shared board" : "No pinned notes");
    for (JsonObjectConst request : client.pending()) {
        String text = "Queued | ";
        text += displayText(request["body"] | (request["operation"] | ""));
        paragraph(notes, text.c_str());
    }
    setText(notice, client.notice());
    visible(notice, client.notice().length() != 0);
    refreshReminders();
}

void pin() {
    if (client.enqueue("note.create", lv_textarea_get_text(entry))) {
        lv_textarea_set_text(entry, "");
        visible(keyboard, false);
    }
}

void boardView(lv_obj_t *page) {
    layout(page, LV_FLEX_FLOW_COLUMN);
    auto *controls = container(page, LV_FLEX_FLOW_ROW, 62);
    entry = messageField(controls);
    lv_obj_set_flex_grow(entry, 1);
    lv_obj_set_height(entry, 44);
    lv_textarea_set_one_line(entry, true);
    lv_textarea_set_max_length(entry, 160);
    lv_textarea_set_placeholder_text(entry, "Write a note");
    button(controls, "Pin", [](lv_event_t *) { pin(); });
    auto *quick = container(page, LV_FLEX_FLOW_ROW, 58);
    for (const char *text : {device.quickOne, device.quickTwo, "On my way"}) {
        if (*text) button(quick, displayText(text).c_str(), [](lv_event_t *event) {
            client.enqueue("note.create", static_cast<const char *>(lv_event_get_user_data(event)));
        }, const_cast<char *>(text));
    }
    button(quick, "Free to talk", [](lv_event_t *) { client.enqueueStatus(60); });
    lv_obj_set_flex_flow(quick, LV_FLEX_FLOW_ROW_WRAP);
    lv_obj_set_height(quick, LV_SIZE_CONTENT);
    notes = container(page, LV_FLEX_FLOW_COLUMN, 120);
    lv_obj_set_flex_grow(notes, 1);
    notice = paragraph(page, "");
    keyboard = lv_keyboard_create(page);
    lv_obj_set_size(keyboard, lv_pct(100), 155);
    lv_keyboard_set_textarea(keyboard, entry);
    visible(keyboard, false);
    lv_obj_add_event_cb(entry, [](lv_event_t *) { visible(keyboard, true); }, LV_EVENT_CLICKED, nullptr);
    lv_obj_add_event_cb(keyboard, [](lv_event_t *) { pin(); }, LV_EVENT_READY, nullptr);
    lv_obj_add_event_cb(keyboard, [](lv_event_t *) { visible(keyboard, false); }, LV_EVENT_CANCEL, nullptr);
}

void scheduleReminder() {
    static const char *targets[] = {"both", "self", "partner"};
    static const unsigned delays[] = {5, 15, 30, 60, 120, 1440};
    if (client.enqueueReminder(lv_textarea_get_text(remindEntry), targets[lv_dropdown_get_selected(target)],
                               delays[lv_dropdown_get_selected(delayChoice)])) {
        lv_textarea_set_text(remindEntry, "");
        visible(remindKeyboard, false);
    }
}

void reminderView(lv_obj_t *page) {
    layout(page, LV_FLEX_FLOW_COLUMN);
    auto *options = container(page, LV_FLEX_FLOW_ROW);
    target = choice(options, "Both homes\nThis home\nOther home", 192);
    delayChoice = choice(options, "In 5 min\nIn 15 min\nIn 30 min\nIn 1 hour\nIn 2 hours\nIn 24 hours", 160);
    lv_dropdown_set_selected(delayChoice, 1);
    auto *compose = container(page, LV_FLEX_FLOW_ROW);
    remindEntry = messageField(compose);
    lv_obj_set_flex_grow(remindEntry, 1);
    lv_obj_set_height(remindEntry, 44);
    lv_textarea_set_one_line(remindEntry, true);
    lv_textarea_set_max_length(remindEntry, 80);
    lv_textarea_set_placeholder_text(remindEntry, "Reminder message");
    button(compose, "Schedule", [](lv_event_t *) { scheduleReminder(); });
    reminders = container(page, LV_FLEX_FLOW_COLUMN, 110);
    lv_obj_set_flex_grow(reminders, 1);
    remindNotice = paragraph(page, "");
    remindKeyboard = lv_keyboard_create(page);
    lv_obj_set_size(remindKeyboard, lv_pct(100), 155);
    lv_keyboard_set_textarea(remindKeyboard, remindEntry);
    visible(remindKeyboard, false);
    lv_obj_add_event_cb(remindEntry, [](lv_event_t *) { visible(remindKeyboard, true); }, LV_EVENT_CLICKED, nullptr);
    lv_obj_add_event_cb(remindKeyboard, [](lv_event_t *) { scheduleReminder(); }, LV_EVENT_READY, nullptr);
    lv_obj_add_event_cb(remindKeyboard, [](lv_event_t *) { visible(remindKeyboard, false); }, LV_EVENT_CANCEL, nullptr);
}

String age(const char *at) {
    time_t fetched = utcTime(at);
    if (!clockReady() || !fetched) return "age unavailable";
    return String(long(std::max<time_t>(0, time(nullptr) - fetched) / 60)) + " min old";
}

bool isStale(JsonObjectConst source, const char *at) {
    const auto fetched = utcTime(at);
    return !strcmp(source["status"] | "", "stale")
        || (clockReady() && fetched && time(nullptr) - fetched >= (source["stale_after_seconds"] | 0));
}

String sourceText(JsonObjectConst source) {
    const char *fetched = source["fetched_at"] | "";
    String output;
    if (source["data"].isNull()) output = "Unavailable";
    else if (isStale(source, fetched)) output = "Stale";
    else if (!clockReady()) output = "Last saved reading";
    if (*fetched) {
        if (output.length()) output += '\n';
        output += String("Fetched ") + localTime(fetched) + "  |  " + age(fetched);
    }
    if (const char *observed = source["observed_at"] | static_cast<const char *>(nullptr))
        output += String("\nSource time ") + localTime(observed);
    if (const char *reason = source["reason"] | static_cast<const char *>(nullptr))
        output += String("\n") + displayText(reason);
    return output;
}

String lineStatusText(JsonArrayConst lines) {
    if (lines.isNull()) return "";
    String output;
    const char *headings[] = {"Affected", "Good service", "Status unavailable"};
    for (unsigned group = 0; group < 3; ++group) {
        bool heading = false;
        for (JsonObjectConst line : lines) {
            const char *value = line["status"] | "Unknown";
            const unsigned kind = !strcmp(value, "Good Service") ? 1
                : (!strcmp(value, "Unknown") || !strcmp(value, "Unavailable")) ? 2 : 0;
            if (kind != group) continue;
            if (!heading) {
                if (output.length()) output += "\n\n";
                output += headings[group];
                heading = true;
            }
            output += String("\n") + displayText(line["line"] | "") + "  |  " + displayText(value);
        }
        if (group == 0 && !heading) output = "No disruptions reported";
    }
    return output;
}

String commuteText(JsonObjectConst source, JsonObjectConst lineStatus) {
    if (source.isNull()) return "No saved commute";
    const char *fetched = source["fetched_at"] | "";
    String result;
    const bool stale = isStale(source, fetched);
    if (!clockReady()) result = "Waiting for the clock";
    else if (stale) result = "Arrival predictions stale";
    else if (source["data"].isNull()) result = "Arrivals unavailable";
    else {
        unsigned count = 0;
        time_t now = time(nullptr);
        for (JsonObjectConst train : source["data"].as<JsonArrayConst>()) {
            const auto at = utcTime(train["at"] | "");
            if (at <= now) continue;
            if (count) result += '\n';
            result += displayText(train["destination"] | "") + " | " + long((at - now + 59) / 60) + " min";
            if (++count == 2) break;
        }
        if (!count) result = "No upcoming trains reported";
    }
    const auto alerts = source["alerts"].as<JsonArrayConst>();
    if (isStale(lineStatus, lineStatus["fetched_at"] | "")) result += "\nRoute status stale";
    else if (!alerts.size()) result += "\nRoute status unavailable";
    for (JsonObjectConst alert : alerts) {
        result += String("\n") + displayText(alert["line"] | "") + " | " + displayText(alert["status"] | "");
    }
    if (*fetched) result += String("\nFetched ") + localTime(fetched);
    return result;
}

lv_obj_t *travelSource;

void briefingView(lv_obj_t *page) {
    layout(page, LV_FLEX_FLOW_COLUMN, 10);
    demo = paragraph(page, "DEMO BRIEFING");
    visible(demo, false);
    auto *arrivalsCard = panel(page);
    auto *arrivalsHeading = container(arrivalsCard, LV_FLEX_FLOW_ROW);
    lv_obj_set_style_pad_all(arrivalsHeading, 0, 0);
    lv_obj_set_flex_align(arrivalsHeading, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    label(arrivalsHeading, "Next trains", &lv_font_montserrat_22);
    commuteRoute = secondaryText(arrivalsHeading, "");
    lv_obj_set_style_text_align(commuteRoute, LV_TEXT_ALIGN_RIGHT, 0);
    lv_obj_set_flex_grow(commuteRoute, 1);
    commute = paragraph(arrivalsCard, "Waiting for commute", &lv_font_montserrat_18);
    auto *weatherCard = panel(page);
    label(weatherCard, "Weather", &lv_font_montserrat_22);
    weatherValue = paragraph(weatherCard, "", &lv_font_montserrat_22);
    visible(weatherValue, false);
    weather = secondaryText(weatherCard, "Unavailable");
    auto *travelCard = panel(page);
    label(travelCard, "TfL line status", &lv_font_montserrat_22);
    travelSource = secondaryText(travelCard, "Unavailable");
    travel = paragraph(travelCard, "", &lv_font_montserrat_18);
    visible(travel, false);
}

lv_obj_t *slider(lv_obj_t *page, int lo, int hi, int value, lv_event_cb_t callback) {
    auto *area = container(page, LV_FLEX_FLOW_COLUMN, 38);
    lv_obj_set_style_pad_top(area, 8, 0);
    auto *control = lv_slider_create(area);
    lv_obj_set_size(control, lv_pct(94), 20);
    lv_obj_set_style_bg_color(control, lv_color_hex(palette->field), LV_PART_MAIN);
    lv_obj_set_style_border_color(control, lv_color_hex(palette->border), LV_PART_MAIN);
    lv_obj_set_style_border_width(control, 1, LV_PART_MAIN);
    lv_obj_set_style_bg_color(control, lv_color_hex(palette->secondary), LV_PART_INDICATOR);
    lv_obj_set_style_bg_color(control, lv_color_hex(palette->secondary), LV_PART_KNOB);
    lv_slider_set_range(control, lo, hi);
    lv_slider_set_value(control, value, LV_ANIM_OFF);
    lv_obj_add_event_cb(control, callback, LV_EVENT_RELEASED, nullptr);
    return control;
}

void adjustQuiet(lv_event_t *event) {
    const auto action = reinterpret_cast<intptr_t>(lv_event_get_user_data(event));
    bool start = abs(action) == 1;
    auto &value = start ? quietStart : quietEnd;
    value = (value + (action > 0 ? 15 : 1425)) % 1440;
    if (saveRoomSettings) roomSettings.putUShort(start ? "start" : "end", value);
}

void refreshQuiet() {
    struct tm local{};
    if (clockReady()) {
        auto now = time(nullptr);
        localtime_r(&now, &local);
    }
    unsigned minute = local.tm_hour * 60 + local.tm_min;
    bool active = quietEnabled && clockReady() && quietStart != quietEnd
        && (quietStart < quietEnd ? minute >= quietStart && minute < quietEnd
                                  : minute >= quietStart || minute < quietEnd);
    unsigned level = active ? std::min(manualBrightness, 15U) : manualBrightness;
    if (hasScreenBrightness() && level != appliedBrightness) {
        screenBrightness(level);
        appliedBrightness = level;
    }
    char message[80];
    snprintf(message, sizeof(message), "%02u:%02u to %02u:%02u | %s",
             quietStart / 60, quietStart % 60, quietEnd / 60, quietEnd % 60,
             !quietEnabled ? "Off" : !clockReady() ? "Waiting for clock" : active ? "Active" : "Scheduled");
    setText(quietLabel, message);
}

void roomView(lv_obj_t *page) {
    layout(page, LV_FLEX_FLOW_COLUMN, 10);
    lv_obj_set_style_pad_gap(page, 6, 0);
    auto *appearance = container(page, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(appearance, LV_FLEX_ALIGN_SPACE_BETWEEN, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    label(appearance, "Theme");
    auto *themes = choice(appearance, "Petal\nFocus\nDark", 156);
    lv_dropdown_set_selected(themes, themeIndex);
    lv_obj_add_event_cb(themes, [](lv_event_t *event) {
        requestedTheme = lv_dropdown_get_selected(lv_event_get_target(event));
    }, LV_EVENT_VALUE_CHANGED, nullptr);
    label(page, "Room lighting", &lv_font_montserrat_22);
    auto *powerRow = container(page, LV_FLEX_FLOW_ROW);
    lv_obj_set_style_pad_all(powerRow, 0, 0);
    lv_obj_set_flex_align(powerRow, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    lampStatus = secondaryText(powerRow, "");
    lv_obj_set_flex_grow(lampStatus, 1);
    powerButton = button(powerRow, "Turn on", [](lv_event_t *) { lamp.set(LampControl::Power, !lamp.state().power); });
    powerLabel = lv_obj_get_child(powerButton, 0);
    brightnessLabel = label(page, "Lamp brightness");
    brightness = slider(page, 1, 100, 50, [](lv_event_t *e) {
        lamp.set(LampControl::Brightness, lv_slider_get_value(lv_event_get_target(e)));
    });
    temperatureLabel = label(page, "White temperature");
    temperature = slider(page, 153, 500, 300, [](lv_event_t *e) {
        lamp.set(LampControl::Temperature, lv_slider_get_value(lv_event_get_target(e)));
    });
    auto *lightingActions = container(page, LV_FLEX_FLOW_ROW_WRAP);
    lv_obj_set_style_pad_all(lightingActions, 0, 0);
    scenes = container(lightingActions, LV_FLEX_FLOW_ROW);
    lv_obj_set_width(scenes, LV_SIZE_CONTENT);
    lv_obj_set_style_pad_all(scenes, 0, 0);
    struct Scene { const char *name; int level; };
    for (const auto &scene : {Scene{"Read", 80}, Scene{"Relax", 32}, Scene{"Night", 8}})
        button(scenes, scene.name, [](lv_event_t *event) {
            lamp.set(LampControl::Scene, reinterpret_cast<intptr_t>(lv_event_get_user_data(event)));
        }, reinterpret_cast<void *>(static_cast<intptr_t>(scene.level)));
    hueScanButton = button(lightingActions, "Find Hue bulb", [](lv_event_t *) {
        if (!lamp.scanHue()) setText(hueSetupHint, "Could not start the Bluetooth scan.");
    });
    hueSetupHint = secondaryText(page, "");
    for (uintptr_t index = 0; index < MaxHueCandidates; ++index) {
        hueChoices[index] = button(page, "", [](lv_event_t *event) {
            const auto candidate = reinterpret_cast<uintptr_t>(lv_event_get_user_data(event));
            if (!lamp.pairHue(candidate, displayedHueScan)) setText(hueSetupHint, "Could not start pairing.");
        }, reinterpret_cast<void *>(index));
        lv_obj_set_width(hueChoices[index], lv_pct(100));
        visible(hueChoices[index], false);
    }
    if (hasScreenBrightness()) {
        label(page, "Screen brightness");
        slider(page, 12, 100, manualBrightness, [](lv_event_t *e) {
            manualBrightness = lv_slider_get_value(lv_event_get_target(e));
            refreshQuiet();
        });
    }
    label(page, "Quiet hours", &lv_font_montserrat_22);
    quietLabel = paragraph(page, "");
    auto *toggleRow = container(page, LV_FLEX_FLOW_ROW);
    quietButton = button(toggleRow, quietEnabled ? "Turn off" : "Turn on", [](lv_event_t *) {
        quietEnabled = !quietEnabled;
        if (saveRoomSettings) roomSettings.putBool("enabled", quietEnabled);
        setText(lv_obj_get_child(quietButton, 0), quietEnabled ? "Turn off" : "Turn on");
        refreshQuiet();
    });
    auto *times = container(page, LV_FLEX_FLOW_ROW_WRAP);
    for (intptr_t action : {-1, 1, -2, 2})
        button(times, action == -1 ? "Start -" : action == 1 ? "Start +" : action == -2 ? "End -" : "End +",
               adjustQuiet, reinterpret_cast<void *>(action));
    if (environment.reading().status == EnvironmentStatus::Disabled)
        label(page, "Sensor not connected");
}

const char *refreshHueSetup(const LampState &lampState) {
    const auto setup = lamp.setupState();
    const bool choosing = setup.status == HueSetupStatus::Choose;
    const bool busy = choosing || setup.status == HueSetupStatus::Scanning || setup.status == HueSetupStatus::Pairing;
    const bool showScan = !busy && lampState.status != LampStatus::Simulation;
    visible(hueScanButton, showScan);
    if (showScan) setText(lv_obj_get_child(hueScanButton, 0), lampState.status == LampStatus::Connected
        ? "Change bulb" : "Find Hue bulb");
    displayedHueScan = setup.scan;
    for (unsigned i = 0; i < MaxHueCandidates; ++i) {
        const bool show = choosing && i < setup.count;
        visible(hueChoices[i], show);
        if (show) setText(lv_obj_get_child(hueChoices[i], 0), setup.names[i]);
    }
    const char *headline = nullptr;
    const char *hint = "";
    switch (setup.status) {
    case HueSetupStatus::Idle:
        if (lampState.status == LampStatus::Unconfigured)
            hint = "Make the bulb discoverable in the Hue app, then tap Find Hue bulb.";
        break;
    case HueSetupStatus::Scanning:
        headline = "Looking for Hue bulbs";
        break;
    case HueSetupStatus::Choose:
        headline = "Tap your bulb below";
        break;
    case HueSetupStatus::Pairing:
        headline = "Connecting to your Hue bulb";
        hint = "This can take a few seconds. Leave the bulb powered on.";
        break;
    case HueSetupStatus::NotFound:
        headline = "No Hue bulbs found";
        hint = "Check the bulb has power and tap Make Discoverable in the Hue app.";
        break;
    case HueSetupStatus::SelectionExpired:
        headline = "Hue scan expired";
        hint = "Tap Find Hue bulb to scan again.";
        break;
    case HueSetupStatus::BluetoothUnavailable:
        headline = "Bluetooth could not start";
        hint = "Try Find Hue bulb again.";
        break;
    case HueSetupStatus::ConnectionFailed:
        headline = "Could not reach the Hue bulb";
        hint = "Make it discoverable in the Hue app, then leave the app and try again.";
        break;
    case HueSetupStatus::BondRejected:
        headline = "Hue pairing was rejected";
        hint = "Open Make Discoverable again in the Hue app, then retry.";
        break;
    case HueSetupStatus::LampUnreadable:
        headline = "Could not read lamp controls";
        hint = "Check the selected device is your Bluetooth Hue bulb.";
        break;
    case HueSetupStatus::StorageError:
        headline = "Could not save this bulb";
        break;
    }
    visible(hueSetupHint, *hint);
    if (*hint) setText(hueSetupHint, hint);
    return headline;
}

void refreshRoom() {
    const LampState state = lamp.state();
    const bool available = state.status == LampStatus::Connected || state.status == LampStatus::Simulation;
    const bool dim = available && state.brightness > 0;
    const bool warm = available && state.cool > 0 && state.warm > state.cool;
    String detail;
    switch (state.status) {
    case LampStatus::Unconfigured: detail = "Bulb setup needed"; break;
    case LampStatus::Reconnecting: detail = "Looking for room bulb"; break;
    case LampStatus::Unavailable: detail = "Bulb unavailable"; break;
    case LampStatus::Connected: detail = state.power ? "Hue connected | On" : "Hue connected | Off"; break;
    case LampStatus::Simulation: detail = state.power ? "SIMULATED lamp | On" : "SIMULATED lamp | Off"; break;
    }
    if (available && state.model[0]) detail += String(" | ") + state.model;
    if (available && state.firmware[0]) detail += String("  ") + state.firmware;
    if (available && state.commandFailed) detail += "\nLast lamp command failed";
    const char *pairingStatus = refreshHueSetup(state);
    setText(lampStatus, pairingStatus ? String(pairingStatus) : detail);
    setText(powerLabel, state.power ? "Turn off" : "Turn on");
    visible(powerButton, available);
    visible(scenes, dim);
    refreshQuiet();
    visible(brightnessLabel, dim);
    visible(lv_obj_get_parent(brightness), dim);
    visible(temperatureLabel, warm);
    visible(lv_obj_get_parent(temperature), warm);
    if (dim && !lv_slider_is_dragged(brightness)) {
        lv_slider_set_value(brightness, state.brightness, LV_ANIM_OFF);
        setText(brightnessLabel, String("Lamp brightness (") + state.brightness + "%)");
    }
    if (warm && !lv_slider_is_dragged(temperature)) {
        lv_slider_set_range(temperature, state.cool, state.warm);
        if (state.mired) lv_slider_set_value(temperature, state.mired, LV_ANIM_OFF);
    }
    if (warm) setText(temperatureLabel, state.mired
        ? String("White temperature (") + (1000000 / state.mired) + " K)" : "White temperature (colour active)");
}

struct ConnectCode {
    const char *payload;
    const char *hint;
};

ConnectCode PhoneCode{nullptr, "Scan on the same network to pin a note."};
ConnectCode WifiCode{nullptr, "Scan with your phone to join the room Wi-Fi."};
lv_obj_t *connectQr, *connectFrame, *connectHint, *wifiLabel, *updateLabel;
lv_obj_t *setupButton, *cancelSetupButton, *wifiButton, *roomCodes;
WifiSetup renderedSetup;
bool redrawSetup;

void renderConnectCode(const char *payload, const char *hint) {
    const bool ready = connectQr && payload && lv_qrcode_update(connectQr, payload, strlen(payload)) == LV_RES_OK;
    visible(connectFrame, ready);
    lv_label_set_text(connectHint, !payload || ready ? hint : "Connection code could not be drawn");
}

void showConnectCode(lv_event_t *event) {
    auto *code = static_cast<const ConnectCode *>(lv_event_get_user_data(event));
    renderConnectCode(code->payload, code->hint);
}

void refreshWifiSetup() {
    const auto setup = wifiSetup();
    const bool paused = setup == WifiSetup::Paused || setup == WifiSetup::ReconnectFailed;
    setText(wifiLabel, paused ? "Wi-Fi off" : wifiConnected() ? "Wi-Fi connected" : "Wi-Fi disconnected");
    if (setup == renderedSetup && !redrawSetup) return;
    renderedSetup = setup;
    redrawSetup = false;
    const bool active = setup == WifiSetup::Starting || setup == WifiSetup::Scanning || setup == WifiSetup::Joining;
    const bool switching = setup == WifiSetup::Disconnecting || setup == WifiSetup::Reconnecting;
    visible(updateLabel, !active);
    visible(wifiLabel, !active);
    visible(setupButton, !active && !switching && !paused);
    visible(cancelSetupButton, active);
    visible(wifiButton, !active && !switching && hasWifiSettings());
    setText(lv_obj_get_child(wifiButton, 0), paused ? "Reconnect Wi-Fi" : "Disconnect Wi-Fi");
    visible(roomCodes, !active && !switching && !paused && (*PhoneCode.payload || *WifiCode.payload));
    switch (setup) {
    case WifiSetup::Starting:
        renderConnectCode(nullptr, "Starting the setup network...");
        break;
    case WifiSetup::Scanning:
        renderConnectCode(wifiSetupCode(),
            "Scan to join the setup network. If the form does not open, visit http://192.168.4.1");
        break;
    case WifiSetup::Joining:
        renderConnectCode(nullptr, "Joining your home Wi-Fi...");
        break;
    case WifiSetup::Saved:
        renderConnectCode(nullptr, "Wi-Fi saved for this display.");
        break;
    case WifiSetup::Rejected:
        renderConnectCode(nullptr, "Could not join. Check the 2.4 GHz network name and password, then try again.");
        break;
    case WifiSetup::Unavailable:
        renderConnectCode(nullptr, "Could not complete Wi-Fi setup. Try again.");
        break;
    case WifiSetup::Expired:
        renderConnectCode(nullptr, "Setup timed out. Tap Set up Wi-Fi to try again.");
        break;
    case WifiSetup::Idle:
        renderConnectCode(nullptr, "Use Set up Wi-Fi to join or change networks from your phone.");
        break;
    case WifiSetup::Disconnecting:
        renderConnectCode(nullptr, "Turning Wi-Fi off...");
        break;
    case WifiSetup::Paused:
        renderConnectCode(nullptr, "Room lighting stays available over Bluetooth.");
        break;
    case WifiSetup::Reconnecting:
        renderConnectCode(nullptr, "Turning Wi-Fi back on...");
        break;
    case WifiSetup::DisconnectFailed:
        renderConnectCode(nullptr, "Could not turn Wi-Fi off. Try Disconnect Wi-Fi again.");
        break;
    case WifiSetup::ReconnectFailed:
        renderConnectCode(nullptr, "Could not turn Wi-Fi back on. Try Reconnect Wi-Fi again.");
        break;
    }
}

void connectView(lv_obj_t *page) {
    PhoneCode.payload = device.phoneUrl;
    WifiCode.payload = device.wifiQr;
    layout(page, LV_FLEX_FLOW_COLUMN, 10);
    lv_obj_set_flex_align(page, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    updateLabel = secondaryText(page, "");
    wifiLabel = paragraph(page, "", &lv_font_montserrat_22);
    auto *row = container(page, LV_FLEX_FLOW_ROW_WRAP);
    setupButton = button(row, "Set up Wi-Fi", [](lv_event_t *) { beginWifiSetup(); });
    cancelSetupButton = button(row, "Cancel setup", [](lv_event_t *) { cancelWifiSetup(); });
    wifiButton = button(row, "Disconnect Wi-Fi", [](lv_event_t *) { toggleSavedWifi(); });
    roomCodes = container(page, LV_FLEX_FLOW_ROW);
    if (*PhoneCode.payload) button(roomCodes, "Send a note", showConnectCode, &PhoneCode);
    if (*WifiCode.payload) button(roomCodes, "Guest Wi-Fi", showConnectCode, &WifiCode);
    connectHint = secondaryText(page, "");
    // Keep a four-module white quiet zone around the encoded modules.
    connectFrame = container(page, LV_FLEX_FLOW_COLUMN);
    lv_obj_set_width(connectFrame, LV_SIZE_CONTENT);
    lv_obj_set_style_bg_opa(connectFrame, LV_OPA_COVER, 0);
    lv_obj_set_style_bg_color(connectFrame, lv_color_white(), 0);
    lv_obj_set_style_pad_all(connectFrame, 25, 0);
    connectQr = lv_qrcode_create(connectFrame, 172, lv_color_black(), lv_color_white());
    redrawSetup = true;
    refreshWifiSetup();
    if (wifiSetup() == WifiSetup::Idle && *PhoneCode.payload)
        renderConnectCode(PhoneCode.payload, PhoneCode.hint);
}

void startUi() {
    auto *display = lv_disp_get_default();
    lv_disp_set_theme(display, lv_theme_default_init(display, lv_color_hex(palette->action), lv_color_hex(palette->secondary),
                                                    palette->dark, &lv_font_montserrat_20));
    auto *root = lv_scr_act();
    lv_obj_set_style_bg_color(root, lv_color_hex(palette->background), 0);
    layout(root, LV_FLEX_FLOW_COLUMN, 0);
    lv_obj_set_style_pad_gap(root, 0, 0);
    auto *heading = container(root, LV_FLEX_FLOW_ROW, 56);
    lv_obj_set_style_bg_color(heading, lv_color_hex(palette->header), 0);
    lv_obj_set_style_bg_opa(heading, LV_OPA_COVER, 0);
    lv_obj_set_style_pad_hor(heading, 14, 0);
    lv_obj_set_flex_align(heading, LV_FLEX_ALIGN_SPACE_BETWEEN, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    label(heading, device.name, &lv_font_montserrat_28);
    status = label(heading, "Starting", &lv_font_montserrat_18);
    lv_obj_set_style_text_color(status, lv_color_hex(palette->secondary), 0);
    tabs = lv_tabview_create(root, LV_DIR_TOP, 48);
    lv_obj_set_style_bg_color(tabs, lv_color_hex(palette->background), 0);
    auto *rail = lv_tabview_get_tab_btns(tabs);
    lv_obj_set_style_bg_color(rail, lv_color_hex(palette->header), LV_PART_MAIN);
    lv_obj_set_style_text_color(rail, lv_color_hex(palette->text), LV_PART_ITEMS);
    lv_obj_set_style_text_font(rail, &lv_font_montserrat_18, LV_PART_ITEMS);
    lv_obj_set_style_bg_color(rail, lv_color_hex(palette->action), LV_PART_ITEMS | LV_STATE_CHECKED);
    lv_obj_set_style_bg_opa(rail, LV_OPA_COVER, LV_PART_ITEMS | LV_STATE_CHECKED);
    lv_obj_set_style_text_color(rail, lv_color_hex(palette->actionText), LV_PART_ITEMS | LV_STATE_CHECKED);
    lv_obj_set_style_border_side(rail, LV_BORDER_SIDE_BOTTOM, LV_PART_ITEMS | LV_STATE_CHECKED);
    lv_obj_set_style_border_color(rail, lv_color_hex(palette->actionText), LV_PART_ITEMS | LV_STATE_CHECKED);
    lv_obj_set_style_border_opa(rail, LV_OPA_COVER, LV_PART_ITEMS | LV_STATE_CHECKED);
    lv_obj_set_style_border_width(rail, 3, LV_PART_ITEMS | LV_STATE_CHECKED);
    lv_obj_set_width(tabs, lv_pct(100));
    lv_obj_set_flex_grow(tabs, 1);
    boardView(lv_tabview_add_tab(tabs, "Board"));
    briefingView(lv_tabview_add_tab(tabs, "Briefing"));
    roomView(lv_tabview_add_tab(tabs, "Room"));
    reminderView(lv_tabview_add_tab(tabs, "Remind"));
    connectView(lv_tabview_add_tab(tabs, "Connect"));
}

void updateTheme() {
    if (requestedTheme == themeIndex) return;
    const unsigned tab = lv_tabview_get_tab_act(tabs);
    const String noteDraft = lv_textarea_get_text(entry);
    const String reminderDraft = lv_textarea_get_text(remindEntry);
    const unsigned reminderTarget = lv_dropdown_get_selected(target);
    const unsigned reminderDelay = lv_dropdown_get_selected(delayChoice);
    closePhoto();
    lv_obj_clean(lv_scr_act());
    themeIndex = requestedTheme;
    palette = &Palettes[themeIndex];
    if (saveRoomSettings) roomSettings.putUChar("theme", themeIndex);
    Serial.printf("Display theme %u\n", themeIndex);
    startUi();
    lv_textarea_set_text(entry, noteDraft.c_str());
    lv_textarea_set_text(remindEntry, reminderDraft.c_str());
    lv_dropdown_set_selected(target, reminderTarget);
    lv_dropdown_set_selected(delayChoice, reminderDelay);
    lv_tabview_set_act(tabs, tab, LV_ANIM_OFF);
    refreshBoard();
    redrawBriefing = true;
}
}

void setup() {
    Serial.begin(115200);
    if (!startBoard()) {
        Serial.println("Display initialization failed. Check PCB revision and PSRAM settings.");
        return;
    }
    saveRoomSettings = roomSettings.begin("room", false);
    if (saveRoomSettings) {
        themeIndex = requestedTheme = std::min<unsigned>(roomSettings.getUChar("theme", 2), 2);
        palette = &Palettes[themeIndex];
        quietEnabled = roomSettings.getBool("enabled", true);
        quietStart = roomSettings.getUShort("start", quietStart) % 1440;
        quietEnd = roomSettings.getUShort("end", quietEnd) % 1440;
    }
    loadDeviceConfig();
    startWifi();
    startUi();
    if (!hasWifiSettings()) lv_tabview_set_act(tabs, 4, LV_ANIM_OFF);
    client.begin();
    lamp.begin();
    startUpdates();
    Serial.printf("Together Display ready | Build %lu | %s | Sensor not connected\n",
                  updateSequence(), displayText(device.name).c_str());
    updatedAt = millis();
}

void loop() {
    if (!lv_disp_get_default()) { delay(1000); return; }
    uint32_t now = millis();
    lv_tick_inc(now - updatedAt);
    updatedAt = now;
    client.tick();
    updateTheme();
    refreshPhoto();
    static bool clockWasReady = false;
    bool ready = clockReady();
    if (boardChanges != client.changes() || ready != clockWasReady
        || (ready && nextRoutineAt && time(nullptr) >= nextRoutineAt)) {
        clockWasReady = ready;
        boardChanges = client.changes();
        refreshBoard();
    }
    if (now - lastUi >= 300) {
        lastUi = now;
        String connection = client.online() ? "Connected" : "Offline";
        if (remindersDue) connection += String(" | ") + remindersDue + " due";
        else if (!client.online() && !client.board().isNull())
            connection += " | saved " + age(client.board()["generated_at"] | "");
        setText(status, connection);
        auto feed = client.feed();
        visible(demo, feed["demo"] == true);
        static unsigned renderedFeed = ~0U;
        static time_t renderedMinute = 0, renderedArrivals = 0;
        const time_t epoch = ready ? time(nullptr) : 0;
        const time_t minute = epoch / 60;
        if (redrawBriefing || renderedFeed != client.feedChanges() || renderedArrivals != epoch / 5) {
            renderedArrivals = epoch / 5;
            setText(commute, commuteText(feed["commute"].as<JsonObjectConst>(), feed["tfl"].as<JsonObjectConst>()));
        }
        if (redrawBriefing || renderedFeed != client.feedChanges() || renderedMinute != minute) {
            redrawBriefing = false;
            renderedFeed = client.feedChanges();
            renderedMinute = minute;
            const auto route = feed["commute"].as<JsonObjectConst>();
            visible(commuteRoute, !route.isNull());
            if (!route.isNull()) setText(commuteRoute,
                displayText(route["station"] | "") + " | " + displayText(route["direction"] | ""));
            const auto currentWeather = feed["weather"].as<JsonObjectConst>();
            const auto reading = currentWeather["data"].as<JsonObjectConst>();
            visible(weatherValue, !reading.isNull());
            if (!reading.isNull()) setText(weatherValue, String(reading["temperature_c"].as<float>(), 1)
                + " °C  |  " + displayText(reading["description"] | ""));
            setText(weather, sourceText(currentWeather));
            const auto lineStatus = feed["tfl"].as<JsonObjectConst>();
            setText(travelSource, sourceText(lineStatus));
            const auto lines = lineStatus["data"].as<JsonArrayConst>();
            visible(travel, !lines.isNull());
            if (!lines.isNull()) setText(travel, lineStatusText(lines));
        }
        refreshRoom();
        refreshWifiSetup();
        setText(updateLabel, String(updateStatus()) + " | Build " + updateSequence());
    }
    lv_timer_handler();
    delay(5);
}
