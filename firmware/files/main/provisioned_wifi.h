#pragma once
#include <functional>
#include <string>
#include <utility>
#include <vector>
#include <esp_partition.h>
#include <ssid_manager.h>
#include "settings.h"

// Wi-Fi networks written at flash time to the "devkey" partition, after the key
// line, as "ssid<TAB>password" lines. They are merged into the saved list once
// per flashed set, so later changes made on the device are not undone at boot.
inline void ApplyProvisionedWifi() {
    const esp_partition_t* partition = esp_partition_find_first(
        ESP_PARTITION_TYPE_DATA, static_cast<esp_partition_subtype_t>(0x40), "devkey");
    if (partition == nullptr) return;
    std::string block(partition->size, '\0');
    if (esp_partition_read(partition, 0, block.data(), block.size()) != ESP_OK) return;
    auto end = block.find('\0');
    if (end == std::string::npos) return;  // blank flash (0xFF) or garbage
    block.resize(end);

    std::vector<std::pair<std::string, std::string>> networks;
    for (auto start = block.find('\n'); start != std::string::npos;) {
        auto next = block.find('\n', ++start);
        std::string line = block.substr(start, next == std::string::npos ? next : next - start);
        auto tab = line.find('\t');
        if (tab != std::string::npos && tab > 0 && tab <= 32) {
            networks.emplace_back(line.substr(0, tab), line.substr(tab + 1));
        }
        start = next;
    }
    if (networks.empty()) return;

    Settings settings("provision", true);
    std::string hash = std::to_string(std::hash<std::string>{}(block));
    if (settings.GetString("wifi_hash") == hash) return;
    // Newest entry goes to the front of the list, so add the first one last.
    for (auto it = networks.rbegin(); it != networks.rend(); ++it) {
        SsidManager::GetInstance().AddSsid(it->first, it->second);
    }
    settings.SetString("wifi_hash", hash);
}
