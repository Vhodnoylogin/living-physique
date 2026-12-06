#pragma once

#include "Activity.hpp"
#include "Deferred.hpp"

namespace lp {
enum class MovementAdmission { retained, advanceRefused, movementRefused };

inline MovementAdmission captureMovement(Deferred& calculation, MovementCapture& movement,
    ActorId id, const MovementFrame& frame, double seconds, double interval, const Settings& settings,
    DeferredCommand& command, std::chrono::milliseconds delay) {
    // Physical samples follow observed endpoints even when numerical storage
    // refuses a command. A later frame must not bridge a known excluded frame.
    const auto name = movementActivity(movement.observe(frame, seconds), interval);
    if (const auto activity = settings.activities.find(name); !name.empty() && activity != settings.activities.end()) {
        command.kind = CommandKind::activity;
        command.units = seconds;
        command.activity = activity->second;
        return calculation.enqueueMovement(id, command, delay) ? MovementAdmission::retained : MovementAdmission::movementRefused;
    }
    return calculation.enqueue(id, command, delay) ? MovementAdmission::retained : MovementAdmission::advanceRefused;
}
} // namespace lp
