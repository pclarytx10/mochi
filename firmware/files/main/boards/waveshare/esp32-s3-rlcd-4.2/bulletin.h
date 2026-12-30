#pragma once
// Idle screen for the RLCD 4.2 (400x300): date, time, outside weather, running timers,
// dated reminders (both from the voice server) and a sleeping cat. Hidden whenever the device is busy or showing a message.
#include <ctime>
#include <cstdio>
#include <mutex>
#include <string>
#include <vector>
#include <cJSON.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <esp_heap_caps.h>
#include <esp_log.h>
#include <esp_timer.h>
#include <lvgl.h>

#include "application.h"
#include "assets/lang_config.h"
#include "board.h"
#include "bulletin_cat.h"
#include "custom_lcd_display.h"
#include "device_key.h"
#include "device_timers.h"
#include "system_info.h"

class Bulletin {
public:
    static void Start(CustomLcdDisplay* display) { static Bulletin instance(display); }

private:
    struct Reminder {
        std::string text, when, date, time;
    };
    // What the server last sent. Written by the fetch task, read by the screen.
    struct Data {
        bool has_weather = false;
        int temp = 0, humidity = 0, high = 0, low = 0;
        std::string place, sky;
        std::vector<Reminder> reminders;
        int64_t weather_us = 0;
        int64_t reminders_us = 0;
    };

    CustomLcdDisplay* display_;
    lv_obj_t* panel_ = nullptr;
    lv_obj_t *day_, *date_, *clock_, *temp_, *weather_, *list_;
    std::mutex mutex_;
    Data data_;
    std::vector<std::string> rung_;  // reminders already sounded
    int ringing_ticks_ = 0;

    explicit Bulletin(CustomLcdDisplay* display) : display_(display) {
        xTaskCreate([](void* arg) { static_cast<Bulletin*>(arg)->FetchLoop(); }, "bulletin", 8192, this, 1, nullptr);
        DisplayLockGuard lock(display_);
        lv_timer_create([](lv_timer_t* t) { static_cast<Bulletin*>(lv_timer_get_user_data(t))->Tick(); }, 1000, this);
    }

    // Fetches when the device goes idle (a chat may have added a reminder) and every 5 minutes.
    void FetchLoop() {
        int64_t last_us = 0;
        bool was_idle = false;
        while (true) {
            vTaskDelay(pdMS_TO_TICKS(2000));
            bool idle = Application::GetInstance().GetDeviceState() == kDeviceStateIdle;
            int64_t age = esp_timer_get_time() - last_us;
            if (idle && (last_us == 0 || age > 300 * 1000000LL || (!was_idle && age > 10 * 1000000LL))) {
                Fetch();
                last_us = esp_timer_get_time();
            }
            was_idle = idle;
        }
    }

    static std::string Text(const cJSON* object, const char* name) {
        const cJSON* item = cJSON_GetObjectItem(object, name);
        return cJSON_IsString(item) ? item->valuestring : "";
    }

    static int Number(const cJSON* object, const char* name) {
        const cJSON* item = cJSON_GetObjectItem(object, name);
        return cJSON_IsNumber(item) ? item->valueint : 0;
    }

    void Fetch() {
        auto& board = Board::GetInstance();
        auto http = board.GetNetwork()->CreateHttp(3);
        http->SetHeader("Device-Id", SystemInfo::GetMacAddress().c_str());
        if (!DeviceKey().empty()) http->SetHeader("X-Device-Key", DeviceKey().c_str());
        http->SetHeader("Client-Id", board.GetUuid().c_str());
        if (!http->Open("GET", std::string(CONFIG_OTA_URL) + "?bulletin=1")) {
            ESP_LOGW("Bulletin", "could not reach the server");
            return;
        }
        auto code = http->GetStatusCode();
        int status = code ? *code : -1;
        std::string body;
        if (status == 200) body = http->ReadAll();
        http->Close();
        cJSON* root = cJSON_Parse(body.c_str());
        if (root == nullptr) {
            ESP_LOGW("Bulletin", "no data from the server (status %d)", status);
            return;
        }
        std::lock_guard<std::mutex> lock(mutex_);
        const cJSON* weather = cJSON_GetObjectItem(root, "weather");
        if (cJSON_IsNumber(cJSON_GetObjectItem(weather, "temp"))) {
            data_.has_weather = true;
            data_.weather_us = esp_timer_get_time();
            data_.temp = Number(weather, "temp");
            data_.humidity = Number(weather, "humidity");
            data_.high = Number(weather, "high");
            data_.low = Number(weather, "low");
            data_.place = Text(weather, "place");
            data_.sky = Text(weather, "sky");
        }
        data_.reminders.clear();
        data_.reminders_us = esp_timer_get_time();
        const cJSON* item = nullptr;
        cJSON_ArrayForEach(item, cJSON_GetObjectItem(root, "reminders")) {
            data_.reminders.push_back({Text(item, "text"), Text(item, "when"), Text(item, "date"), Text(item, "time")});
        }
        ESP_LOGI("Bulletin", "outside %d F, %d%% humidity, %d reminders", data_.temp, data_.humidity,
                 int(data_.reminders.size()));
        cJSON_Delete(root);
    }

    // A reminder with a clock time sounds once when that time arrives (up to 10 minutes late).
    void Ring(const struct tm& local) {
        auto& app = Application::GetInstance();
        if (ringing_ticks_ > 0 && --ringing_ticks_ == 0) app.Schedule([]() { Application::GetInstance().DismissAlert(); });
        if (app.GetDeviceState() != kDeviceStateIdle) return;
        char today[16];
        strftime(today, sizeof(today), "%Y-%m-%d", &local);
        std::lock_guard<std::mutex> lock(mutex_);
        for (const auto& r : data_.reminders) {
            int hour = 0, minute = 0;
            if (r.date != today || sscanf(r.time.c_str(), "%d:%d", &hour, &minute) != 2) continue;
            int late = (local.tm_hour - hour) * 60 + local.tm_min - minute;
            std::string key = r.date + r.time + r.text;
            bool done = false;
            for (const auto& k : rung_) done = done || k == key;
            if (late < 0 || late > 10 || done) continue;
            rung_.push_back(key);
            ringing_ticks_ = 60;
            std::string text = r.text;
            app.Schedule([text]() {
                Application::GetInstance().Alert("Reminder", text.c_str(), "happy", Lang::Sounds::OGG_SUCCESS);
            });
            break;
        }
    }

    static std::string Clock12(const std::string& time) {
        int hour = 0, minute = 0;
        if (sscanf(time.c_str(), "%d:%d", &hour, &minute) != 2) return "";
        char out[16];
        snprintf(out, sizeof(out), " %d:%02d%s", (hour + 11) % 12 + 1, minute, hour < 12 ? "am" : "pm");
        return out;
    }

    lv_obj_t* Label(int x, int y, const lv_font_t* font, const char* text) {
        lv_obj_t* label = lv_label_create(panel_);
        if (font != nullptr) lv_obj_set_style_text_font(label, font, 0);
        lv_obj_set_pos(label, x, y);
        lv_label_set_text(label, text);
        return label;
    }

    void Line(int y, int width) {
        lv_obj_t* line = lv_obj_create(panel_);
        lv_obj_remove_style_all(line);
        lv_obj_set_pos(line, 12, y);
        lv_obj_set_size(line, width, 2);
        lv_obj_set_style_bg_color(line, lv_color_black(), 0);
        lv_obj_set_style_bg_opa(line, LV_OPA_COVER, 0);
    }

    void Cat() {
        static lv_image_dsc_t image = {};
        const size_t size = BULLETIN_CAT_SIZE * BULLETIN_CAT_SIZE * sizeof(uint16_t);
        auto pixels = static_cast<uint16_t*>(heap_caps_malloc(size, MALLOC_CAP_SPIRAM));
        if (pixels == nullptr) return;
        const int row = (BULLETIN_CAT_SIZE + 7) / 8;
        for (int y = 0; y < BULLETIN_CAT_SIZE; y++) {
            for (int x = 0; x < BULLETIN_CAT_SIZE; x++) {
                bool white = bulletin_cat[y * row + x / 8] & (0x80 >> (x % 8));
                pixels[y * BULLETIN_CAT_SIZE + x] = white ? 0xFFFF : 0x0000;
            }
        }
        image.header.magic = LV_IMAGE_HEADER_MAGIC;
        image.header.cf = LV_COLOR_FORMAT_RGB565;
        image.header.w = BULLETIN_CAT_SIZE;
        image.header.h = BULLETIN_CAT_SIZE;
        image.header.stride = BULLETIN_CAT_SIZE * sizeof(uint16_t);
        image.data_size = size;
        image.data = reinterpret_cast<const uint8_t*>(pixels);
        lv_obj_t* cat = lv_image_create(panel_);
        lv_image_set_src(cat, &image);
        lv_obj_set_pos(cat, 238, 142);
    }

    void Build() {
        panel_ = lv_obj_create(lv_screen_active());
        lv_obj_remove_style_all(panel_);
        lv_obj_set_size(panel_, 400, 300);
        lv_obj_set_pos(panel_, 0, 0);
        lv_obj_set_style_bg_color(panel_, lv_color_white(), 0);
        lv_obj_set_style_bg_opa(panel_, LV_OPA_COVER, 0);
        lv_obj_set_style_text_color(panel_, lv_color_black(), 0);
        lv_obj_remove_flag(panel_, LV_OBJ_FLAG_SCROLLABLE);
        Cat();
        day_ = Label(12, 6, &lv_font_montserrat_28, "");
        date_ = Label(12, 38, nullptr, "");
        clock_ = Label(0, 8, &lv_font_montserrat_48, "");
        lv_obj_align(clock_, LV_ALIGN_TOP_RIGHT, -12, 8);
        Line(66, 376);
        temp_ = Label(12, 82, &lv_font_montserrat_48, "--\u00b0");
        weather_ = Label(128, 72, nullptr, "Outside");
        Line(158, 220);
        list_ = Label(12, 166, nullptr, "");
        lv_obj_set_size(list_, 224, 100);
        lv_label_set_long_mode(list_, LV_LABEL_LONG_CLIP);
        Label(12, 272, nullptr, "Say \"Hey Mochi\"");
    }

    void Tick() {
        time_t now = time(nullptr);
        struct tm local = {};
        localtime_r(&now, &local);
        if (local.tm_year >= 125) Ring(local);
        bool show = Application::GetInstance().GetDeviceState() == kDeviceStateIdle &&
                    local.tm_year >= 125 && !display_->HasMessage();
        if (!show) {
            if (panel_ != nullptr) lv_obj_add_flag(panel_, LV_OBJ_FLAG_HIDDEN);
            return;
        }
        if (panel_ == nullptr) {
            Build();
        }
        lv_obj_remove_flag(panel_, LV_OBJ_FLAG_HIDDEN);
        lv_obj_move_foreground(panel_);

        char text[32];
        strftime(text, sizeof(text), "%A", &local);
        lv_label_set_text(day_, text);
        strftime(text, sizeof(text), "%B ", &local);
        lv_label_set_text_fmt(date_, "%s%d", text, local.tm_mday);
        lv_label_set_text_fmt(clock_, "%d:%02d", (local.tm_hour + 11) % 12 + 1, local.tm_min);
        std::string list = DeviceTimers::Get().Screen();
        {
            std::lock_guard<std::mutex> lock(mutex_);
            // Weather more than an hour old is not shown as current.
            if (data_.has_weather && esp_timer_get_time() - data_.weather_us < 3600 * 1000000LL) {
                lv_label_set_text_fmt(temp_, "%d\u00b0", data_.temp);
                lv_label_set_text_fmt(weather_, "%s: %s\n%d%% humidity\nHigh %d  Low %d", data_.place.c_str(),
                                      data_.sky.c_str(), data_.humidity, data_.high, data_.low);
            } else {
                lv_label_set_text(temp_, "--\u00b0");
                lv_label_set_text(weather_, "No outside\nweather yet");
            }
            // Like the weather, a list more than an hour old is not shown: "tomorrow" may no longer be true.
            if (data_.reminders_us != 0 && esp_timer_get_time() - data_.reminders_us < 3600 * 1000000LL) {
                for (const auto& r : data_.reminders) list += r.text + ": " + r.when + Clock12(r.time) + "\n";
            } else {
                list += "No list from server";
            }
        }
        lv_label_set_text(list_, list.empty() ? "Nothing coming up" : list.c_str());
    }
};
