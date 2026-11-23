#pragma once
#include "Core.hpp"

namespace lp {
inline constexpr std::uint32_t nutritionModeRecordId = 0x4D4E504C; // LPNM
inline constexpr std::uint32_t nutritionModeRecordVersion = 1;

// Menu choices are deliberately narrower than the legacy JSON mode vocabulary.
constexpr std::optional<NutritionMode> selectedNutritionMode(std::int32_t choice) noexcept
{
    switch (choice) {
    case 0: return NutritionMode::off;
    case 1: return NutritionMode::standalone;
    case 2: return NutritionMode::survival;
    default: return {};
    }
}

// An absent record leaves older save-specific MCM state eligible for migration.
// A current save can deliberately use the file or one explicit menu mode.
class NutritionSelection final {
public:
    bool needsLegacyRestore() const noexcept { return !value_; }
    void useFile() noexcept { value_ = fileCode; }
    bool choose(NutritionMode mode) noexcept {
        const auto value = static_cast<std::uint8_t>(mode);
        if (!selectedNutritionMode(value)) return false;
        value_ = value;
        return true;
    }
    std::optional<NutritionMode> overrideMode() const noexcept {
        return selectedNutritionMode(value_.value_or(fileCode));
    }
    std::optional<std::uint8_t> recordValue() const noexcept { return value_; }
    bool restore(std::uint32_t version, std::span<const std::uint8_t> bytes) noexcept {
        if (version != nutritionModeRecordVersion || bytes.size() != 1) return false;
        const auto value = bytes.front();
        if (value != fileCode && !selectedNutritionMode(value)) return false;
        value_ = value;
        return true;
    }
private:
    static constexpr std::uint8_t fileCode = 0xFF;
    std::optional<std::uint8_t> value_;
};
} // namespace lp
