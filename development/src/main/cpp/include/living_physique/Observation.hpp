#pragma once

#include "living_physique/Core.hpp"

#include <cstddef>
#include <cstdint>
#include <deque>
#include <optional>
#include <span>
#include <string>
#include <unordered_map>
#include <vector>

namespace lp {
struct DeferredCommand;

enum class ObservationKind : std::uint8_t { hit, food, activity };

// Stable observed/notified-form provenance, never an engine pointer or OS/session
// identity. Unknown includes legacy LPIN v1 and actors not safely observed yet.
enum class OriginState : std::uint8_t { unknown, eligible, ineligible, invalidated };
struct ObservationOrigin {
    OriginState state{OriginState::unknown};
    std::uint32_t base{}, race{};
    bool operator==(const ObservationOrigin&) const = default;
};
bool valid(const ObservationOrigin& origin) noexcept;
bool eligible(const ObservationOrigin& origin) noexcept;
bool sameEligibleOrigin(const ObservationOrigin& captured, const ObservationOrigin& current) noexcept;
void invalidate(ObservationOrigin& origin) noexcept;
// Starting sessions already retain an inbox even before Views are rebound.
// Suspended/staging sessions and callbacks from an older world stay excluded.
constexpr bool mayInvalidateNotifiedOrigins(bool ready, bool starting,
    std::uint64_t callbackEpoch, std::uint64_t currentEpoch) noexcept {
    return (ready || starting) && callbackEpoch == currentEpoch;
}
template<class Remap> void remapOrigin(ObservationOrigin& origin, Remap&& remap) {
    if (!origin.base && !origin.race) return;
    auto base = origin.base, race = origin.race;
    if (!remap(base) || !remap(race) || !base || !race) {
        origin = {OriginState::invalidated};
        return;
    }
    origin.base = base; origin.race = race;
}

// An engine-free receipt, not an accepted physiological action. The adapter
// resolves IDs, eligibility and source, then stamps the game day before enqueue.
// Neither an engine pointer nor wall-clock time is persisted. An unstamped
// receipt has day == -1; save may assign the last safely observed game day.
struct Observation {
    ObservationKind kind{ObservationKind::hit};
    std::uint32_t actor{}, target{}, source{};
    bool blocked{}, power{}, bash{};
    std::string activity;
    double units{1.0};
    double day{-1.0};
    ObservationOrigin actorOrigin{}, targetOrigin{};
    // First eligible game-task food preparation, retained over admission retries.
    std::optional<SurvivalSample> foodSample;
    // Rules of the food event's original session, including before preparation.
    std::optional<NutritionRules> foodRules;
    bool operator==(const Observation&) const = default;
};
bool valid(const Observation& observation) noexcept;

// External synchronization is required. One runtime mutex owns both this inbox
// and the matching domain checkpoint capture. Failure never evicts a receipt.
class ObservationInbox final {
public:
    static constexpr std::size_t capacity = 1024;
    bool push(Observation observation);
    // A deferred producer acknowledges the FIFO head only after all of its
    // numerical commands were accepted (or it deliberately rejects the source).
    // False or an exception retains the FIFO head and participant counts,
    // including any deliberate first food-sample freeze during preparation.
    template<class Accept> bool consumeFront(Accept&& accept) {
        if (pending_.empty() || !accept(static_cast<const Observation&>(pending_.front()))) return false;
        acknowledgeFront();
        return true;
    }
    std::vector<Observation> pop(std::size_t maximum);
    std::vector<Observation> snapshot() const;
    bool restore(std::span<const Observation> observations);
    // Assign originals before checkpoint capture so continuing and reloading the
    // same save use identical receipt times. Assigned timestamps never change.
    bool stampUnassigned(double day) noexcept;
    // Freeze only the food FIFO head's first valid game-task sample. Repeated
    // preparation preserves it, including unavailable/disabled provider states.
    bool freezeFoodSample(const SurvivalSample& sample) noexcept;
    // Turn the caller's boundary into a food command from the first sample and
    // captured rules. Legacy receipts use the rules of their first preparation.
    bool prepareFood(DeferredCommand& boundary) noexcept;
    // The current game-task read may follow the meal in the numerical batch
    // when it cannot move the actor's clock past a later raw receipt.
    bool canRefreshFoodSurvival(const DeferredCommand& meal, const DeferredCommand& current) const noexcept;
    // A notification or a safely observed form/identity change permanently
    // fences that participant's pending receipts, without deleting its partner.
    std::size_t invalidateOrigins(std::uint32_t actor) noexcept;
    // Expected O(1): prevent a later idle/movement observation from overtaking
    // older receipts for either participant of an undrained hit.
    std::size_t pendingFor(std::uint32_t actor) const noexcept;
    void clear() noexcept { pending_.clear(); counts_.clear(); }
    std::size_t size() const noexcept { return pending_.size(); }
    bool empty() const noexcept { return pending_.empty(); }
private:
    void acknowledgeFront() noexcept;
    std::deque<Observation> pending_;
    std::unordered_map<std::uint32_t, std::size_t> counts_;
};

// LPIN schema 4: schema1's ten fields, two [state,base,race] origin arrays,
// a nullable [available,enabled,hunger,threshold,modeKnown] food sample, and
// nullable [mode,basalPerDay,reserveDays,foodPortion,maxMeal] food rules.
// Older schemas omit rules. Schema 1 also omits origins and schema 1/2 omit samples.
// Independent LPST/LPDF physiology codecs are unchanged. Stable origin FormIDs
// need remapping; food samples contain only portable values.
// Magic, u32 schema, u32 JSON byte length (little endian),
// UTF-8 array payload, u32 FNV-1a checksum over all preceding bytes. <= 1 MiB.
// Corruption detection is not authentication. Decode commits only on success.
inline constexpr std::uint32_t observationSchemaVersion = 4;
std::vector<std::uint8_t> encodeObservations(std::span<const Observation> observations);
bool decodeObservations(std::span<const std::uint8_t> bytes,
    std::vector<Observation>& observations, std::uint32_t expectedVersion = 0) noexcept;
} // namespace lp
