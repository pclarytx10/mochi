#pragma once
#include <string>
#include <cctype>
#include <esp_partition.h>

// Per-device access key, written at flash time to its own "devkey" partition so
// that provisioning never touches Wi-Fi settings. Empty if none was written.
inline const std::string& DeviceKey() {
    static const std::string key = [] {
        std::string value;
        const esp_partition_t* partition = esp_partition_find_first(
            ESP_PARTITION_TYPE_DATA, static_cast<esp_partition_subtype_t>(0x40), "devkey");
        char raw[128] = {};
        if (partition != nullptr && esp_partition_read(partition, 0, raw, sizeof(raw)) == ESP_OK) {
            for (char c : raw) {
                if (!(isalnum(static_cast<unsigned char>(c)) || c == '-' || c == '_')) break;
                value += c;
            }
        }
        return value;
    }();
    return key;
}
