#pragma once
#include "Core.hpp"
#include <filesystem>

namespace lp {
struct Activity {
    Regions weights{};
    double scale{1.0};
    double energyPerUnit{}; // abstract food portions per admitted activity unit
};
// Pure activity-matrix adapter shared by the engine and workbench. Keep the
// multiplication order identical to the original native training contract.
State trainActivity(const State& state, double day, double units,
                    const Activity& activity, const Rules& rules);
Regions activityCoefficients(const Activity& activity) noexcept;
struct ActorSelection {
    bool player{true};
    bool companions{};
    bool otherNPCs{};
};
constexpr bool selected(const ActorSelection& scope, bool player, bool companion) noexcept {
    return player ? scope.player : companion ? scope.companions : scope.otherNPCs;
}
struct Scheduling {
    double computeDelaySeconds{2.0};
    double npcIntervalSeconds{15.0};
    double applyBudgetMilliseconds{1.0};
    double captureBudgetMilliseconds{1.0};
    std::size_t maxApplyPerTick{2};
    std::size_t captureActorsPerTick{32};
};
struct Settings {
    bool enabled{true};
    ActorSelection actors;
    Scheduling scheduling;
    Rules rules;
    NutritionRules nutrition;
    std::string maleProfile{"himbo"};
    std::string femaleProfile{"3ba"};
    double tickSeconds{1.0};
    double morphIntervalSeconds{5.0};
    double morphEpsilon{0.002};
    std::map<std::string, Activity, std::less<>> activities;
};
struct Configuration {
    Settings settings;
    std::map<std::string, Profile, std::less<>> profiles;
};
// Complete candidate is validated before its caller replaces the active config.
Configuration loadConfiguration(const std::filesystem::path& directory);
// Pure browser/CLI boundary. Envelope: {settings:<settings.json>,profiles:[...]}.
// Uses exactly the same validators as the filesystem adapter; at most 1 MiB.
Configuration parseConfiguration(std::string_view json);
} // namespace lp
