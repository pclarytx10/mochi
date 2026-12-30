#!/usr/bin/env python3
"""Adds Mochi to the Waveshare ESP32-S3-RLCD-4.2 board code: cat and chat layout, timers,
the idle screen and a smaller text font. Run after applying mochi-v2.6.0.patch and copying
firmware/files. Run make_images.py first. Safe to run again.

Usage: patch_rlcd.py <firmware source folder>
"""
import pathlib
import shutil
import sys

here = pathlib.Path(__file__).resolve().parent
root = pathlib.Path(sys.argv[1])
boards = root / "main/boards/waveshare"
d = boards / "esp32-s3-rlcd-4.2"

shutil.copy(here / "cat_images.h", d)
shutil.copy(here / "bulletin_cat.h", d)
shutil.copy(boards / "esp32-s3-epaper-1.54/device_timers.h", d)

# --- cat and chat layout ---

h = d / "custom_lcd_display.h"
s = h.read_text()
if "SetEmotion" not in s:
    anchor = "    ~CustomLcdDisplay();\n"
    assert s.count(anchor) == 1
    h.write_text(s.replace(anchor, anchor + "\n"
        "    // The cat mascot replaces the stock face.\n"
        "    void SetupUI() override;\n"
        "    bool SetEmotion(const char* emotion) override;\n"))

s = h.read_text()
if "HasMessage" not in s:
    anchor = "    ~CustomLcdDisplay();\n"
    h.write_text(s.replace(anchor, anchor + "    bool HasMessage();  // a message other than the wake hint is showing\n"))

s = h.read_text()
if "SetChatMessage" not in s:
    anchor = "    ~CustomLcdDisplay();\n"
    h.write_text(s.replace(anchor, anchor + "    void SetChatMessage(const char* role, const char* content) override;\n"))

cc = d / "custom_lcd_display.cc"
s = cc.read_text().split("\n// --- cat mascot ---")[0].split("\nvoid CustomLcdDisplay::SetupUI() {")[0]
s = s.replace('#include "cat_images.h"\n#include <cstring>\n', '#include "cat_images.h"\n#include <cstring>\n'
              if '#include "application.h"' in s else
              '#include "cat_images.h"\n#include "application.h"\n#include <cstring>\n')
if "cat_images.h" not in s:
    s = s.replace('#include "custom_lcd_display.h"\n', '#include "custom_lcd_display.h"\n'
                  '#include "cat_images.h"\n#include "application.h"\n#include <cstring>\n', 1)
s += '''
// --- cat mascot ---
namespace {
// Expands a 1-bit picture into an RGB565 image, once, in PSRAM.
const lv_image_dsc_t* CatImage(const uint8_t* bits) {
    static struct { const uint8_t* bits; lv_image_dsc_t image; } cache[8] = {};
    for (auto& entry : cache) {
        if (entry.bits == bits) return &entry.image;
        if (entry.bits != nullptr) continue;
        const size_t size = CAT_SIZE * CAT_SIZE * sizeof(uint16_t);
        auto pixels = static_cast<uint16_t*>(heap_caps_malloc(size, MALLOC_CAP_SPIRAM));
        if (pixels == nullptr) return nullptr;
        const int row = (CAT_SIZE + 7) / 8;
        for (int y = 0; y < CAT_SIZE; y++) {
            for (int x = 0; x < CAT_SIZE; x++) {
                bool white = bits[y * row + x / 8] & (0x80 >> (x % 8));
                pixels[y * CAT_SIZE + x] = white ? 0xFFFF : 0x0000;
            }
        }
        entry.image.header.magic = LV_IMAGE_HEADER_MAGIC;
        entry.image.header.cf = LV_COLOR_FORMAT_RGB565;
        entry.image.header.w = CAT_SIZE;
        entry.image.header.h = CAT_SIZE;
        entry.image.header.stride = CAT_SIZE * sizeof(uint16_t);
        entry.image.data_size = size;
        entry.image.data = reinterpret_cast<const uint8_t*>(pixels);
        entry.bits = bits;
        return &entry.image;
    }
    return nullptr;
}
}  // namespace

void CustomLcdDisplay::SetupUI() {
    LcdDisplay::SetupUI();
    {
        // Landscape, 400x300: the cat has the left 224 px, the chat box the right 168.
        DisplayLockGuard lock(this);
        if (bottom_bar_ != nullptr && chat_message_label_ != nullptr) {
            lv_obj_set_width(bottom_bar_, 168);
            lv_obj_set_width(chat_message_label_, 152);
            lv_obj_set_style_pad_all(bottom_bar_, 8, 0);
            lv_obj_set_style_max_height(bottom_bar_, 240, 0);
            lv_obj_align(bottom_bar_, LV_ALIGN_BOTTOM_RIGHT, 0, -8);
            lv_obj_align(chat_message_label_, LV_ALIGN_TOP_MID, 0, 0);
        }
    }
    SetEmotion("neutral");
}

bool CustomLcdDisplay::SetEmotion(const char* emotion) {
    static const struct { const char* name; const uint8_t* bits; } kCats[] = {
        {"neutral", cat_neutral}, {"robot_2", cat_neutral}, {"happy", cat_happy},
        {"laughing", cat_happy}, {"funny", cat_happy}, {"loving", cat_happy},
        {"delicious", cat_happy}, {"kissy", cat_happy}, {"winking", cat_happy},
        {"confident", cat_happy}, {"cool", cat_happy}, {"silly", cat_happy},
        {"relaxed", cat_happy}, {"sad", cat_sad}, {"crying", cat_sad},
        {"angry", cat_sad}, {"embarrassed", cat_sad}, {"surprised", cat_surprised},
        {"shocked", cat_surprised}, {"thinking", cat_thinking},
        {"confused", cat_thinking}, {"sleepy", cat_sleepy},
    };
    if (emoji_image_ == nullptr) return LcdDisplay::SetEmotion(emotion);
    for (const auto& cat : kCats) {
        if (strcmp(emotion, cat.name) != 0) continue;
        const uint8_t* bits = cat.bits;
        // "neutral" is also what the firmware asks for when nothing is going on.
        auto state = Application::GetInstance().GetDeviceState();
        if (bits == cat_neutral && (state == kDeviceStateIdle || state == kDeviceStateStarting ||
                                    state == kDeviceStateActivating)) {
            bits = cat_sleepy;
        }
        const lv_image_dsc_t* image = CatImage(bits);
        if (image == nullptr) break;
        DisplayLockGuard lock(this);
        if (gif_controller_) {
            gif_controller_->Stop();
            gif_controller_.reset();
        }
        lv_image_set_src(emoji_image_, image);
        lv_obj_align(emoji_box_, LV_ALIGN_BOTTOM_LEFT, 4, -8);  // cat on the left, chat text on the right
        emotion_uses_image_ = true;
        ShowEmotion();
        return true;
    }
    DisplayLockGuard lock(this);
    lv_obj_align(emoji_box_, LV_ALIGN_CENTER, 0, 0);  // connection and error icons
    return LcdDisplay::SetEmotion(emotion);
}

bool CustomLcdDisplay::HasMessage() {
    DisplayLockGuard lock(this);
    if (bottom_bar_ == nullptr || chat_message_label_ == nullptr) return true;
    if (lv_obj_has_flag(bottom_bar_, LV_OBJ_FLAG_HIDDEN)) return false;
    const char* text = lv_label_get_text(chat_message_label_);
    return text[0] != '\\0' && strstr(text, "Hey Mochi") == nullptr;
}

// With echo cancellation the device goes straight back to listening, not idle, so the last
// reply would stay up. Clear it 6 s later, waiting as long as Mochi is still speaking.
// "system" messages (alarms, errors) are left to the firmware.
void CustomLcdDisplay::SetChatMessage(const char* role, const char* content) {
    LcdDisplay::SetChatMessage(role, content);
    static lv_timer_t* timer = nullptr;
    DisplayLockGuard lock(this);
    // The stock code re-centres the box after every message.
    if (bottom_bar_ != nullptr) lv_obj_align(bottom_bar_, LV_ALIGN_BOTTOM_RIGHT, 0, -8);
    if (timer == nullptr) {
        timer = lv_timer_create([](lv_timer_t* t) {
            if (Application::GetInstance().GetDeviceState() == kDeviceStateSpeaking) return;
            static_cast<CustomLcdDisplay*>(lv_timer_get_user_data(t))->ClearChatMessages();
            lv_timer_pause(t);
        }, 6000, this);
    }
    if (content != nullptr && content[0] != '\\0' && strcmp(role, "system") != 0) {
        lv_timer_reset(timer);
        lv_timer_resume(timer);
    } else {
        lv_timer_pause(timer);
    }
}
'''
cc.write_text(s)

# --- timers and idle screen ---
p = d / "waveshare-s3-rlcd-4.2.cc"
s = p.read_text()


def sub(old, new):
    global s
    assert s.count(old) == 1, old
    s = s.replace(old, new)


if "bulletin.h" not in s:
    sub("class CustomBoard", '#include "device_timers.h"\n#include "bulletin.h"\n\nclass CustomBoard')
    sub("            app.ToggleChatState();\n",
        "            if (DeviceTimers::Get().StopRinging()) {\n                return;\n            }\n"
        "            app.ToggleChatState();\n")
    sub("        auto& mcp_server = McpServer::GetInstance();\n",
        "        auto& mcp_server = McpServer::GetInstance();\n        DeviceTimers::Get().RegisterTools();\n")
    sub("        InitializeLcdDisplay();\n", "        InitializeLcdDisplay();\n        Bulletin::Start(display_);\n")
    p.write_text(s)

# --- smaller text on this board only ---
p = root / "main/CMakeLists.txt"
before, sep, after = p.read_text().partition("BOARD_TYPE_WAVESHARE_ESP32_S3_RLCD_4_2)")
assert sep
block, sep2, rest = after.partition("elseif(")
block = block.replace("font_noto_sans_basic_30_4", "font_noto_sans_basic_20_4")
p.write_text(before + sep + block + sep2 + rest)
print("patched")
