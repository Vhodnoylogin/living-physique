#include "living_physique/ModeSelection.hpp"
#include <iostream>
#include <limits>
#include <stdexcept>

int main() {
    unsigned checks = 0;
    const auto check = [&](bool ok, const char* message) {
        ++checks; if (!ok) throw std::runtime_error(message);
    };
    try {
        for (const auto choice : {0, 1, 2})
            check(lp::selectedNutritionMode(choice) == static_cast<lp::NutritionMode>(choice), "Exact three-choice mapping");
        for (const auto invalid : {-1, 3, 4, std::numeric_limits<int>::min(), std::numeric_limits<int>::max()})
            check(!lp::selectedNutritionMode(invalid), "Menu must not select legacy auto or invalid values");
        lp::NutritionRules rules;
        rules.mode = lp::NutritionMode::automatic;
        check(lp::valid(rules), "Legacy auto remains a valid configuration value");
        rules.mode = *lp::selectedNutritionMode(2);
        check(lp::nutritionSource(rules) == lp::NutritionSource::unavailable, "Missing Survival never falls back");
        check(lp::nutritionSource(rules, {true, false, .5, .08}) == lp::NutritionSource::unavailable, "Inactive Survival never falls back");
        check(lp::nutritionSource(rules, {true, true, .5, .08}) == lp::NutritionSource::survival, "Verified active Survival is sole selected source");
        rules.mode = *lp::selectedNutritionMode(1);
        check(lp::nutritionSource(rules, {true, true, .5, .08}) == lp::NutritionSource::standalone, "Explicit own nutrition does not auto-switch");
        rules.mode = *lp::selectedNutritionMode(0);
        check(lp::nutritionSource(rules, {true, true, .5, .08}) == lp::NutritionSource::off, "Fitness-only disables nutrition independently of provider");
    } catch (const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
    std::cout << checks << " three-mode selection checks passed\n";
}
