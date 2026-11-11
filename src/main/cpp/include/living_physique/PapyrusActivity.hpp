#pragma once

#include "Config.hpp"
#include <algorithm>
#include <string_view>

namespace lp {
// Papyrus interns strings and can return the spelling of an earlier caller.
// Receipts keep the configured key for the numerical worker and co-save.
inline std::string_view papyrusActivityName(const Settings& settings, std::string_view incoming)
{
    if (incoming.empty() || incoming.size() > 128) return {};
    constexpr auto foldAscii = [](char c) {
        return c >= 'A' && c <= 'Z' ? static_cast<char>(c + ('a' - 'A')) : c;
    };
    std::string_view match;
    for (const auto& entry : settings.activities) {
        if (!std::ranges::equal(incoming, entry.first, {}, foldAscii, foldAscii)) continue;
        if (!match.empty()) return {}; // Papyrus cannot distinguish these configured keys.
        match = entry.first;
    }
    return match;
}
} // namespace lp
