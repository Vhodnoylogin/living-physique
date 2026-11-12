#pragma once
#include "Core.hpp"

namespace lp {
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
} // namespace lp
