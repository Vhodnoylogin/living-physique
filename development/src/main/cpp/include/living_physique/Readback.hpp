#pragma once

#include <cstdint>
#include <type_traits>

namespace lp {
// Versioned diagnostic copy for native test tools. No game pointers, handles,
// STL containers, strings or allocation ownership cross the DLL boundary.
struct ReadbackV1 {
    enum Flags : std::uint32_t { ready = 1, hasState = 2, admissionActive = 4 };
    enum FoodFlags : std::uint32_t { foodAvailable = 1, foodEnabled = 2, foodModeKnown = 4 };

    std::uint64_t session{}, incarnation{}, revision{}, admittedPlayerMeals{};
    double conditions[6]{}; // arms, shoulders, chest, core, back, legs
    double day{}, reserve{}, nutritionDay{}, foodDay{}, foodHunger{}, foodThreshold{};
    std::uint32_t actor{}, base{}, flags{}, pendingReceipts{}, pendingCommands{};
    // mode: off=0, standalone=1, survival=2, auto=3.
    // source: off=0, standalone=1, survival=2, unavailable=3.
    std::uint32_t nutritionMode{}, nutritionSource{}, foodForm{}, foodFlags{};
};
static_assert(std::is_standard_layout_v<ReadbackV1> && std::is_trivially_copyable_v<ReadbackV1>);
static_assert(sizeof(ReadbackV1) == 168);

// Resolve the LP_CopyActorReadbackV1 export. Zero leaves the caller's output
// untouched. A successful copy may report an actor with no tracked state.
using CopyActorReadbackV1 = std::uint32_t (*)(std::uint32_t actor, ReadbackV1* output,
                                              std::uint32_t outputBytes) noexcept;
} // namespace lp
