#pragma once

#include <array>
#include <cstddef>
#include <cstdint>
#include <map>
#include <span>
#include <string>
#include <string_view>
#include <vector>

namespace lp {
enum class Region : std::size_t { arms, shoulders, chest, core, back, legs, count };
constexpr std::size_t regionCount = static_cast<std::size_t>(Region::count);
using Regions = std::array<double, regionCount>;
inline constexpr std::array<std::string_view, regionCount> regionNames{
    "arms", "shoulders", "chest", "core", "back", "legs"};

struct Rules {
    Regions gain{0.12, 0.12, 0.12, 0.12, 0.12, 0.12};
    Regions decay{0.035, 0.035, 0.035, 0.035, 0.035, 0.035};
    double graceDays{1.0};
    double dailyLimit{1.0};
};
struct RegionState {
    double condition{}; // [-1, 1], zero is the user's initial appearance
    double lastActiveDay{};
    double dailyLoad{};
};
struct State {
    double day{};
    std::int64_t quotaDay{};
    std::array<RegionState, regionCount> regions{};
};

// Pure functions: reject invalid inputs without partially mutating state.
bool valid(const Rules& rules) noexcept;
bool valid(const State& state) noexcept;
State initialState(double day);
State advance(const State& state, double day, const Rules& rules);
State train(const State& state, double day, double units,
            const Regions& weights, const Rules& rules);

struct MorphRule {
    std::string name;
    Regions below{}; // morph contribution at condition -1, scaled by abs(condition)
    Regions above{}; // morph contribution at condition +1
    double minimum{-1.0};
    double maximum{1.0};
};
struct Profile {
    std::string id;
    std::string description;
    bool supported{true};
    std::vector<MorphRule> morphs;
};
using MorphValues = std::map<std::string, float, std::less<>>;
bool valid(const Profile& profile) noexcept;
MorphValues evaluate(const State& state, const Profile& profile);

// Stable little-endian format; bounded, finite, atomic decode. No game pointers.
std::vector<std::uint8_t> encode(const State& state);
bool decode(std::span<const std::uint8_t> bytes, State& result) noexcept;
} // namespace lp
