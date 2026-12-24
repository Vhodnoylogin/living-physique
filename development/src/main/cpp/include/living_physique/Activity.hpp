#pragma once
#include <cmath>
#include <cstdint>
#include <optional>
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
// Game-thread capture history, separate from the stateless activity classifier.
// Position uses the engine's float precision; no engine pointer is retained.
struct MovementFrame {
    struct Position { float x{}, y{}, z{}; } position;
    std::uint32_t cell{};
    std::uint64_t epoch{};
    bool mounted{}, swimming{}, sprinting{}, sneaking{}, running{}, locomoting{};
    bool excludedMotion{}; // Airborne or kill-move frame; distinct from standing still.
};
class MovementCapture final {
public:
    MovementSample observe(const MovementFrame& frame, double seconds) noexcept {
        MovementSample sample{seconds, 0, false, false, frame.mounted, frame.swimming,
            frame.sprinting, frame.sneaking, frame.running, frame.locomoting && !frame.excludedMotion};
        if (previous_) {
            const auto dx = frame.position.x - previous_->position.x;
            const auto dy = frame.position.y - previous_->position.y;
            const auto dz = frame.position.z - previous_->position.z;
            sample.distance = std::sqrt(dx*dx + dy*dy + dz*dz);
            sample.sameSpace = frame.cell && frame.cell == previous_->cell && frame.epoch == previous_->epoch;
            // A dismount does not turn the preceding mounted interval into
            // exercise. The first on-foot frame establishes the new baseline.
            sample.mounted = frame.mounted || previous_->mounted;
            // Neither endpoint may attribute airborne/kill-move displacement
            // to exercise. A stationary safe frame can still start walking.
            sample.locomoting = sample.locomoting && !previous_->excludedMotion;
        }
        previous_ = frame;
        return sample;
    }
    void reset() noexcept { previous_.reset(); }
private:
    std::optional<MovementFrame> previous_;
};
inline std::string_view combatActivity(bool ranged, bool melee, bool unarmed,
                                     bool power, bool bash) noexcept {
    if (bash) return "melee";
    if (ranged) return "archery";
    if (melee || unarmed) return power ? "powerAttack" : "melee";
    return {}; // spells, enchantment ticks and unrelated hit sources
}
} // namespace lp
