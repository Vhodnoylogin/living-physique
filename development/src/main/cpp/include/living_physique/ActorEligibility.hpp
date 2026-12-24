#pragma once

#include <optional>

namespace lp {
enum class ActorEligibility { active, suspended, excluded };
struct ActorEligibilityInputs {
    bool selected{}, alive{}, humanoid{}, supportedProfile{}, trackedHuman{};
};

constexpr ActorEligibility actorEligibility(ActorEligibilityInputs input) noexcept
{
    if (!input.selected || !input.alive || !input.supportedProfile)
        return ActorEligibility::excluded;
    if (input.humanoid) return ActorEligibility::active;
    return input.trackedHuman ? ActorEligibility::suspended : ActorEligibility::excluded;
}

constexpr ActorEligibility unresolvedActorEligibility(bool selected, bool admissionActive) noexcept
{
    if (!selected) return ActorEligibility::excluded;
    // A missing actor can keep an active clock, but cannot prove a return
    // to a supported form or otherwise reopen a paused admission boundary.
    return admissionActive ? ActorEligibility::active : ActorEligibility::suspended;
}

constexpr ActorEligibility unresolvedNPCEligibility(bool companionSelected, bool otherSelected,
    std::optional<bool> lastObservedCompanion, bool admissionActive) noexcept
{
    if (lastObservedCompanion)
        return unresolvedActorEligibility(*lastObservedCompanion ? companionSelected : otherSelected, admissionActive);
    if (companionSelected != otherSelected)
        return ActorEligibility::suspended;
    return unresolvedActorEligibility(otherSelected, admissionActive);
}
} // namespace lp
