#include "living_physique/Deferred.hpp"
#include "living_physique/MorphQueue.hpp"
#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <iostream>
#include <new>
#include <optional>
#include <stdexcept>
#include <string>
#include <string_view>
#include <thread>
#ifdef _WIN32
#include <malloc.h>
#endif

// Fault injection belongs only to this standalone test executable. After setup,
// Deferred owns the only non-main thread. No production fault callback or STL
// allocation ordinal is needed: all of that thread's allocation attempts fail.
namespace worker_fault {
using Clock = std::chrono::steady_clock;
std::thread::id mainThread;
std::atomic<bool> enabled{}, hold{}, entered{};
std::atomic<bool> recordSizes{}, novelSizesOnly{}, mainOnly{};
std::array<std::size_t, 128> knownSizes{};
std::atomic<std::size_t> knownCount{};
std::atomic<std::uint64_t> failures{};
std::atomic<std::size_t> permitted{};
std::atomic<std::int64_t> firstFailure{}, secondFailure{};

void allocation(std::size_t size) {
    const bool main = std::this_thread::get_id() == mainThread;
    if (!main && recordSizes.load(std::memory_order_acquire)) {
        const auto count = knownCount.load(std::memory_order_acquire);
        bool known{};
        for (std::size_t i = 0; i < count; ++i) if (knownSizes[i] == size) known = true;
        if (!known && count < knownSizes.size()) {
            knownSizes[count] = size;
            knownCount.store(count + 1, std::memory_order_release);
        }
    }
    if (!enabled.load(std::memory_order_acquire) || main != mainOnly.load(std::memory_order_acquire)) return;
    if (novelSizesOnly.load(std::memory_order_acquire)) {
        const auto count = knownCount.load(std::memory_order_acquire);
        for (std::size_t i = 0; i < count; ++i) if (knownSizes[i] == size) return;
    }
    if (const auto remaining = permitted.load(std::memory_order_acquire); remaining) {
        permitted.store(remaining - 1, std::memory_order_release);
        return;
    }
    const auto index = failures.fetch_add(1, std::memory_order_acq_rel);
    const auto now = std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now().time_since_epoch()).count();
    if (index == 0) firstFailure.store(now, std::memory_order_release);
    if (index == 1) secondFailure.store(now, std::memory_order_release);
    entered.store(true, std::memory_order_release);
    while (hold.load(std::memory_order_acquire) && enabled.load(std::memory_order_acquire))
        std::this_thread::sleep_for(std::chrono::milliseconds(1));
    throw std::bad_alloc{};
}
void* allocate(std::size_t size) {
    allocation(size);
    if (auto* result = std::malloc(size ? size : 1)) return result;
    throw std::bad_alloc{};
}
void* aligned(std::size_t size, std::size_t alignment) {
    allocation(size);
#ifdef _WIN32
    if (auto* result = _aligned_malloc(size ? size : 1, alignment)) return result;
#else
    void* result{};
    if (posix_memalign(&result, alignment, size ? size : 1) == 0) return result;
#endif
    throw std::bad_alloc{};
}
void freeAligned(void* pointer) noexcept {
#ifdef _WIN32
    _aligned_free(pointer);
#else
    std::free(pointer);
#endif
}
struct Scope {
    explicit Scope(bool gated = false, bool novel = false, bool main = false, std::size_t allowance = 0) {
        failures = 0; firstFailure = 0; secondFailure = 0; entered = false;
        hold = gated; novelSizesOnly = novel; mainOnly = main; permitted = allowance;
        enabled.store(true, std::memory_order_release);
    }
    ~Scope() { release(); }
    void release() noexcept {
        enabled.store(false, std::memory_order_release);
        hold.store(false, std::memory_order_release);
    }
};
} // namespace worker_fault

void* operator new(std::size_t size) { return worker_fault::allocate(size); }
void* operator new[](std::size_t size) { return worker_fault::allocate(size); }
void operator delete(void* pointer) noexcept { std::free(pointer); }
void operator delete[](void* pointer) noexcept { std::free(pointer); }
void operator delete(void* pointer, std::size_t) noexcept { std::free(pointer); }
void operator delete[](void* pointer, std::size_t) noexcept { std::free(pointer); }
void* operator new(std::size_t size, std::align_val_t alignment) { return worker_fault::aligned(size, static_cast<std::size_t>(alignment)); }
void* operator new[](std::size_t size, std::align_val_t alignment) { return worker_fault::aligned(size, static_cast<std::size_t>(alignment)); }
void operator delete(void* pointer, std::align_val_t) noexcept { worker_fault::freeAligned(pointer); }
void operator delete[](void* pointer, std::align_val_t) noexcept { worker_fault::freeAligned(pointer); }
void operator delete(void* pointer, std::size_t, std::align_val_t) noexcept { worker_fault::freeAligned(pointer); }
void operator delete[](void* pointer, std::size_t, std::align_val_t) noexcept { worker_fault::freeAligned(pointer); }
void* operator new(std::size_t size, const std::nothrow_t&) noexcept { try { return ::operator new(size); } catch (...) { return nullptr; } }
void* operator new[](std::size_t size, const std::nothrow_t&) noexcept { try { return ::operator new[](size); } catch (...) { return nullptr; } }
void operator delete(void* pointer, const std::nothrow_t&) noexcept { std::free(pointer); }
void operator delete[](void* pointer, const std::nothrow_t&) noexcept { std::free(pointer); }
void* operator new(std::size_t size, std::align_val_t alignment, const std::nothrow_t&) noexcept { try { return ::operator new(size, alignment); } catch (...) { return nullptr; } }
void* operator new[](std::size_t size, std::align_val_t alignment, const std::nothrow_t&) noexcept { try { return ::operator new[](size, alignment); } catch (...) { return nullptr; } }
void operator delete(void* pointer, std::align_val_t, const std::nothrow_t&) noexcept { worker_fault::freeAligned(pointer); }
void operator delete[](void* pointer, std::align_val_t, const std::nothrow_t&) noexcept { worker_fault::freeAligned(pointer); }

namespace {
using namespace std::chrono_literals;
using Clock = std::chrono::steady_clock;
void check(bool value, const char* message) { if (!value) throw std::runtime_error(message); }
template<class Predicate> void eventually(Predicate predicate) {
    const auto deadline = Clock::now() + 5s;
    while (!predicate()) {
        check(Clock::now() < deadline, "worker fault checkpoint timed out");
        std::this_thread::sleep_for(1ms);
    }
}
void same(const lp::State& actual, const lp::State& expected) {
    check(lp::encode(actual) == lp::encode(expected), "worker recovery differs from exact sequential state");
}
lp::DeferredCommand command(double day) {
    lp::DeferredCommand value;
    value.kind = lp::CommandKind::activity; value.day = day; value.units = .6;
    value.activity.weights = {1, .8, .7, .6, .9, 1};
    value.activity.scale = .7; value.activity.energyPerUnit = .04;
    value.nutrition.mode = lp::NutritionMode::standalone;
    return value;
}
void reference(lp::State& state, std::optional<lp::SurvivalSample>& held, const lp::DeferredCommand& action) {
    auto next = action.kind == lp::CommandKind::activity ?
        lp::trainActivity(state, action.day, action.units, action.activity, action.rules) :
        lp::advance(state, action.day, action.rules);
    next.nutrition = lp::advanceNutrition(state.nutrition, action.day, action.nutrition, held.value_or(action.sample));
    held = action.sample;
    if (action.kind == lp::CommandKind::activity)
        next.nutrition = lp::expendNutrition(next.nutrition, action.day,
            action.units * action.activity.energyPerUnit, action.nutrition, action.sample);
    if (action.kind == lp::CommandKind::food)
        next.nutrition = lp::feedNutrition(next.nutrition, action.day, action.units, action.nutrition, action.sample);
    state = next;
}
std::shared_ptr<const lp::Profile> profile(bool empty = false) {
    lp::Profile result;
    result.id = "worker-fault";
    if (!empty) {
        lp::MorphRule morph;
        morph.name = "Muscle"; morph.above = {1, .2, .3, .1, .2, .5};
        morph.below = {-1, -.1, -.2, -.3, -.4, -.5}; morph.nutritionAbove = -.3;
        result.morphs.push_back(morph);
    }
    // A valid empty portable profile isolates publication from projection's
    // workspace/map allocations. It is not an advertised runtime body profile.
    lp::compileProfile(result);
    return std::make_shared<const lp::Profile>(std::move(result));
}
void result(lp::Deferred& queue, const lp::State& expected, const std::shared_ptr<const lp::Profile>& body,
            std::uint64_t token, std::uint64_t sequence) {
    check(queue.waitIdle(5s), "accepted work did not recover after allocator fault removal");
    const auto saved = queue.snapshot();
    check(saved.actors.size() == 1 && saved.actors[0].pending.empty() &&
          saved.actors[0].committedSequence == sequence, "recovery lost or duplicated an admitted command");
    same(saved.actors[0].state, expected);
    const auto values = queue.takeResults(8);
    check(values.size() == 1 && values[0].token == token && values[0].morphs == lp::evaluate(expected, *body, true),
          "recovery failed to publish the newest exact projection once");
    check(queue.takeResults(8).empty(), "recovery published a duplicate ready entry");
}

void sustainedProjectionFailure() {
    const auto body = profile();
    lp::Deferred queue({.calculationPaused = true});
    check(queue.addActor(20, lp::initialState(0), true, 7), "fault actor registration failed");
    const auto first = command(1);
    check(queue.requestProjection(20, body, true, 10, 0ms) && queue.enqueue(20, first, 0ms), "fault work preparation failed");
    eventually([&] { return queue.stats().inFlight == 1; });
    const auto retained = lp::encodeDeferred(queue.snapshot());
    worker_fault::Scope faults;
    queue.setCalculationPaused(false);
    eventually([] { return worker_fault::failures.load() >= 2; });
    const auto interval = worker_fault::secondFailure.load() - worker_fault::firstFailure.load();
    check(interval >= std::chrono::duration_cast<std::chrono::nanoseconds>(95ms).count(),
          "worker retries allocation failure without the bounded cooldown");
    check(!queue.waitIdle(250ms), "pending failed work incorrectly reports idle");
    check(worker_fault::failures.load() <= 8, "sustained allocation failure caused a tight retry loop");
    check(lp::encodeDeferred(queue.snapshot()) == retained && queue.takeResults(1).empty(),
          "failed projection partially consumed or published the admitted prefix");
    faults.release();
    auto expected = lp::initialState(0); std::optional<lp::SurvivalSample> held;
    reference(expected, held, first);
    result(queue, expected, body, 10, 1);
    const auto completed = queue.stats().jobs;
    std::this_thread::sleep_for(150ms);
    check(queue.stats().jobs == completed, "worker kept retrying after successful recovery");
}

void concurrentOrdinaryAdmission() {
    const auto body = profile();
    lp::Deferred queue({.calculationPaused = true});
    check(queue.addActor(20, lp::initialState(0), true, 7) &&
          queue.addActor(21, lp::initialState(0), true, 8), "parallel actors registration failed");
    const auto first = command(1), ordinary = command(2);
    auto second = command(1.25);
    second.kind = lp::CommandKind::food; second.units = 2;
    check(queue.requestProjection(20, body, true, 20, 0ms) && queue.enqueue(20, first, 0ms), "parallel preparation failed");
    eventually([&] { return queue.stats().inFlight == 1; });
    worker_fault::Scope faults(true);
    queue.setCalculationPaused(false);
    eventually([] { return worker_fault::entered.load(); });
    // With prefix capacity reserved by production, this gate is inside numeric
    // projection outside the mutex. Producers can install a competing due node.
    check(queue.enqueue(20, second, 0ms) && queue.enqueue(21, ordinary, 0ms),
          "producer could not append food/independent activity during a failing in-flight projection");
    const auto before = queue.snapshot();
    check(before.actors[0].pending.size() == 2 && before.actors[0].committedSequence == 0,
          "parallel admission changed the still-uncommitted prefix");
    faults.release();
    check(queue.waitIdle(5s), "parallel recovery failed to drain");
    auto expected = lp::initialState(0), other = expected;
    std::optional<lp::SurvivalSample> held, otherHeld;
    reference(expected, held, first); reference(expected, held, second); reference(other, otherHeld, ordinary);
    same(queue.state(20)->state, expected); same(queue.state(21)->state, other);
    const auto after = queue.snapshot();
    check(after.actors[0].committedSequence == 2 && after.actors[1].committedSequence == 1 && queue.stats().pending == 0,
          "retained/producer schedule merge lost or repeated accepted work");
    const auto values = queue.takeResults(8);
    check(values.size() == 1 && values[0].id == 20 && values[0].token == 20 &&
          values[0].morphs == lp::evaluate(expected, *body, true), "parallel recovery published stale projection");
}

void cancellationAndRenewal() {
    const auto body = profile();
    for (const bool renew : {false, true}) {
        lp::Deferred queue({.calculationPaused = true});
        check(queue.addActor(20, lp::initialState(0), true, 7), "cancel actor registration failed");
        const auto first = command(1);
        check(queue.requestProjection(20, body, true, 30, 0ms) && queue.enqueue(20, first, 0ms), "cancel preparation failed");
        eventually([&] { return queue.stats().inFlight == 1; });
        const auto oldIncarnation = queue.state(20)->incarnation;
        const auto oldStale = queue.stats().stale;
        worker_fault::Scope faults(true);
        queue.setCalculationPaused(false);
        eventually([] { return worker_fault::entered.load(); });
        auto expected = lp::initialState(renew ? 0 : 10);
        std::optional<lp::SurvivalSample> held;
        if (renew) {
            check(queue.renewActor(20), "renew during a failing projection was refused");
            reference(expected, held, first);
        } else {
            lp::ActorCheckpoint replacement;
            replacement.id = 20; replacement.baseId = 9; replacement.state = expected; replacement.pauseDay = 10;
            const auto fresh = command(10.25);
            replacement.pending.push_back(fresh);
            check(queue.restore(lp::DeferredCheckpoint{{replacement}}), "restore during a failing projection was refused");
            reference(expected, held, fresh);
        }
        check(queue.requestProjection(20, body, true, 31, 0ms), "new incarnation projection was refused");
        faults.release();
        result(queue, expected, body, 31, 1);
        check(queue.state(20)->incarnation > oldIncarnation && queue.stats().stale > oldStale,
              "cancelled worker node/result resurrected the older generation/incarnation");
    }
}

void readyPublicationFailure() {
    const auto body = profile(true);
    check(lp::evaluate(lp::initialState(0), *body, true).empty(), "publication probe unexpectedly projects outputs");
    {
        // Record a coalesced result for the same projection while the actor
        // already owns a ready-list node. A first publication must additionally
        // allocate that node. A new projection token would discard it.
        lp::Deferred calibration({.calculationPaused = true});
        check(calibration.addActor(1, lp::initialState(0)) && calibration.requestProjection(1, body, true, 40, 0ms),
              "publication allocation calibration failed");
        calibration.setCalculationPaused(false);
        check(calibration.waitIdle(5s) && calibration.stats().results == 1, "publication calibration has no retained node");
        calibration.setCalculationPaused(true);
        check(calibration.enqueue(1, command(1), 0ms), "coalesced publication calibration failed");
        eventually([&] { return calibration.stats().inFlight == 1; });
        worker_fault::knownCount = 0;
        worker_fault::recordSizes = true;
        calibration.setCalculationPaused(false);
        check(calibration.waitIdle(5s), "publication allocation calibration did not finish");
        worker_fault::recordSizes = false;
        check(worker_fault::knownCount.load() != 0 && worker_fault::knownCount.load() < worker_fault::knownSizes.size(),
              "publication allocation calibration was incomplete");
    }
    lp::Deferred queue({.calculationPaused = true});
    constexpr std::uint32_t actors = 4096; // Actual supported bound, not a deque allocation assumption.
    const auto action = command(1);
    for (std::uint32_t id = 1; id <= actors; ++id)
        check(queue.addActor(id, lp::initialState(0), true, id + 0x10000) && queue.enqueue(id, action, 0ms) &&
              queue.requestProjection(id, body, true, 40, 0ms), "publication probe preparation failed");
    eventually([&] { return queue.stats().inFlight == 1; });
    worker_fault::Scope faults(false, true);
    queue.setCalculationPaused(false);
    eventually([] { return worker_fault::failures.load() != 0; });
    check(!queue.waitIdle(150ms), "failed ready publication incorrectly reports idle");
    auto expected = lp::initialState(0); std::optional<lp::SurvivalSample> held;
    reference(expected, held, action);
    const auto partial = queue.snapshot();
    check(partial.actors.size() == actors, "publication failure lost registered actors");
    bool retained{};
    for (const auto& actor : partial.actors) {
        check(actor.committedSequence + actor.pending.size() == 1, "ready allocation failure partially committed a command");
        if (actor.pending.empty()) same(actor.state, expected);
        else { retained = true; same(actor.state, lp::initialState(0)); }
    }
    check(retained, "publication fault did not retain a pending transaction");
    faults.release();
    check(queue.waitIdle(10s), "ready publication did not recover after allocator fault removal");
    const auto complete = queue.snapshot();
    for (const auto& actor : complete.actors) {
        check(actor.pending.empty() && actor.committedSequence == 1, "publication recovery lost or duplicated a command");
        same(actor.state, expected);
    }
    const auto values = queue.takeResults(actors + 1);
    check(values.size() == actors && queue.takeResults(1).empty(), "publication recovery lost or duplicated ready actors");
    for (const auto& value : values) check(value.token == 40 && value.morphs.empty(), "publication recovery corrupted empty projections");
}

void selectionReversalSuppressesOldProjection() {
    const auto body = profile();
    constexpr lp::ActorId companion = 20, blocker = 21;
    const auto first = command(1), second = command(1.25);
    auto cutoff = command(1.5);
    cutoff.kind = lp::CommandKind::pause;
    const auto resume = command(3);
    auto prefix = lp::initialState(0);
    std::optional<lp::SurvivalSample> held;
    reference(prefix, held, first);
    auto expected = prefix;
    reference(expected, held, second);
    reference(expected, held, cutoff);
    const auto gap = resume.day - cutoff.day;
    expected.day = expected.nutrition.day = resume.day;
    expected.quotaDay = 3;
    for (auto& region : expected.regions) region.lastActiveDay += gap;
    const auto earlyMorphs = lp::evaluate(prefix, *body, true);
    const auto resumedMorphs = lp::evaluate(expected, *body, true);
    check(earlyMorphs != resumedMorphs, "Selection reversal needs a visibly different retained prefix");

    {
        // Learn the single-morph worker allocations, including a ready node.
        // The blocking actor has an output workspace far larger than any of these.
        lp::Deferred calibration({.batchEvents = 1, .calculationPaused = true});
        check(calibration.addActor(companion, lp::initialState(0)) &&
              calibration.requestProjection(companion, body, true, 51, 60s) &&
              calibration.enqueue(companion, first, 0ms), "Selection reversal allocation calibration setup");
        eventually([&] { return calibration.stats().inFlight == 1; });
        worker_fault::knownCount = 0;
        worker_fault::recordSizes = true;
        calibration.setCalculationPaused(false);
        const bool settled = calibration.waitIdle(5s);
        worker_fault::recordSizes = false;
        check(settled && worker_fault::knownCount > 0 && calibration.stats().results == 1,
              "Selection reversal allocation calibration did not publish");
    }
    lp::Profile large;
    large.id = "selection-reversal-blocker";
    for (unsigned index = 0; index < 127; ++index) {
        auto morph = body->morphs.front();
        morph.name = "Blocker" + std::to_string(index);
        large.morphs.push_back(std::move(morph));
    }
    lp::compileProfile(large);
    const auto blockerBody = std::make_shared<const lp::Profile>(std::move(large));
    lp::DeferredCheckpoint restored;
    bool livePrefixPublished{}, restoredPrefixPublished{};
    for (const bool reload : {false, true}) {
        lp::Deferred queue({.batchEvents = 1, .calculationPaused = true});
        if (reload) {
            // Hold an old generation until both restored jobs have their
            // projections. Restoring schedules the companion's first prefix.
            constexpr lp::ActorId oldGeneration = 1;
            check(queue.addActor(oldGeneration, lp::initialState(0)) &&
                  queue.enqueue(oldGeneration, first, 0ms), "Restore gate setup");
            eventually([&] { return queue.stats().inFlight == 1; });
            check(queue.restore(restored) && queue.requestProjection(companion, body, true, 51, 0ms) &&
                  queue.requestProjection(blocker, blockerBody, true, 52, 0ms),
                  "Selection reversal did not restore its pending prefix");
        } else {
            check(queue.addActor(companion, lp::initialState(0)) && queue.addActor(blocker, lp::initialState(0)) &&
                  queue.requestProjection(companion, body, true, 51, 60s) && queue.enqueue(companion, first, 0ms),
                  "Live selection reversal setup");
            eventually([&] { return queue.stats().inFlight == 1; });
            // The independent projection is due before the companion's
            // second batch. Its allocator gate gives a deterministic read point.
            check(queue.requestProjection(blocker, blockerBody, true, 52, 0ms) &&
                  queue.enqueue(companion, second, 0ms) && queue.setActive(companion, false, cutoff, 0ms) &&
                  queue.setActive(companion, true, resume, 0ms), "Live selection reversal admission");
            check(lp::decodeDeferred(lp::encodeDeferred(queue.snapshot()), restored),
                  "Could not save the still-pending selection reversal");
        }
        check(queue.setServiceClass(companion, lp::ServiceClass::companion), "Assign the companion publication lane");
        worker_fault::Scope fault(true, true);
        queue.setCalculationPaused(false);
        eventually([] { return worker_fault::entered.load(); });
        const auto mid = queue.snapshot();
        const auto& actor = mid.actors.front();
        check(actor.id == companion && actor.committedSequence == 1 && actor.pending.size() == 3 &&
              actor.pending[1].kind == lp::CommandKind::pause && actor.pending[2].kind == lp::CommandKind::resume,
              "Blocker did not stop the worker between the old prefix and its selection barriers");
        const auto early = queue.takeResults(1);
        if (!early.empty())
            check(early[0].id == companion && early[0].token == 51 && early[0].morphs == earlyMorphs,
                  "Expected the stale companion prefix at the deterministic read point");
        (reload ? restoredPrefixPublished : livePrefixPublished) = !early.empty();
        fault.release();

        check(queue.waitIdle(5s), "Selection reversal did not settle");
        const auto final = queue.snapshot().actors.front();
        check(final.id == companion && final.active && final.admissionActive && final.committedSequence == 4 &&
              final.pending.empty(), "Selection reversal lost or duplicated admitted work");
        same(final.state, expected);
        const auto results = queue.takeResults(2);
        const auto current = std::ranges::find(results, companion, &lp::DeferredResult::id);
        check(results.size() == 2 && current != results.end() && current->token == 51 &&
              current->morphs == resumedMorphs &&
              std::ranges::find(results, blocker, &lp::DeferredResult::id) != results.end(),
              "Selection reversal did not publish the final companion and independent results");
    }
    check(!livePrefixPublished && !restoredPrefixPublished,
          livePrefixPublished && restoredPrefixPublished ? "Live and restored pre-OFF prefixes republished after ON" :
          livePrefixPublished ? "Live pre-OFF prefix republished after ON" : "Restored pre-OFF prefix republished after ON");
}

void takeResultsFailure() {
    const auto body = profile();
    lp::Deferred queue;
    check(queue.addActor(20, lp::initialState(0), true, 7) && queue.enqueue(20, command(1), 0ms) &&
          queue.requestProjection(20, body, true, 50, 0ms) && queue.waitIdle(5s), "readback fault preparation failed");
    const auto before = queue.snapshot();
    worker_fault::Scope faults(false, false, true);
    const auto refused = queue.takeResults(1);
    const auto held = queue.stats();
    faults.release();
    check(worker_fault::failures.load() != 0 && refused.empty() && held.results == 1,
          "takeResults allocation refusal lost the cached ready result");
    check(lp::encodeDeferred(queue.snapshot()) == lp::encodeDeferred(before), "takeResults allocation refusal changed physiology");
    const auto recovered = queue.takeResults(1);
    check(recovered.size() == 1 && recovered[0].token == 50 &&
          recovered[0].morphs == lp::evaluate(before.actors[0].state, *body, true) && queue.takeResults(1).empty(),
          "takeResults did not return the exact retained result once after allocator recovery");
}
void applicationQueueAdmissionFailure() {
    bool orphan{}, consumedCaller{}, completed{};
    std::size_t refusals{};
    // Sweep the actual short insertion path, including either container and the
    // optional result's default map. No STL allocation ordinal is assumed.
    for (std::size_t allowance = 0; allowance < 64; ++allowance) {
        lp::MorphQueue queue;
        lp::ApplyRequest request; request.id = 42; request.result.emplace();
        request.result->id = 42; request.result->revision = 7; request.result->token = 19;
        request.result->morphs.emplace("Probe", .75F);
        const auto expected = request.result->morphs;
        bool admitted{};
        worker_fault::Scope faults(false, false, true, allowance);
        try { admitted = queue.put(std::move(request)); } catch (const std::bad_alloc&) {}
        const auto failures = worker_fault::failures.load(); faults.release();
        if (!admitted) {
            ++refusals;
            orphan |= queue.size() != 0;
            consumedCaller |= !request.result || request.result->id != 42 || request.result->revision != 7 ||
                request.result->token != 19 || request.result->morphs != expected;
            // A refused insertion must not poison future clears for this ID.
            check(queue.put({42, std::nullopt}), "application clear retry refused after allocator recovery");
            std::size_t clears{};
            const auto drained = queue.drain(1, 8, 100, [] { return 0.0; }, [&](const auto& pending) {
                check(pending.id == 42 && !pending.result, "application clear retry payload changed");
                ++clears; return lp::ApplyDisposition::applied;
            });
            orphan |= clears != 1 || drained.applied != 1 || queue.size() != 0;
        } else {
            const auto drained = queue.drain(1, 8, 100, [] { return 0.0; }, [&](const auto& pending) {
                check(pending.id == 42 && pending.result && pending.result->revision == 7 &&
                    pending.result->token == 19 && pending.result->morphs == expected, "application result changed during admission");
                return lp::ApplyDisposition::applied;
            });
            check(drained.applied == 1 && queue.size() == 0, "admitted application result unreachable");
            if (!failures) { completed = true; break; }
        }
    }
    check(completed && refusals >= 2, "application insertion fault sweep did not cover its allocations");
    check(!orphan, "application allocation refusal left an unreachable result/clear entry");
    check(!consumedCaller, "application allocation refusal consumed the caller's retry payload");
}
void applicationQueueDeferralFailure() {
    lp::MorphQueue queue;
    check(queue.put({1, std::nullopt}) && queue.put({2, std::nullopt}) && queue.put({3, std::nullopt}), "application deferral preparation failed");
    std::array<unsigned, 4> calls{};
    bool threw{}; lp::ApplyDrain drained;
    worker_fault::Scope faults(false, false, true);
    try {
        drained = queue.drain(2, 3, 100, [] { return 0.0; }, [&](const auto& pending) {
            ++calls[pending.id];
            return pending.id == 1 ? lp::ApplyDisposition::defer : lp::ApplyDisposition::applied;
        });
    } catch (const std::bad_alloc&) { threw = true; }
    const auto failures = worker_fault::failures.load(); faults.release();
    check(!threw && !failures && drained.checked == 3 && drained.applied == 2 && queue.size() == 1 &&
        calls[1] == 1 && calls[2] == 1 && calls[3] == 1, "deferring an existing application allocated or lost the clear");
    const auto recovered = queue.drain(1, 3, 100, [] { return 0.0; }, [&](const auto& pending) {
        check(pending.id == 1 && !pending.result, "deferred application clear changed");
        ++calls[1]; return lp::ApplyDisposition::applied;
    });
    check(recovered.applied == 1 && calls[1] == 2 && queue.size() == 0, "deferred application clear did not recover exactly once");
}
void applicationQueueDirectHandoffFailure() {
    const auto payload = [](std::uint32_t id, std::uint64_t revision) {
        lp::DeferredResult value; value.id = id; value.revision = revision; value.token = 81;
        value.morphs.emplace("Probe", static_cast<float>(revision) / 10);
        return value;
    };
    {
        lp::MorphQueue queue(1);
        check(queue.put({1, std::nullopt}), "bounded handoff preparation failed");
        auto source = payload(2, 3); const auto expected = source.morphs;
        worker_fault::Scope faults(false, false, true);
        const bool accepted = queue.put(source);
        const auto failures = worker_fault::failures.load(); faults.release();
        check(!accepted && !failures && queue.size() == 1 && source.id == 2 && source.revision == 3 &&
            source.token == 81 && source.morphs == expected, "bounded handoff consumed its caller's result");
    }
    {
        lp::MorphQueue queue;
        check(queue.put({1, std::nullopt}), "clear-to-result preparation failed");
        auto source = payload(1, 4); const auto expected = source.morphs;
        worker_fault::Scope faults(false, false, true);
        const bool accepted = queue.put(source);
        const auto failures = worker_fault::failures.load(); faults.release();
        if (!accepted) {
            check(failures && source.id == 1 && source.revision == 4 && source.token == 81 && source.morphs == expected,
                "clear-to-result allocation refusal consumed caller data");
            const auto clear = queue.drain(1, 1, 100, [] { return 0.0; }, [](const auto& request) {
                check(request.id == 1 && !request.result, "failed optional construction destroyed the previous clear");
                return lp::ApplyDisposition::applied;
            });
            check(clear.applied == 1 && queue.put(source), "clear-to-result retry did not recover");
        }
        const auto applied = queue.drain(1, 1, 100, [] { return 0.0; }, [&](const auto& request) {
            check(request.id == 1 && request.result && request.result->revision == 4 &&
                request.result->morphs == expected, "safe result handoff changed payload");
            return lp::ApplyDisposition::applied;
        });
        check(applied.applied == 1 && queue.size() == 0, "safe result handoff left an unreachable payload");
    }
    {
        lp::MorphQueue queue;
        auto previous = payload(1, 5); check(queue.put(previous), "result replacement preparation failed");
        auto source = payload(1, 6); const auto expected = source.morphs;
        worker_fault::Scope faults(false, false, true);
        const bool accepted = queue.put(source);
        const auto failures = worker_fault::failures.load(); faults.release();
        check(accepted && !failures && queue.size() == 1, "replacing an existing result allocated");
        queue.drain(1, 1, 100, [] { return 0.0; }, [&](const auto& request) {
            check(request.result && request.result->revision == 6 && request.result->morphs == expected,
                "existing result replacement changed newest payload");
            return lp::ApplyDisposition::defer;
        });
        worker_fault::Scope clearFaults(false, false, true);
        const bool cleared = queue.put({1, std::nullopt});
        const auto clearFailures = worker_fault::failures.load(); clearFaults.release();
        check(cleared && !clearFailures, "scope clear replacing a result allocated");
        queue.drain(1, 1, 100, [] { return 0.0; }, [](const auto& request) {
            check(!request.result, "scope clear did not replace its old result");
            return lp::ApplyDisposition::applied;
        });
        check(queue.size() == 0, "scope clear replacement left a pending result");
    }
}
void applicationQueueCallbackFailure() {
    lp::MorphQueue queue;
    lp::DeferredResult source; source.id = 1; source.revision = 9; source.token = 99;
    source.morphs.emplace("Probe", .5F);
    check(queue.put(source) && queue.put({2, std::nullopt}), "application exception preparation failed");
    bool threw{};
    try {
        queue.drain(2, 2, 100, [] { return 0.0; }, [](const auto&) -> lp::ApplyDisposition {
            throw std::runtime_error("application provider failure");
        });
    } catch (const std::runtime_error&) { threw = true; }
    check(threw && queue.size() == 2, "application callback exception consumed the current request");
    unsigned expected = 1;
    const auto recovered = queue.drain(2, 2, 100, [] { return 0.0; }, [&](const auto& pending) {
        check(pending.id == expected++, "application exception recovery lost original order");
        if (pending.id == 1) check(pending.result && pending.result->revision == 9 && pending.result->token == 99 &&
            pending.result->morphs.at("Probe") == .5F, "application callback exception consumed its result payload");
        else check(!pending.result, "application exception recovery changed its clear payload");
        return lp::ApplyDisposition::applied;
    });
    check(recovered.applied == 2 && queue.size() == 0, "application exception recovery left pending requests");
}
} // namespace

int main(int argc, char** argv) {
    worker_fault::mainThread = std::this_thread::get_id();
    // A vulnerable baseline exits distinctly instead of invoking Windows crash UI.
    std::set_terminate([] { std::fputs("UNCAUGHT WORKER FAILURE\n", stderr); std::_Exit(86); });
    const std::string_view name = argc == 2 ? argv[1] : "all";
    try {
        if (name == "sustained" || name == "all") sustainedProjectionFailure();
        if (name == "parallel" || name == "all") concurrentOrdinaryAdmission();
        if (name == "cancellation" || name == "all") cancellationAndRenewal();
        if (name == "publication" || name == "all") {
            readyPublicationFailure(); selectionReversalSuppressesOldProjection();
        }
        if (name == "take-results" || name == "all") takeResultsFailure();
        if (name == "application-queue" || name == "all") {
            applicationQueueAdmissionFailure(); applicationQueueDirectHandoffFailure();
            applicationQueueDeferralFailure(); applicationQueueCallbackFailure();
        }
        check(name == "all" || name == "sustained" || name == "parallel" || name == "cancellation" ||
              name == "publication" || name == "take-results" || name == "application-queue",
              "unknown worker fault case");
        std::cout << "Worker fault recovery passed: " << name << '\n';
        return 0;
    } catch (const std::exception& error) {
        worker_fault::enabled = false; worker_fault::hold = false;
        std::cerr << "Worker fault recovery failed: " << name << ": " << error.what() << '\n';
        return 1;
    }
}
