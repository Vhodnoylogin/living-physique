#pragma once
#include <cmath>
#include <string_view>

namespace lp {
struct MovementSample {
    double seconds{}, distance{};
    bool sameSpace{}, paused{}, mounted{}, swimming{}, sprinting{}, sneaking{}, running{}, locomoting{};
};
// Locomotion is timed in real seconds, never game-time jumps. Rejects large
// displacement, stalls and cell/mount changes. Small same-cell scripted moves
// during genuine locomotion cannot be distinguished from travel by sampling.
inline std::string_view movementActivity(const MovementSample& s, double tickSeconds) noexcept {
    if (!std::isfinite(s.seconds) || !std::isfinite(s.distance) || !std::isfinite(tickSeconds) ||
        tickSeconds <= 0 || s.seconds <= 0 || s.seconds > tickSeconds * 3 ||
        s.distance < 5 || s.distance > 1200 * s.seconds || !s.sameSpace || s.paused || s.mounted || !s.locomoting) return {};
    if (s.swimming) return "swim";
    if (s.sprinting) return "sprint";
    if (s.sneaking) return "sneak";
    if (s.running) return "run";
    return "walk";
}
inline std::string_view combatActivity(bool ranged, bool melee, bool unarmed,
                                     bool power, bool bash) noexcept {
    if (bash) return "melee";
    if (ranged) return "archery";
    if (melee || unarmed) return power ? "powerAttack" : "melee";
    return {}; // spells, enchantment ticks and unrelated hit sources
}
} // namespace lp
