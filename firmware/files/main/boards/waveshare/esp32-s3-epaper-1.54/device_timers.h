#pragma once
// Timers and reminders that run on the device, so they ring without a chat being open.
// They are kept in memory: turning the device off clears them.
#include <array>
#include <string>
#include <mutex>
#include <esp_timer.h>

#include "application.h"
#include "assets/lang_config.h"
#include "mcp_server.h"

class DeviceTimers {
public:
    static DeviceTimers& Get() {
        static DeviceTimers instance;
        return instance;
    }

    void RegisterTools() {
        auto& server = McpServer::GetInstance();
        server.AddTool("self.timer.set",
            "Set a timer or a reminder that rings on this device after a delay. Use it for requests like "
            "'set a timer for 10 minutes' or 'remind me in an hour to call Sam'. Give the whole delay in "
            "seconds (10 minutes is 600). The label says what it is for, in a few words.",
            PropertyList({Property("seconds", kPropertyTypeInteger, 5, 86400),
                          Property("label", kPropertyTypeString, std::string("Timer"))}),
            [this](const PropertyList& p) -> ReturnValue {
                return Set(p["seconds"].value<int>(), p["label"].value<std::string>());
            });
        server.AddTool("self.timer.list", "List the timers and reminders still running and the time left.",
            PropertyList(), [this](const PropertyList&) -> ReturnValue { return List(); });
        server.AddTool("self.timer.cancel",
            "Cancel timers or reminders. Give the label to cancel one, or leave it empty to cancel all.",
            PropertyList({Property("label", kPropertyTypeString, std::string(""))}),
            [this](const PropertyList& p) -> ReturnValue { return Cancel(p["label"].value<std::string>()); });
    }

    // One line per running timer, for the idle screen.
    std::string Screen() {
        std::lock_guard<std::mutex> lock(mutex_);
        std::string out;
        for (auto& entry : entries_) {
            if (entry.due_us == 0) continue;
            int64_t left = (entry.due_us - esp_timer_get_time()) / 1000000;
            if (left < 0) left = 0;
            out += entry.label + ": " +
                   (left >= 3600 ? std::to_string(left / 3600) + " h " + std::to_string(left % 3600 / 60) + " min"
                    : left >= 60 ? std::to_string((left + 59) / 60) + " min" : std::to_string(left) + " s") + "\n";
        }
        return out;
    }

    // Stops the alarm if it is sounding. Returns false if nothing was ringing.
    bool StopRinging() {
        if (rings_left_ == 0) return false;
        rings_left_ = 0;
        esp_timer_stop(ring_timer_);
        Application::GetInstance().DismissAlert();
        return true;
    }

private:
    static constexpr int kRings = 10;
    static constexpr int64_t kRingGapUs = 3 * 1000000;
    struct Entry {
        esp_timer_handle_t timer = nullptr;
        int64_t due_us = 0;  // 0 means free
        std::string label;
    };
    std::array<Entry, 5> entries_;
    std::mutex mutex_;  // guards the labels, which the screen reads from another task
    esp_timer_handle_t ring_timer_ = nullptr;
    int rings_left_ = 0;
    bool was_idle_ = false;
    std::string ringing_label_;

    DeviceTimers() {
        for (auto& entry : entries_) {
            esp_timer_create_args_t args = {};
            args.callback = [](void* arg) {
                auto* due = static_cast<Entry*>(arg);
                Application::GetInstance().Schedule([due]() { Get().Fire(*due); });
            };
            args.arg = &entry;
            args.name = "user_timer";
            esp_timer_create(&args, &entry.timer);
        }
        esp_timer_create_args_t ring = {};
        ring.callback = [](void*) { Application::GetInstance().Schedule([]() { Get().Ring(); }); };
        ring.name = "user_ring";
        esp_timer_create(&ring, &ring_timer_);
    }

    static std::string Spoken(int64_t seconds) {
        std::string out;
        if (seconds >= 3600) out += std::to_string(seconds / 3600) + " hours ";
        if (seconds % 3600 >= 60) out += std::to_string(seconds % 3600 / 60) + " minutes ";
        if (seconds % 60 || out.empty()) out += std::to_string(seconds % 60) + " seconds";
        return out;
    }

    std::string Set(int seconds, std::string label) {
        if (label.empty()) label = "Timer";
        if (label.size() > 40) label.resize(40);
        for (auto& entry : entries_) {
            if (entry.due_us != 0) continue;
            {
                std::lock_guard<std::mutex> lock(mutex_);
                entry.label = label;
            }
            entry.due_us = esp_timer_get_time() + seconds * 1000000LL;
            esp_timer_start_once(entry.timer, seconds * 1000000ULL);
            return "Set '" + label + "' for " + Spoken(seconds) + " from now.";
        }
        return "Five timers are already running. Cancel one first.";
    }

    std::string List() {
        std::string out;
        for (auto& entry : entries_) {
            if (entry.due_us == 0) continue;
            int64_t left = (entry.due_us - esp_timer_get_time()) / 1000000;
            out += "'" + entry.label + "': " + Spoken(left > 0 ? left : 0) + " left. ";
        }
        return out.empty() ? "No timers are running." : out;
    }

    std::string Cancel(const std::string& label) {
        int count = 0;
        for (auto& entry : entries_) {
            if (entry.due_us == 0 || (!label.empty() && entry.label != label)) continue;
            esp_timer_stop(entry.timer);
            entry.due_us = 0;
            count++;
        }
        bool silenced = StopRinging();
        if (count == 0 && !silenced) return label.empty() ? "No timers are running." : "No timer has that name. " + List();
        return "Cancelled.";
    }

    void Fire(Entry& entry) {
        // A timer cancelled or replaced after its callback was queued must not ring.
        if (entry.due_us == 0 || entry.due_us > esp_timer_get_time()) return;
        entry.due_us = 0;
        ringing_label_ = entry.label;
        rings_left_ = kRings;
        was_idle_ = false;
        esp_timer_stop(ring_timer_);
        esp_timer_start_periodic(ring_timer_, kRingGapUs);
        Ring();
    }

    void Ring() {
        if (rings_left_ == 0) return;
        auto& app = Application::GetInstance();
        bool idle = app.GetDeviceState() == kDeviceStateIdle;
        // Waking the device to talk to it silences the alarm.
        if (was_idle_ && !idle) {
            rings_left_ = 0;
            esp_timer_stop(ring_timer_);
            return;
        }
        was_idle_ = was_idle_ || idle;
        rings_left_--;
        app.Alert("Timer", ringing_label_.c_str(), "happy", Lang::Sounds::OGG_SUCCESS);
        if (rings_left_ == 0) {
            esp_timer_stop(ring_timer_);
            app.DismissAlert();
        }
    }
};
