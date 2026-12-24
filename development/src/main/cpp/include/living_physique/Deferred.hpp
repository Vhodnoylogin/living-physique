#pragma once
#include "Config.hpp"
#include "ServiceOrder.hpp"
#include <chrono>
#include <cstdint>
#include <memory>
#include <optional>

namespace lp {
using ActorId = std::uint32_t;
inline constexpr ActorId playerActorId = 0x14;
inline constexpr std::size_t maxOrdinaryActors = 4096;
enum class CommandKind : std::uint8_t { advance, activity, food, pause, resume };
// Resolved immutable rules belong to the admitted event, including across reload/save.
struct DeferredCommand {
    CommandKind kind{CommandKind::advance};
    double day{};
    double units{};
    Rules rules;
    NutritionRules nutrition;
    Activity activity;
    SurvivalSample sample;
};
struct ActorCheckpoint {
    ActorId id{};
    std::uint32_t baseId{}; // save-remappable identity metadata, never dereferenced here
    State state;
    std::optional<SurvivalSample> observation;
    bool active{true}; // committed selection state
    bool admissionActive{true}; // includes pending pause/resume commands
    double pauseDay{};
    std::uint64_t committedSequence{};
    std::vector<DeferredCommand> pending;
    std::optional<DeferredCommand> pendingPause; // durable emergency cutoff, after pending prefix
};
struct DeferredCheckpoint { std::vector<ActorCheckpoint> actors; };
struct DeferredResult {
    ActorId id{};
    std::uint64_t incarnation{}, revision{}, token{};
    std::shared_ptr<const Profile> profile;
    MorphValues morphs;
};
struct DeferredState {
    State state;
    std::uint32_t baseId{};
    bool active{};
    std::uint64_t incarnation{}, revision{};
    std::size_t pending{};
    double tailDay{}; // original timestamp of last admitted event/cutoff
};
struct DeferredStats {
    std::size_t actors{}, pending{}, scheduled{}, results{}, inFlight{};
    std::uint64_t commands{}, jobs{}, rejected{}, stale{};
    bool lowPriority{};
    double computeMilliseconds{};
    std::uint64_t workerFailures{};
};
struct DeferredOptions {
    std::size_t maxActors{maxOrdinaryActors}, maxEvents{16384}, maxEventsPerActor{1024}, batchEvents{64};
    bool calculationPaused{}; // clock/event capture may continue while calculation is gated
    bool reservePlayer{}; // one extra player record; action queues remain shared and bounded
    bool reserveMovement{}; // leave room for classified capture within the existing co-save limits
};
struct SelectionChange { ActorId id{}; bool active{}; DeferredCommand boundary; };
struct ActorCommand { ActorId id{}; DeferredCommand command; };
class Deferred final {
public:
    explicit Deferred(DeferredOptions options = {});
    ~Deferred();
    Deferred(const Deferred&) = delete;
    Deferred& operator=(const Deferred&) = delete;
    // False is explicit bounded backpressure. No command/state is partially admitted.
    bool addActor(ActorId id, const State& state, bool active = true, std::uint32_t baseId = 0);
    bool enqueue(ActorId id, const DeferredCommand& command,
        std::chrono::milliseconds delay = std::chrono::milliseconds{2000});
    // Classified movement can use the capture reserve. The original command
    // immediately joins the actor's durable, ordered numerical history.
    bool enqueueMovement(ActorId id, const DeferredCommand& command,
        std::chrono::milliseconds delay = std::chrono::milliseconds{2000});
    // Atomic ordinary-action admission, including multiple commands for one
    // actor. False retains every actor's original queue and scheduling. Selection
    // controls use setActive/Batch; a multi-part receipt can safely retry this.
    bool enqueueBatch(std::span<const ActorCommand> commands,
        std::chrono::milliseconds delay = std::chrono::milliseconds{2000});
    bool setActive(ActorId id, bool active, DeferredCommand boundary,
        std::chrono::milliseconds delay = std::chrono::milliseconds{2000});
    // Atomic configuration selection barrier: false leaves every actor unchanged.
    bool setActiveBatch(std::span<const SelectionChange> changes,
        std::chrono::milliseconds delay = std::chrono::milliseconds{2000});
    // One extra per-actor durable OFF cutoff, never a mutable caller-side retry.
    // Opposite transitions wait until it folds; no activity is admitted beyond it.
    bool deferPause(ActorId id, DeferredCommand boundary,
        std::chrono::milliseconds delay = std::chrono::milliseconds{2000});
    bool requestProjection(ActorId id, std::shared_ptr<const Profile> profile,
        bool includeNutrition, std::uint64_t token,
        std::chrono::milliseconds delay = std::chrono::milliseconds{2000});
    // Transient engine-role witness, affecting ready publication only. Durable
    // numerical scheduling/history and old callers' ordinary FIFO are unchanged.
    bool setServiceClass(ActorId id, ServiceClass service);
    std::optional<DeferredState> state(ActorId id) const;
    // A publication pass examines at most this many ready entries.
    std::vector<DeferredResult> takeResults(std::size_t maximumChecks);
    // Renew a transient engine/3D incarnation without discarding physiology or
    // admitted history. The caller must request the current profile again.
    bool renewActor(ActorId id);
    bool removeActor(ActorId id);
    // Atomically copies committed state and ALL unapplied commands, including in-flight prefix.
    DeferredCheckpoint snapshot() const;
    // Validates complete candidate, invalidates old generation and rebuilds due work.
    bool restore(const DeferredCheckpoint& checkpoint);
    void clear();
    DeferredStats stats() const;
    void setCalculationPaused(bool paused);
    bool waitIdle(std::chrono::milliseconds timeout); // offline/lifecycle diagnostics; never in game ticks/save
private:
    struct Impl;
    std::unique_ptr<Impl> impl_;
};
// Schema 2 permits one player record beyond the ordinary limit. Reads schema 1.
// Both versions use a <=32 MiB JSON envelope with finite, atomic decode.
std::vector<std::uint8_t> encodeDeferred(const DeferredCheckpoint& checkpoint);
bool decodeDeferred(std::span<const std::uint8_t> bytes, DeferredCheckpoint& checkpoint) noexcept;
} // namespace lp
