#include "living_physique/Deferred.hpp"
#include <nlohmann/json.hpp>
#include <algorithm>
#include <cmath>
#include <condition_variable>
#include <limits>
#include <map>
#include <mutex>
#include <new>
#include <stdexcept>
#include <thread>
#include <type_traits>
#include <unordered_map>
#include <unordered_set>
#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <Windows.h>
#endif

namespace lp {
namespace {
using Json = nlohmann::json;
using Clock = std::chrono::steady_clock;
constexpr std::size_t maxEvents = 16384;
constexpr std::size_t maxBytes = 32 * 1024 * 1024;
// Compact JSON objects are <1024 bytes each even with longest binary64 literals.
// Keep an extra MiB for the envelope, metadata and one separately charged
// player record. Commands for the player still count against the shared budget.
constexpr std::size_t chargedBytes = 1024, payloadBudget = maxBytes - 1024 * 1024;
bool dayValid(double day) { return std::isfinite(day) && day >= 0 && day < 9223372036854775808.0; }
bool commandValid(const DeferredCommand& c) {
    if (c.kind < CommandKind::advance || c.kind > CommandKind::resume || !dayValid(c.day) ||
        !std::isfinite(c.units) || c.units < 0 || !valid(c.rules) || !valid(c.nutrition) || !valid(c.sample)) return false;
    if (c.kind == CommandKind::food && (c.units <= 0 || c.units > c.nutrition.maxMeal)) return false;
    if (!std::isfinite(c.activity.scale) || c.activity.scale <= 0 || !std::isfinite(c.activity.energyPerUnit) || c.activity.energyPerUnit < 0) return false;
    for (const auto weight : c.activity.weights) if (!std::isfinite(weight) || weight < 0) return false;
    return c.kind != CommandKind::activity || (c.units <= 10000 &&
        std::isfinite(c.units * c.activity.scale) && std::isfinite(c.units * c.activity.energyPerUnit));
}
bool control(const DeferredCommand& c) { return c.kind == CommandKind::pause || c.kind == CommandKind::resume; }
double tailDay(const ActorCheckpoint& actor) {
    if (actor.pendingPause) return actor.pendingPause->day;
    return actor.pending.empty() ? actor.state.day : actor.pending.back().day;
}
bool checkpointValid(const DeferredCheckpoint& checkpoint, bool reservePlayer) {
    const auto slots = maxOrdinaryActors + static_cast<std::size_t>(reservePlayer);
    if (checkpoint.actors.size() > slots) return false;
    std::unordered_set<ActorId> ids;
    std::size_t total{};
    for (const auto& actor : checkpoint.actors) {
        if (!actor.id || !ids.insert(actor.id).second || !valid(actor.state) || !dayValid(actor.pauseDay) ||
            actor.pauseDay > actor.state.day || (actor.observation && !valid(*actor.observation)) ||
            actor.pending.size() > 1026 || actor.pending.size() + static_cast<std::size_t>(actor.pendingPause.has_value()) >
                std::numeric_limits<std::uint64_t>::max() - actor.committedSequence) return false;
        bool active = actor.active;
        double day = actor.state.day;
        for (const auto& c : actor.pending) {
            if (!commandValid(c) || c.day < day) return false;
            if (c.kind == CommandKind::resume) { if (active) return false; active = true; }
            else { if (!active) return false; if (c.kind == CommandKind::pause) active = false; }
            day = c.day;
        }
        if (actor.pendingPause) {
            if (!active || !commandValid(*actor.pendingPause) || actor.pendingPause->kind != CommandKind::pause || actor.pendingPause->day < day) return false;
            active = false;
        }
        if (active != actor.admissionActive) return false;
        total += actor.pending.size() + static_cast<std::size_t>(actor.pendingPause.has_value());
        if (total > maxEvents + slots * 3) return false;
    }
    const auto ordinary = checkpoint.actors.size() - static_cast<std::size_t>(reservePlayer && ids.contains(playerActorId));
    return ordinary <= maxOrdinaryActors && (ordinary + total) * chargedBytes <= payloadBudget;
}
struct Physiology {
    State state;
    std::optional<SurvivalSample> observation;
    bool active;
    double pauseDay;
};
// Advances the physiological checkpoint using the original event times and the
// observation held during each interval. No wall clock enters these formulas.
void apply(Physiology& actor, const DeferredCommand& c) {
    if (c.kind == CommandKind::resume) {
        const auto gap = c.day - actor.pauseDay;
        auto& state = actor.state;
        state.day = c.day;
        state.quotaDay = static_cast<std::int64_t>(std::floor(c.day));
        state.nutrition.day = std::min(c.day, state.nutrition.day + gap);
        for (auto& region : state.regions) region.lastActiveDay = std::min(c.day, region.lastActiveDay + gap);
        actor.active = true;
        actor.observation = c.sample;
        return;
    }
    const auto previous = actor.state;
    auto next = c.kind == CommandKind::activity ? trainActivity(previous, c.day, c.units, c.activity, c.rules)
        : advance(previous, c.day, c.rules);
    next.nutrition = advanceNutrition(previous.nutrition, c.day, c.nutrition, actor.observation.value_or(c.sample));
    actor.observation = c.sample;
    if (c.kind == CommandKind::activity) next.nutrition = expendNutrition(next.nutrition, c.day,
        c.units * c.activity.energyPerUnit, c.nutrition, c.sample);
    if (c.kind == CommandKind::food) next.nutrition = feedNutrition(next.nutrition, c.day, c.units, c.nutrition, c.sample);
    actor.state = next;
    if (c.kind == CommandKind::pause) { actor.active = false; actor.pauseDay = c.day; actor.observation.reset(); }
}
Json sampleJson(const SurvivalSample& s) { return Json::array({s.available, s.enabled, s.hunger, s.wellFedThreshold, s.modeKnown}); }
SurvivalSample sampleFrom(const Json& j) {
    if (!j.is_array() || j.size() != 5 || !j[0].is_boolean() || !j[1].is_boolean() || !j[4].is_boolean()) throw std::invalid_argument("bad sample");
    return {j[0].get<bool>(), j[1].get<bool>(), j[2].get<double>(), j[3].get<double>(), j[4].get<bool>()};
}
Json commandJson(const DeferredCommand& c) {
    return Json::array({static_cast<unsigned>(c.kind), c.day, c.units,
        Json::array({c.rules.gain, c.rules.decay, c.rules.graceDays, c.rules.dailyLimit}),
        Json::array({static_cast<unsigned>(c.nutrition.mode), c.nutrition.basalPerDay, c.nutrition.reserveDays, c.nutrition.foodPortion, c.nutrition.maxMeal}),
        Json::array({c.activity.weights, c.activity.scale, c.activity.energyPerUnit}), sampleJson(c.sample)});
}
Regions regionsFrom(const Json& j) {
    if (!j.is_array() || j.size() != regionCount) throw std::invalid_argument("bad regions");
    Regions result{};
    for (std::size_t i = 0; i < regionCount; ++i) result[i] = j[i].get<double>();
    return result;
}
unsigned unsignedSmall(const Json& j, unsigned maximum) {
    if (!j.is_number_unsigned()) throw std::invalid_argument("bad unsigned field");
    const auto value = j.get<std::uint64_t>();
    if (value > maximum) throw std::invalid_argument("unsigned field out of range");
    return static_cast<unsigned>(value);
}
DeferredCommand commandFrom(const Json& j) {
    if (!j.is_array() || j.size() != 7 || !j[3].is_array() || j[3].size() != 4 ||
        !j[4].is_array() || j[4].size() != 5 || !j[5].is_array() || j[5].size() != 3) throw std::invalid_argument("bad command");
    DeferredCommand c;
    c.kind = static_cast<CommandKind>(unsignedSmall(j[0], 4)); c.day = j[1].get<double>(); c.units = j[2].get<double>();
    c.rules = {regionsFrom(j[3][0]), regionsFrom(j[3][1]), j[3][2].get<double>(), j[3][3].get<double>()};
    c.nutrition = {static_cast<NutritionMode>(unsignedSmall(j[4][0], 3)), j[4][1].get<double>(), j[4][2].get<double>(), j[4][3].get<double>(), j[4][4].get<double>()};
    c.activity = {regionsFrom(j[5][0]), j[5][1].get<double>(), j[5][2].get<double>()}; c.sample = sampleFrom(j[6]);
    return c;
}
std::string stateHex(const State& state) {
    static constexpr char hex[] = "0123456789abcdef";
    const auto bytes = encode(state); std::string result; result.reserve(bytes.size() * 2);
    for (auto byte : bytes) { result += hex[byte >> 4]; result += hex[byte & 15]; }
    return result;
}
State stateFrom(const Json& j) {
    const auto hex = j.get<std::string>();
    if (hex.size() != 384) throw std::invalid_argument("bad state size");
    std::vector<std::uint8_t> bytes; bytes.reserve(hex.size() / 2);
    auto nibble = [](char c) -> unsigned { if (c >= '0' && c <= '9') return c - '0'; if (c >= 'a' && c <= 'f') return c - 'a' + 10; throw std::invalid_argument("bad state hex"); };
    for (std::size_t i = 0; i < hex.size(); i += 2) bytes.push_back(static_cast<std::uint8_t>((nibble(hex[i]) << 4) | nibble(hex[i + 1])));
    State state; if (!decode(bytes, state)) throw std::invalid_argument("bad state payload"); return state;
}
void append32(std::vector<std::uint8_t>& bytes, std::uint32_t value) { for (unsigned i = 0; i < 32; i += 8) bytes.push_back(static_cast<std::uint8_t>(value >> i)); }
std::uint32_t read32(std::span<const std::uint8_t> bytes, std::size_t at) { std::uint32_t value{}; for (unsigned i = 0; i < 32; i += 8) value |= static_cast<std::uint32_t>(bytes[at++]) << i; return value; }
std::uint32_t checksum(std::span<const std::uint8_t> bytes) { std::uint32_t hash = 2166136261u; for (auto byte : bytes) hash = (hash ^ byte) * 16777619u; return hash; }
} // namespace

struct Deferred::Impl {
    using Due = std::multimap<Clock::time_point, ActorId>;
    struct Record {
        ActorCheckpoint checkpoint;
        std::uint64_t incarnation{}, revision{};
        std::uint64_t selectionSequence{};
        std::shared_ptr<const Profile> profile;
        bool includeNutrition{};
        std::uint64_t token{}, projectionRevision{};
        bool scheduled{}, inFlight{}, ready{};
        ServiceClass service{ServiceClass::ordinary};
        ServiceOrder<ActorId>::Position readyPosition;
        Clock::time_point retryAfter{Clock::time_point::min()};
        Due::iterator due;
        std::unique_ptr<DeferredResult> result;
    };
    explicit Impl(DeferredOptions value) : options(value), paused(value.calculationPaused) {
        if (!options.maxActors || options.maxActors > maxOrdinaryActors || !options.maxEvents || options.maxEvents > maxEvents ||
            !options.maxEventsPerActor || options.maxEventsPerActor > 1024 || !options.batchEvents || options.batchEvents > 1024) throw std::invalid_argument("invalid deferred limits");
        batch.resize(options.batchEvents);
        worker = std::jthread([this](std::stop_token stop) { run(stop); });
    }
    ~Impl() {
        { std::scoped_lock lock(mutex); worker.request_stop(); }
        cv.notify_all();
    }
    std::size_t actorSlots() const { return options.maxActors + static_cast<std::size_t>(options.reservePlayer); }
    std::size_t chargedActors() const {
        return actors.size() - static_cast<std::size_t>(options.reservePlayer && actors.contains(playerActorId));
    }
    std::size_t movementReserve() const {
        return options.reserveMovement ? std::min(actorSlots(), options.maxEvents - 1) : 0;
    }
    std::size_t ordinaryEventLimit() const { return options.maxEvents - movementReserve(); }
    std::size_t ordinaryActorLimit() const {
        return options.maxEventsPerActor - static_cast<std::size_t>(movementReserve() && options.maxEventsPerActor > 1);
    }
    std::size_t ordinaryBudget() const { return payloadBudget - (actorSlots() * 3 + movementReserve()) * chargedBytes; }
    bool schedule(ActorId id, Record& actor, std::chrono::milliseconds delay) {
        const auto when = std::max(actor.retryAfter, Clock::now() + std::max(delay, std::chrono::milliseconds{0}));
        if (actor.scheduled) {
            if (actor.due->first <= when) return true;
            auto node = due.extract(actor.due);
            node.key() = when;
            actor.due = due.insert(std::move(node));
        } else {
            try { actor.due = due.emplace(when, id); }
            catch (const std::bad_alloc&) { return reject(); }
            actor.scheduled = true;
        }
        cv.notify_all(); return true;
    }
    void requeue(Record& actor, Due::node_type node, Clock::time_point when) {
        if (actor.scheduled && actor.due->first >= actor.retryAfter && actor.due->first <= when) return;
        if (actor.scheduled) due.erase(actor.due);
        node.key() = when;
        actor.due = due.insert(std::move(node));
        actor.scheduled = true;
    }
    void discardReady(Record& actor) noexcept {
        if (actor.ready) {
            ready.erase(actor.readyPosition, actor.service);
            actor.ready = false;
        }
        actor.result.reset();
    }
    void acceptSelection(Record& actor, bool active) noexcept {
        auto& saved = actor.checkpoint;
        saved.admissionActive = active;
        actor.selectionSequence = saved.committedSequence + saved.pending.size() + saved.pendingPause.has_value();
        discardReady(actor);
    }
    bool admit(ActorId id, Record& actor, const DeferredCommand& c, std::chrono::milliseconds delay,
        bool movement = false) {
        const bool boundary = control(c);
        const auto limit = boundary ? options.maxEvents + actorSlots() * 2 :
            movement ? options.maxEvents : ordinaryEventLimit();
        const auto actorLimit = boundary ? options.maxEventsPerActor + 2 :
            movement ? options.maxEventsPerActor : ordinaryActorLimit();
        const auto budget = boundary ? payloadBudget - actorSlots() * chargedBytes :
            movement ? payloadBudget - actorSlots() * 3 * chargedBytes : ordinaryBudget();
        const auto day = tailDay(actor.checkpoint);
        if (actor.checkpoint.pendingPause) return reject();
        bool selection = actor.checkpoint.admissionActive;
        if (c.kind == CommandKind::resume) { if (selection) return reject(); selection = true; }
        else { if (!selection) return reject(); if (c.kind == CommandKind::pause) selection = false; }
        if (c.day < day || actor.checkpoint.pending.size() >= actorLimit || pending >= limit ||
            (chargedActors() + pending + 1) * chargedBytes > budget ||
            actor.checkpoint.pending.size() >= std::numeric_limits<std::uint64_t>::max() - actor.checkpoint.committedSequence) return reject();
        // Prepare every allocation before committing an ordinary receipt. In
        // particular, a first/earlier due-node allocation cannot throw after the
        // command has entered pending and cause its caller to replay it.
        static_assert(std::is_nothrow_copy_constructible_v<DeferredCommand>);
        auto& events = actor.checkpoint.pending;
        try {
            if (events.size() == events.capacity()) events.reserve(std::max(events.size() + 1, events.capacity() * 2));
        } catch (const std::bad_alloc&) { return reject(); }
        if (!schedule(id, actor, delay)) return false;
        events.push_back(c); ++pending;
        if (boundary) acceptSelection(actor, selection);
        return true;
    }
    bool reject() { ++rejected; return false; }
    void run(std::stop_token stop) {
#ifdef _WIN32
        const bool priority = SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_BELOW_NORMAL) != 0;
#else
        const bool priority = false;
#endif
        std::unique_lock lock(mutex); lowPriority = priority;
        auto workerRetryAfter = Clock::time_point::min();
        while (!stop.stop_requested()) {
            if (due.empty()) { cv.wait(lock); continue; }
            const auto now = Clock::now();
            const auto deadline = std::max(due.begin()->first, workerRetryAfter);
            if (deadline > now) {
                cv.wait_until(lock, deadline); continue;
            }
            auto dueNode = due.extract(due.begin());
            const auto id = dueNode.mapped();
            auto found = actors.find(id); if (found == actors.end()) continue;
            auto& actor = found->second;
            actor.scheduled = false;
            if (actor.retryAfter > now) {
                requeue(actor, std::move(dueNode), actor.retryAfter);
                continue;
            }
            actor.inFlight = true; inFlight = 1;
            const auto jobGeneration = generation, jobIncarnation = actor.incarnation, revision = actor.revision;
            const auto projectionRevision = actor.projectionRevision, token = actor.token;
            const auto& saved = actor.checkpoint;
            Physiology candidate{saved.state, saved.observation, saved.active, saved.pauseDay};
            const auto count = std::min(saved.pending.size(), options.batchEvents);
            static_assert(std::is_nothrow_copy_assignable_v<DeferredCommand> && std::is_nothrow_move_assignable_v<DeferredCommand>);
            std::copy_n(saved.pending.begin(), count, batch.begin());
            const bool foldPause = count == saved.pending.size() && count < options.batchEvents && saved.pendingPause.has_value();
            if (foldPause) batch[count] = *saved.pendingPause;
            const auto consumed = count + static_cast<std::size_t>(foldPause);
            const auto committedSequence = saved.committedSequence + consumed;
            const auto profile = saved.admissionActive && committedSequence >= actor.selectionSequence ? actor.profile : nullptr;
            const auto nutrition = actor.includeNutrition;
            cv.notify_all();
            // A load hint may gate numerical work without holding the mutex.
            // Tests also use this to deterministically retain an in-flight prefix.
            cv.wait(lock, [&] { return stop.stop_requested() || !paused; });
            if (stop.stop_requested()) break;
            lock.unlock();
            const auto begin = Clock::now();
            std::unique_ptr<DeferredResult> prepared;
            bool success = true;
            try {
                for (const auto& command : std::span{batch}.first(consumed)) apply(candidate, command);
                if (candidate.active && profile) {
                    prepared = std::make_unique<DeferredResult>();
                    prepared->id = id; prepared->incarnation = jobIncarnation;
                    prepared->revision = revision + 1; prepared->token = token;
                    prepared->profile = profile;
                    prepared->morphs = evaluate(candidate.state, *profile->projection, nutrition);
                }
            } catch (...) { success = false; }
            const auto elapsed = std::chrono::duration<double, std::milli>(Clock::now() - begin).count();
            lock.lock(); inFlight = 0; computeMilliseconds += elapsed; ++jobs;
            found = actors.find(id);
            if (jobGeneration != generation || found == actors.end() || found->second.incarnation != jobIncarnation || found->second.revision != revision) { ++stale; cv.notify_all(); continue; }
            auto& current = found->second; current.inFlight = false;
            // Selection may have changed while calculating. Always fold the
            // history in order, but only publish through the latest cutoff.
            const bool publish = prepared && current.checkpoint.admissionActive &&
                committedSequence >= current.selectionSequence && current.projectionRevision == projectionRevision;
            if (success && publish && !current.ready) {
                // This is the last allocation before committing the prefix.
                try { current.readyPosition = ready.push(id, current.service); }
                catch (const std::bad_alloc&) { success = false; }
            }
            if (!success) {
                ++workerFailures;
                // Keep both the commands and the extracted schedule node. A
                // common gate also throttles failures across many due actors.
                workerRetryAfter = Clock::now() + std::chrono::milliseconds{100};
                current.retryAfter = workerRetryAfter;
                requeue(current, std::move(dueNode), current.retryAfter);
                cv.notify_all(); continue;
            }
            current.retryAfter = Clock::time_point::min();
            current.checkpoint.state = candidate.state; current.checkpoint.observation = candidate.observation;
            current.checkpoint.active = candidate.active; current.checkpoint.pauseDay = candidate.pauseDay;
            current.checkpoint.committedSequence = committedSequence;
            current.checkpoint.pending.erase(current.checkpoint.pending.begin(), current.checkpoint.pending.begin() + static_cast<std::ptrdiff_t>(count));
            if (foldPause) current.checkpoint.pendingPause.reset();
            pending -= consumed; commands += consumed; ++current.revision;
            if (publish) {
                current.result = std::move(prepared);
                current.ready = true;
            }
            if (!current.checkpoint.pending.empty() || current.checkpoint.pendingPause || current.projectionRevision != projectionRevision)
                requeue(current, std::move(dueNode), Clock::now());
            cv.notify_all();
        }
        inFlight = 0; cv.notify_all();
    }
    DeferredOptions options;
    mutable std::mutex mutex;
    std::condition_variable cv;
    std::unordered_map<ActorId, Record> actors;
    Due due;
    ServiceOrder<ActorId> ready;
    std::vector<DeferredCommand> batch; // reserved before the worker starts, owned by that worker
    std::size_t pending{}, inFlight{};
    std::uint64_t generation{}, incarnation{}, commands{}, jobs{}, rejected{}, stale{}, workerFailures{};
    bool paused{}, lowPriority{};
    double computeMilliseconds{};
    std::jthread worker; // destroyed FIRST: joins before mutex/cv/registry lifetime ends
};

Deferred::Deferred(DeferredOptions options) : impl_(std::make_unique<Impl>(options)) {}
Deferred::~Deferred() = default;
bool Deferred::addActor(ActorId id, const State& stateValue, bool active, std::uint32_t baseId) {
    if (!id || !valid(stateValue)) return false;
    std::scoped_lock lock(impl_->mutex);
    if (impl_->actors.contains(id)) return impl_->reject();
    if (!impl_->options.reservePlayer || id != playerActorId) {
        const auto ordinary = impl_->chargedActors();
        if (ordinary >= impl_->options.maxActors || (ordinary + impl_->pending + 1) * chargedBytes >
            payloadBudget - impl_->actorSlots() * 3 * chargedBytes) return impl_->reject();
    }
    Impl::Record record; record.checkpoint.id = id; record.checkpoint.baseId = baseId; record.checkpoint.state = stateValue;
    record.checkpoint.active = active; record.checkpoint.admissionActive = active; record.checkpoint.pauseDay = stateValue.day;
    record.incarnation = impl_->incarnation + 1;
    try { impl_->actors.emplace(id, std::move(record)); }
    catch (const std::bad_alloc&) { return impl_->reject(); }
    ++impl_->incarnation; return true;
}
bool Deferred::enqueue(ActorId id, const DeferredCommand& command, std::chrono::milliseconds delay) {
    if (!control(command)) {
        const ActorCommand entry{id, command};
        return enqueueBatch(std::span<const ActorCommand>{&entry, 1}, delay);
    }
    // Preserve the existing single-command control contract. Batch action
    // receipts cannot change selection; the named selection APIs remain preferred.
    if (!commandValid(command)) return false;
    std::scoped_lock lock(impl_->mutex); const auto found = impl_->actors.find(id);
    return found != impl_->actors.end() && impl_->admit(id, found->second, command, delay);
}
bool Deferred::enqueueMovement(ActorId id, const DeferredCommand& command, std::chrono::milliseconds delay) {
    if (command.kind != CommandKind::activity || command.units <= 0 || !commandValid(command)) return false;
    std::scoped_lock lock(impl_->mutex);
    const auto found = impl_->actors.find(id);
    return found != impl_->actors.end() && impl_->admit(id, found->second, command, delay, true);
}
bool Deferred::enqueueBatch(std::span<const ActorCommand> commands, std::chrono::milliseconds delay) try {
    if (commands.size() > impl_->options.maxEvents) return false;
    for (const auto& entry : commands)
        if (!entry.id || control(entry.command) || !commandValid(entry.command)) return false;
    std::scoped_lock lock(impl_->mutex);
    if (commands.empty()) return true;
    // Keep the common one-recipient path allocation-free beyond the existing
    // queue/schedule storage. Both public entry points share its admission rules.
    if (commands.size() == 1) {
        const auto& entry = commands.front();
        const auto found = impl_->actors.find(entry.id);
        return found != impl_->actors.end() && impl_->admit(entry.id, found->second, entry.command, delay);
    }
    const auto count = commands.size();
    const auto budget = impl_->ordinaryBudget();
    const auto limit = impl_->ordinaryEventLimit();
    if (impl_->pending > limit || count > limit - impl_->pending ||
        (impl_->chargedActors() + impl_->pending + count) * chargedBytes > budget) return impl_->reject();
    struct Projected {
        Impl::Record* record{};
        std::size_t added{};
        double day{};
    };
    std::unordered_map<ActorId, Projected> projected;
    projected.reserve(std::min(count, impl_->actors.size()));
    for (const auto& entry : commands) {
        auto found = projected.find(entry.id);
        if (found == projected.end()) {
            const auto actor = impl_->actors.find(entry.id);
            if (actor == impl_->actors.end()) return impl_->reject();
            auto& checkpoint = actor->second.checkpoint;
            if (!checkpoint.admissionActive || checkpoint.pendingPause) return impl_->reject();
            found = projected.emplace(entry.id, Projected{&actor->second, 0, tailDay(checkpoint)}).first;
        }
        auto& next = found->second;
        const auto& checkpoint = next.record->checkpoint;
        if (entry.command.day < next.day || checkpoint.pending.size() + next.added >= impl_->ordinaryActorLimit() ||
            checkpoint.pending.size() + next.added >= std::numeric_limits<std::uint64_t>::max() - checkpoint.committedSequence)
            return impl_->reject();
        ++next.added;
        next.day = entry.command.day;
    }
    // Allocate all storage before changing a checkpoint or due entry. Commands
    // contain only value fields; copies cannot fail once vector capacity exists.
    // Prepared multimap nodes transfer into the live schedule without allocation.
    static_assert(std::is_nothrow_copy_constructible_v<DeferredCommand>);
    Impl::Due preparedDue;
    const auto when = Clock::now() + std::max(delay, std::chrono::milliseconds{0});
    for (auto& [id, next] : projected) {
        auto& actor = *next.record;
        auto& events = actor.checkpoint.pending;
        const auto required = events.size() + next.added;
        if (required > events.capacity()) events.reserve(std::max(required, events.capacity() * 2));
        const auto deadline = std::max(actor.retryAfter, when);
        if (!actor.scheduled || actor.due->first > deadline) preparedDue.emplace(deadline, id);
    }
    for (const auto& entry : commands) projected.at(entry.id).record->checkpoint.pending.push_back(entry.command);
    impl_->pending += count;
    while (!preparedDue.empty()) {
        auto node = preparedDue.extract(preparedDue.begin());
        auto& actor = *projected.at(node.mapped()).record;
        if (actor.scheduled) impl_->due.erase(actor.due);
        actor.due = impl_->due.insert(std::move(node));
        actor.scheduled = true;
    }
    impl_->cv.notify_all();
    return true;
} catch (const std::bad_alloc&) {
    std::scoped_lock lock(impl_->mutex);
    return impl_->reject();
}
bool Deferred::setActive(ActorId id, bool active, DeferredCommand boundary, std::chrono::milliseconds delay) {
    boundary.kind = active ? CommandKind::resume : CommandKind::pause;
    if (!commandValid(boundary)) return false;
    std::scoped_lock lock(impl_->mutex); const auto found = impl_->actors.find(id);
    if (found == impl_->actors.end()) return false;
    if (found->second.checkpoint.admissionActive == active) return true;
    return impl_->admit(id, found->second, boundary, delay);
}
bool Deferred::setActiveBatch(std::span<const SelectionChange> changes, std::chrono::milliseconds delay) try {
    if (changes.size() > impl_->actorSlots()) return false;
    std::unordered_set<ActorId> ids;
    for (const auto& change : changes) {
        auto c = change.boundary; c.kind = change.active ? CommandKind::resume : CommandKind::pause;
        if (!ids.insert(change.id).second || !commandValid(c)) return false;
    }
    std::scoped_lock lock(impl_->mutex);
    auto projectedPending = impl_->pending;
    const auto ordinary = impl_->chargedActors();
    for (const auto& change : changes) {
        const auto found = impl_->actors.find(change.id); if (found == impl_->actors.end()) return impl_->reject();
        const auto& actor = found->second.checkpoint;
        if (actor.admissionActive == change.active) continue;
        if (actor.pendingPause || change.boundary.day < tailDay(actor) || actor.pending.size() >= impl_->options.maxEventsPerActor + 2 ||
            actor.pending.size() >= std::numeric_limits<std::uint64_t>::max() - actor.committedSequence) return impl_->reject();
        ++projectedPending;
        if (projectedPending > impl_->options.maxEvents + impl_->actorSlots() * 2 ||
            (ordinary + projectedPending) * chargedBytes > payloadBudget - impl_->actorSlots() * chargedBytes) return impl_->reject();
    }
    // Prepare every allocation before publishing any selection. A later actor's
    // vector or due-node allocation must not partially change this batch.
    static_assert(std::is_nothrow_copy_constructible_v<DeferredCommand>);
    Impl::Due preparedDue;
    const auto when = Clock::now() + std::max(delay, std::chrono::milliseconds{0});
    for (const auto& change : changes) {
        auto& actor = impl_->actors.at(change.id);
        if (actor.checkpoint.admissionActive == change.active) continue;
        auto& events = actor.checkpoint.pending;
        if (events.size() == events.capacity()) events.reserve(std::max(events.size() + 1, events.capacity() * 2));
        const auto deadline = std::max(actor.retryAfter, when);
        if (!actor.scheduled || actor.due->first > deadline) preparedDue.emplace(deadline, change.id);
    }
    for (const auto& change : changes) {
        auto& actor = impl_->actors.at(change.id); if (actor.checkpoint.admissionActive == change.active) continue;
        auto c = change.boundary; c.kind = change.active ? CommandKind::resume : CommandKind::pause;
        actor.checkpoint.pending.push_back(c); ++impl_->pending;
        impl_->acceptSelection(actor, change.active);
    }
    while (!preparedDue.empty()) {
        auto node = preparedDue.extract(preparedDue.begin());
        auto& actor = impl_->actors.at(node.mapped());
        if (actor.scheduled) impl_->due.erase(actor.due);
        actor.due = impl_->due.insert(std::move(node)); actor.scheduled = true;
    }
    impl_->cv.notify_all();
    return true;
} catch (const std::bad_alloc&) {
    std::scoped_lock lock(impl_->mutex);
    return impl_->reject();
}
bool Deferred::deferPause(ActorId id, DeferredCommand boundary, std::chrono::milliseconds delay) {
    boundary.kind = CommandKind::pause; if (!commandValid(boundary)) return false;
    std::scoped_lock lock(impl_->mutex); const auto found = impl_->actors.find(id); if (found == impl_->actors.end()) return false;
    auto& actor = found->second;
    if (!actor.checkpoint.admissionActive) return true;
    if (actor.checkpoint.pendingPause || boundary.day < tailDay(actor.checkpoint) ||
        actor.checkpoint.pending.size() >= std::numeric_limits<std::uint64_t>::max() - actor.checkpoint.committedSequence ||
        impl_->pending >= impl_->options.maxEvents + impl_->actorSlots() * 3 ||
        (impl_->chargedActors() + impl_->pending + 1) * chargedBytes > payloadBudget) return impl_->reject();
    if (!impl_->schedule(id, actor, delay)) return false;
    static_assert(std::is_nothrow_copy_constructible_v<DeferredCommand> && std::is_nothrow_copy_assignable_v<DeferredCommand>);
    actor.checkpoint.pendingPause = boundary; ++impl_->pending;
    impl_->acceptSelection(actor, false);
    return true;
}
bool Deferred::requestProjection(ActorId id, std::shared_ptr<const Profile> profile, bool includeNutrition,
    std::uint64_t token, std::chrono::milliseconds delay) {
    if (!profile || profile->morphs.size() > 512) return false;
    try {
        const auto plan = bindProjection(*profile);
        if (plan != profile->projection) {
            auto bound = std::make_shared<Profile>(*profile);
            bound->projection = plan;
            profile = std::move(bound);
        }
    } catch (...) { return false; }
    std::scoped_lock lock(impl_->mutex); const auto found = impl_->actors.find(id); if (found == impl_->actors.end()) return false;
    auto& actor = found->second;
    if (!impl_->schedule(id, actor, delay)) return false;
    if (actor.profile != profile || actor.includeNutrition != includeNutrition || actor.token != token) {
        actor.profile = std::move(profile); actor.includeNutrition = includeNutrition; actor.token = token; ++actor.projectionRevision;
        impl_->discardReady(actor);
    }
    return true;
}
std::optional<DeferredState> Deferred::state(ActorId id) const {
    std::scoped_lock lock(impl_->mutex); const auto found = impl_->actors.find(id); if (found == impl_->actors.end()) return {};
    const auto& actor = found->second;
    return DeferredState{actor.checkpoint.state, actor.checkpoint.baseId, actor.checkpoint.admissionActive, actor.incarnation, actor.revision,
        actor.checkpoint.pending.size() + static_cast<std::size_t>(actor.checkpoint.pendingPause.has_value()), tailDay(actor.checkpoint)};
}
bool Deferred::setServiceClass(ActorId id, ServiceClass service) {
    if (!validServiceClass(service)) return false;
    std::scoped_lock lock(impl_->mutex);
    const auto found = impl_->actors.find(id); if (found == impl_->actors.end()) return false;
    auto& actor = found->second;
    if (actor.ready) impl_->ready.reclassify(actor.readyPosition, actor.service, service);
    actor.service = service;
    return true;
}
std::vector<DeferredResult> Deferred::takeResults(std::size_t maximumChecks) {
    static_assert(std::is_nothrow_move_assignable_v<DeferredResult>);
    std::vector<DeferredResult> result;
    try { result.reserve(std::min(maximumChecks, impl_->actorSlots())); }
    catch (const std::bad_alloc&) { return result; }
    std::scoped_lock lock(impl_->mutex);
    for (std::size_t checked = 0; checked < maximumChecks && !impl_->ready.empty(); ++checked) {
        const auto next = *impl_->ready.front();
        const auto found = impl_->actors.find(next.id);
        if (found == impl_->actors.end() || !found->second.ready) {
            impl_->ready.erase(next.position, next.service);
            continue;
        }
        auto& actor = found->second;
        if (actor.result && actor.result->token == actor.token && actor.checkpoint.admissionActive) {
            // Some standard libraries allocate even for an empty map.
            // Prepare the destination before taking ownership of the result.
            try { result.emplace_back(); }
            catch (const std::bad_alloc&) { break; }
            result.back() = std::move(*actor.result);
            impl_->ready.serviced(next.service);
        }
        impl_->discardReady(actor);
    }
    return result;
}
bool Deferred::renewActor(ActorId id) {
    std::scoped_lock lock(impl_->mutex);
    const auto found = impl_->actors.find(id); if (found == impl_->actors.end()) return false;
    auto& actor = found->second;
    // Prepare the due time before invalidating the old incarnation. Its
    // in-flight copy will be discarded and admitted history keeps its order.
    const bool hasWork = !actor.checkpoint.pending.empty() || actor.checkpoint.pendingPause;
    if (hasWork && !impl_->schedule(id, actor, std::chrono::milliseconds{0})) return false;
    if (!hasWork && actor.scheduled) { impl_->due.erase(actor.due); actor.scheduled = false; }
    actor.incarnation = ++impl_->incarnation;
    actor.inFlight = false;
    actor.profile.reset(); actor.includeNutrition = false; actor.token = 0; ++actor.projectionRevision;
    impl_->discardReady(actor);
    impl_->cv.notify_all(); return true;
}
bool Deferred::removeActor(ActorId id) {
    std::scoped_lock lock(impl_->mutex); const auto found = impl_->actors.find(id); if (found == impl_->actors.end()) return false;
    if (found->second.scheduled) impl_->due.erase(found->second.due);
    impl_->pending -= found->second.checkpoint.pending.size() + static_cast<std::size_t>(found->second.checkpoint.pendingPause.has_value());
    impl_->discardReady(found->second);
    impl_->actors.erase(found); impl_->cv.notify_all(); return true;
}
DeferredCheckpoint Deferred::snapshot() const {
    DeferredCheckpoint checkpoint; std::scoped_lock lock(impl_->mutex); checkpoint.actors.reserve(impl_->actors.size());
    for (const auto& [id, actor] : impl_->actors) { (void)id; checkpoint.actors.push_back(actor.checkpoint); }
    std::sort(checkpoint.actors.begin(), checkpoint.actors.end(), [](const auto& a, const auto& b) { return a.id < b.id; });
    return checkpoint;
}
bool Deferred::restore(const DeferredCheckpoint& checkpoint) try {
    if (!checkpointValid(checkpoint, impl_->options.reservePlayer) || checkpoint.actors.size() > impl_->actorSlots()) return false;
    std::unordered_map<ActorId, Impl::Record> candidate;
    std::size_t pending{};
    for (const auto& saved : checkpoint.actors) {
        if (saved.pending.size() > impl_->options.maxEventsPerActor + 2) return false;
        Impl::Record actor;
        actor.checkpoint = saved;
        actor.selectionSequence = saved.committedSequence;
        if (saved.pendingPause) {
            actor.selectionSequence += saved.pending.size() + 1;
        } else {
            const auto last = std::find_if(saved.pending.rbegin(), saved.pending.rend(), control);
            if (last != saved.pending.rend())
                actor.selectionSequence += static_cast<std::uint64_t>(last.base() - saved.pending.begin());
        }
        candidate.emplace(saved.id, std::move(actor));
        pending += saved.pending.size() + static_cast<std::size_t>(saved.pendingPause.has_value());
    }
    const auto ordinary = candidate.size() - static_cast<std::size_t>(impl_->options.reservePlayer && candidate.contains(playerActorId));
    if (ordinary > impl_->options.maxActors || pending > impl_->options.maxEvents + impl_->actorSlots() * 3) return false;
    // Build the complete replacement schedule before replacing the old session.
    // Map iterators remain valid across swap, so each candidate already owns its
    // final due iterator without allocating inside the authoritative commit.
    Impl::Due preparedDue;
    const auto when = Clock::now();
    for (auto& [id, actor] : candidate) {
        if (actor.checkpoint.pending.empty() && !actor.checkpoint.pendingPause) continue;
        actor.due = preparedDue.emplace(when, id); actor.scheduled = true;
    }
    std::scoped_lock lock(impl_->mutex);
    for (auto& [id, actor] : candidate) { (void)id; actor.incarnation = ++impl_->incarnation; }
    ++impl_->generation; impl_->ready.clear();
    impl_->actors.swap(candidate); impl_->due.swap(preparedDue); impl_->pending = pending;
    impl_->cv.notify_all(); return true;
} catch (const std::bad_alloc&) {
    std::scoped_lock lock(impl_->mutex);
    return impl_->reject();
}
void Deferred::clear() { std::scoped_lock lock(impl_->mutex); ++impl_->generation; impl_->actors.clear(); impl_->due.clear(); impl_->ready.clear(); impl_->pending = 0; impl_->cv.notify_all(); }
DeferredStats Deferred::stats() const {
    std::scoped_lock lock(impl_->mutex);
    return {impl_->actors.size(), impl_->pending, impl_->due.size(), impl_->ready.size(), impl_->inFlight,
        impl_->commands, impl_->jobs, impl_->rejected, impl_->stale, impl_->lowPriority, impl_->computeMilliseconds,
        impl_->workerFailures};
}
void Deferred::setCalculationPaused(bool paused) { std::scoped_lock lock(impl_->mutex); impl_->paused = paused; impl_->cv.notify_all(); }
bool Deferred::waitIdle(std::chrono::milliseconds timeout) {
    std::unique_lock lock(impl_->mutex);
    return impl_->cv.wait_for(lock, timeout, [&] { return impl_->pending == 0 && impl_->due.empty() && impl_->inFlight == 0; });
}
std::vector<std::uint8_t> encodeDeferred(const DeferredCheckpoint& checkpoint) {
    if (!checkpointValid(checkpoint, true)) throw std::invalid_argument("invalid deferred checkpoint");
    Json actors = Json::array();
    for (const auto& actor : checkpoint.actors) {
        Json pending = Json::array(); for (const auto& command : actor.pending) pending.push_back(commandJson(command));
        actors.push_back(Json::array({actor.id, actor.baseId, stateHex(actor.state), actor.observation ? sampleJson(*actor.observation) : Json{},
            actor.active, actor.admissionActive, actor.pauseDay, actor.committedSequence, std::move(pending),
            actor.pendingPause ? commandJson(*actor.pendingPause) : Json{}}));
    }
    const auto payload = Json{{"actors", std::move(actors)}}.dump();
    if (payload.size() > maxBytes - 16) throw std::invalid_argument("deferred checkpoint exceeds 32 MiB");
    std::vector<std::uint8_t> bytes{'L', 'P', 'D', 'F'}; append32(bytes, 2); append32(bytes, static_cast<std::uint32_t>(payload.size()));
    bytes.insert(bytes.end(), payload.begin(), payload.end()); append32(bytes, checksum(bytes)); return bytes;
}
bool decodeDeferred(std::span<const std::uint8_t> bytes, DeferredCheckpoint& checkpoint) noexcept {
    try {
        if (bytes.size() < 16 || bytes.size() > maxBytes || bytes[0] != 'L' || bytes[1] != 'P' || bytes[2] != 'D' || bytes[3] != 'F' ||
            (read32(bytes, 4) != 1 && read32(bytes, 4) != 2) || read32(bytes, 8) != bytes.size() - 16 || read32(bytes, bytes.size() - 4) != checksum(bytes.first(bytes.size() - 4))) return false;
        const bool legacy = read32(bytes, 4) == 1;
        const auto slots = maxOrdinaryActors + static_cast<std::size_t>(!legacy);
        const auto data = Json::parse(bytes.begin() + 12, bytes.end() - 4,
            [](int depth, Json::parse_event_t, Json&) {
                if (depth > 32) throw std::invalid_argument("deferred JSON nesting exceeds limit");
                return true;
            });
        if (!data.is_object() || data.size() != 1 || !data.contains("actors") || !data["actors"].is_array() || data["actors"].size() > slots) return false;
        DeferredCheckpoint candidate;
        std::size_t total{};
        for (const auto& j : data["actors"]) {
            if (!j.is_array() || j.size() != (legacy ? 9 : 10) || !j[4].is_boolean() || !j[5].is_boolean() || !j[7].is_number_unsigned() ||
                !j[8].is_array() || j[8].size() > 1026) return false;
            total += j[8].size(); if (total > maxEvents + slots * 3) return false;
            ActorCheckpoint actor; actor.id = unsignedSmall(j[0], std::numeric_limits<std::uint32_t>::max());
            actor.baseId = unsignedSmall(j[1], std::numeric_limits<std::uint32_t>::max()); actor.state = stateFrom(j[2]);
            if (!j[3].is_null()) actor.observation = sampleFrom(j[3]); actor.active = j[4].get<bool>(); actor.admissionActive = j[5].get<bool>();
            actor.pauseDay = j[6].get<double>(); actor.committedSequence = j[7].get<std::uint64_t>();
            for (const auto& c : j[8]) actor.pending.push_back(commandFrom(c));
            if (!legacy && !j[9].is_null()) { actor.pendingPause = commandFrom(j[9]); ++total; if (total > maxEvents + slots * 3) return false; }
            candidate.actors.push_back(std::move(actor));
        }
        if (!checkpointValid(candidate, !legacy)) return false; checkpoint = std::move(candidate); return true;
    } catch (...) { return false; }
}
} // namespace lp
