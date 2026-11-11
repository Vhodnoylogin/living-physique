#pragma once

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
} // namespace lp
