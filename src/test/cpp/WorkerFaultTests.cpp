#include "living_physique/Deferred.hpp"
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
    explicit Scope(bool gated = false, bool novel = false, bool main = false) {
        failures = 0; firstFailure = 0; secondFailure = 0; entered = false;
        hold = gated; novelSizesOnly = novel; mainOnly = main;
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
        // Record sizes used by one successful projection/result construction.
        // Unlike allocation ordinals or deque block sizes, these are discovered
        // from the actual implementation/toolchain running the test.
        lp::Deferred calibration({.calculationPaused = true});
        check(calibration.addActor(1, lp::initialState(0)) && calibration.requestProjection(1, body, true, 39, 0ms),
              "publication allocation calibration failed");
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
        if (name == "publication" || name == "all") readyPublicationFailure();
        if (name == "take-results" || name == "all") takeResultsFailure();
        check(name == "all" || name == "sustained" || name == "parallel" || name == "cancellation" ||
              name == "publication" || name == "take-results",
              "unknown worker fault case");
        std::cout << "Worker fault recovery passed: " << name << '\n';
        return 0;
    } catch (const std::exception& error) {
        worker_fault::enabled = false; worker_fault::hold = false;
        std::cerr << "Worker fault recovery failed: " << name << ": " << error.what() << '\n';
        return 1;
    }
}
