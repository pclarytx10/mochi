#!/usr/bin/env python3
"""Run in the firmware build container: adds the cat to the board's display code.
Usage: patch_cat.py <firmware source folder>. Copy cat_images.h into the board folder first."""
import pathlib, sys
d = pathlib.Path(sys.argv[1]) / "main/boards/waveshare/esp32-s3-epaper-1.54"

h = d / "custom_lcd_display.h"
s = h.read_text()
if "SetEmotion" not in s:
    anchor = "    ~CustomLcdDisplay();\n"
    assert s.count(anchor) == 1
    h.write_text(s.replace(anchor, anchor + "\n"
        "    // The cat mascot replaces the stock face.\n"
        "    void SetupUI() override;\n"
        "    bool SetEmotion(const char* emotion) override;\n"))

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
        lv_obj_align(emoji_box_, LV_ALIGN_BOTTOM_MID, 0, -1);  // clear of the status text
        emotion_uses_image_ = true;
        ShowEmotion();
        return true;
    }
    DisplayLockGuard lock(this);
    lv_obj_align(emoji_box_, LV_ALIGN_CENTER, 0, 0);  // connection and error icons
    return LcdDisplay::SetEmotion(emotion);
}
'''
cc.write_text(s)
print("patched")
