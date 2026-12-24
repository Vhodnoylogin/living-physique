#include "living_physique/Deferred.hpp"
#include "living_physique/MovementAdmission.hpp"
#include <nlohmann/json.hpp>
#include <algorithm>
#include <chrono>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <limits>
#include <set>
#include <stdexcept>
#include <thread>
#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <Windows.h>
#include <Psapi.h>
#endif

namespace {
using namespace std::chrono_literals;
using Clock = std::chrono::steady_clock;
using Json = nlohmann::json;
void check(bool value, const char* message) { if (!value) throw std::runtime_error(message); }
void same(const lp::State& a, const lp::State& b) { check(lp::encode(a) == lp::encode(b), "state differs from sequential core (bit exact)"); }
lp::DeferredCommand command(double day, lp::CommandKind kind = lp::CommandKind::activity) {
    lp::DeferredCommand c; c.kind = kind; c.day = day; c.units = kind == lp::CommandKind::food ? 2.0 : 0.6;
    c.activity.weights = {1, 0.8, 0.7, 0.6, 0.9, 1}; c.activity.scale = 0.7; c.activity.energyPerUnit = 0.04;
    c.nutrition.mode = lp::NutritionMode::standalone;
    return c;
}
// Reference is the previous synchronous adapter's sequence of public Core calls;
// it deliberately does not call Deferred's command interpreter.
void reference(lp::State& state, std::optional<lp::SurvivalSample>& held, const lp::DeferredCommand& c) {
    auto next = c.kind == lp::CommandKind::activity ? lp::trainActivity(state, c.day, c.units, c.activity, c.rules)
        : lp::advance(state, c.day, c.rules);
    next.nutrition = lp::advanceNutrition(state.nutrition, c.day, c.nutrition, held.value_or(c.sample));
    held = c.sample;
    if (c.kind == lp::CommandKind::activity) next.nutrition = lp::expendNutrition(next.nutrition, c.day,
        c.units * c.activity.energyPerUnit, c.nutrition, c.sample);
    if (c.kind == lp::CommandKind::food) next.nutrition = lp::feedNutrition(next.nutrition, c.day, c.units, c.nutrition, c.sample);
    state = next;
}
template<class Predicate> void eventually(Predicate predicate) {
    const auto limit = Clock::now() + 5s;
    while (!predicate()) { check(Clock::now() < limit, "worker deadline exceeded"); std::this_thread::sleep_for(1ms); }
}
std::shared_ptr<const lp::Profile> profile() {
    lp::MorphRule a; a.name = "Muscle"; a.above = {1, .2, .3, .1, .2, .5}; a.below = {-1, -.1, -.2, -.3, -.4, -.5}; a.nutritionAbove = -.3;
    return std::make_shared<const lp::Profile>(lp::Profile{"test", "Test", true, {a}});
}
void exactSequentialAndProfiles(const lp::Configuration& config) {
    for (const auto& id : {"himbo", "cbbe", "3ba", "bhunp"}) {
        lp::Deferred queue; check(queue.addActor(20, lp::initialState(0), true, 7), "register failed");
        auto expected = lp::initialState(0); std::optional<lp::SurvivalSample> held;
        for (unsigned i = 0; i < 300; ++i) {
            auto c = command(i * .17, i % 7 == 0 ? lp::CommandKind::food : lp::CommandKind::activity);
            c.rules.gain.fill(i < 90 ? .12 : .21); c.rules.decay.fill(i < 160 ? .035 : .067);
            c.nutrition.mode = i < 150 ? lp::NutritionMode::standalone : lp::NutritionMode::automatic;
            c.sample = {i >= 180, i >= 180, (i % 6) * .18, .08, true};
            check(queue.enqueue(20, c, 0ms), "admission failed"); reference(expected, held, c);
        }
        const auto body = std::make_shared<const lp::Profile>(config.profiles.at(id));
        check(queue.requestProjection(20, body, true, 44, 0ms), "projection failed");
        check(queue.waitIdle(10s), "exact worker timeout"); same(queue.state(20)->state, expected);
        const auto results = queue.takeResults(8); check(results.size() == 1, "result coalescing failed");
        check(results[0].morphs == lp::evaluate(expected, *body, true), "actual body projection mismatch");
        check(results[0].token == 44 && results[0].id == 20, "result identity mismatch");
        check(queue.state(20)->baseId == 7, "base identity not retained");
    }
}
void inflightSaveAndLoad() {
    lp::Deferred queue({.calculationPaused = true}); check(queue.addActor(20, lp::initialState(0)), "register failed");
    const auto first = command(.5), second = command(1.5, lp::CommandKind::food);
    check(queue.enqueue(20, first, 0ms), "enqueue failed"); eventually([&] { return queue.stats().inFlight == 1; });
    check(queue.enqueue(20, second, 0ms), "append after prefix failed");
    const auto before = queue.snapshot(); check(before.actors[0].pending.size() == 2 && before.actors[0].committedSequence == 0, "in-flight prefix omitted from snapshot");
    const auto bytes = lp::encodeDeferred(before); lp::DeferredCheckpoint restored;
    check(lp::decodeDeferred(bytes, restored), "checkpoint roundtrip failed");
    check(lp::encodeDeferred(restored) == bytes, "checkpoint changed on roundtrip");
    check(queue.restore(restored), "restore failed");
    auto p = profile(); check(queue.requestProjection(20, p, true, 10, 0ms), "projection failed");
    queue.setCalculationPaused(false); check(queue.waitIdle(10s), "restore worker timeout");
    auto expected = lp::initialState(0); std::optional<lp::SurvivalSample> held; reference(expected, held, first); reference(expected, held, second);
    same(queue.state(20)->state, expected); check(queue.snapshot().actors[0].committedSequence == 2, "prefix replayed twice");
    check(queue.stats().stale >= 1, "old session result not rejected");
    check(queue.takeResults(1).at(0).token == 10, "restored projection wrong token");
    auto bad = bytes; bad[bad.size() / 2] ^= 1; auto retained = restored;
    check(!lp::decodeDeferred(bad, restored), "checksum corruption accepted");
    check(lp::encodeDeferred(restored) == lp::encodeDeferred(retained), "decode failure mutated destination");
    check(!lp::decodeDeferred(std::span<const std::uint8_t>(bytes).first(bytes.size() - 1), restored), "truncation accepted");
    retained.actors.push_back(retained.actors[0]); check(!queue.restore(retained), "duplicate actor accepted"); same(queue.state(20)->state, expected);
}
void sessionTransitionsAndRetirement() {
    lp::Deferred queue({.calculationPaused = true}); check(queue.addActor(20, lp::initialState(0), true, 7), "register A failed");
    const auto a = command(2); check(queue.enqueue(20, a, 0ms), "A enqueue failed");
    eventually([&] { return queue.stats().inFlight == 1; }); const auto saveA = queue.snapshot();
    queue.clear(); check(queue.addActor(20, lp::initialState(40), true, 9), "register B failed"); const auto saveB = queue.snapshot();
    queue.setCalculationPaused(false); check(queue.waitIdle(10s), "B timeout"); same(queue.state(20)->state, lp::initialState(40));
    check(queue.restore(saveA) && queue.waitIdle(10s), "A restore failed");
    auto expectedA = lp::initialState(0); std::optional<lp::SurvivalSample> held; reference(expectedA, held, a); same(queue.state(20)->state, expectedA);
    check(queue.restore(saveB) && queue.waitIdle(10s), "B restore failed"); same(queue.state(20)->state, lp::initialState(40));
    queue.setCalculationPaused(true); const auto renewedCommand = command(41);
    check(queue.enqueue(20, renewedCommand, 0ms), "renew enqueue failed"); eventually([&] { return queue.stats().inFlight == 1; });
    const auto beforeRenew = lp::encodeDeferred(queue.snapshot()); const auto oldIncarnation = queue.state(20)->incarnation;
    const auto staleBeforeRenew = queue.stats().stale;
    check(queue.renewActor(20), "renew failed");
    check(queue.state(20)->incarnation != oldIncarnation && lp::encodeDeferred(queue.snapshot()) == beforeRenew, "renew lost checkpoint or admitted prefix");
    check(queue.requestProjection(20, profile(), true, 55, 0ms), "renew profile request failed");
    queue.setCalculationPaused(false); check(queue.waitIdle(10s), "renew timeout");
    auto renewedExpected = lp::initialState(40); std::optional<lp::SurvivalSample> renewedHeld;
    reference(renewedExpected, renewedHeld, renewedCommand); same(queue.state(20)->state, renewedExpected);
    check(queue.snapshot().actors[0].committedSequence == 1 && queue.stats().stale > staleBeforeRenew, "renew prefix duplicated or old job committed");
    check(queue.takeResults(1).at(0).token == 55, "renew published stale projection");
    queue.setCalculationPaused(true); check(queue.enqueue(20, command(42), 0ms), "retire enqueue failed"); eventually([&] { return queue.stats().inFlight == 1; });
    const auto incarnation = queue.state(20)->incarnation; check(queue.removeActor(20), "retire failed");
    check(queue.addActor(20, lp::initialState(5), true, 10), "reuse registration failed");
    queue.setCalculationPaused(false); check(queue.waitIdle(10s), "retire timeout"); same(queue.state(20)->state, lp::initialState(5));
    check(queue.state(20)->incarnation != incarnation && queue.state(20)->baseId == 10, "reused identity inherited incarnation");
}
void projectionInvalidationAndPause() {
    lp::Deferred queue({.calculationPaused = true}); queue.addActor(20, lp::initialState(0));
    const auto c = command(.5); queue.enqueue(20, c, 0ms); eventually([&] { return queue.stats().inFlight == 1; });
    auto p = profile(); queue.requestProjection(20, p, false, 100, 0ms); queue.requestProjection(20, p, true, 101, 0ms);
    queue.setCalculationPaused(false); check(queue.waitIdle(10s), "projection replacement timeout");
    auto result = queue.takeResults(1); check(result.size() == 1 && result[0].token == 101, "old profile/config published");
    auto expected = queue.state(20)->state; const auto beforeReserve = expected.nutrition.reserve;
    auto pause = command(.5, lp::CommandKind::advance); check(queue.setActive(20, false, pause, 0ms), "pause rejected");
    check(!queue.enqueue(20, command(10), 0ms), "inactive activity admitted");
    auto resume = command(100.5, lp::CommandKind::advance); check(queue.setActive(20, true, resume, 0ms), "resume rejected");
    check(queue.waitIdle(10s), "pause/resume timeout");
    expected.day += 100; expected.quotaDay = 100; expected.nutrition.day += 100;
    for (auto& region : expected.regions) region.lastActiveDay += 100;
    same(queue.state(20)->state, expected); check(queue.state(20)->state.nutrition.reserve == beforeReserve, "disabled interval charged nutrition");
    const auto saved = queue.snapshot(); check(saved.actors[0].active && saved.actors[0].admissionActive, "selection persistence wrong");
}
void durableSelectionAndAtomicBatch() {
    lp::Deferred queue({.maxActors = 2, .maxEvents = 3, .maxEventsPerActor = 2, .batchEvents = 1, .calculationPaused = true});
    check(queue.addActor(20, lp::initialState(0)) && queue.addActor(21, lp::initialState(0)), "selection register failed");
    check(queue.enqueue(20, command(1), 0ms) && queue.enqueue(20, command(2), 0ms), "selection event admit failed");
    check(queue.setActive(20, false, command(3), 0ms) && queue.setActive(20, true, command(4), 0ms), "normal control reserve failed");
    const auto before = lp::encodeDeferred(queue.snapshot());
    const std::array<lp::SelectionChange, 2> changes{{{21, false, command(5)}, {20, false, command(5)}}};
    check(!queue.setActiveBatch(changes, 0ms), "partially full batch accepted");
    check(lp::encodeDeferred(queue.snapshot()) == before && queue.state(21)->active, "failed batch partly changed selection");
    check(queue.deferPause(20, command(5), 0ms), "emergency cutoff not retained");
    check(!queue.setActive(20, true, command(6), 0ms), "opposite transition bypassed emergency cutoff");
    check(!queue.enqueue(20, command(6), 0ms), "activity admitted beyond durable cutoff");
    const auto checkpoint = queue.snapshot(); check(checkpoint.actors[0].pendingPause && checkpoint.actors[0].pendingPause->day == 5, "durable cutoff absent from checkpoint");
    check(!queue.state(20)->active && queue.state(20)->tailDay == 5, "tail timestamp/selection excludes durable cutoff");
    const auto beforeRenew = lp::encodeDeferred(checkpoint);
    check(queue.renewActor(20) && lp::encodeDeferred(queue.snapshot()) == beforeRenew, "renew lost durable emergency cutoff");
    lp::DeferredCheckpoint restored; check(lp::decodeDeferred(lp::encodeDeferred(checkpoint), restored), "durable cutoff codec failed");
    check(queue.restore(restored), "durable cutoff restore failed");
    queue.setCalculationPaused(false); check(queue.waitIdle(10s), "durable cutoff drain timeout");
    const auto final = queue.snapshot(); check(!queue.state(20)->active && queue.state(20)->state.day == 5 && !final.actors[0].pendingPause, "durable cutoff not folded exactly");
    check(final.actors[0].committedSequence == 5, "durable cutoff duplicated/lost");
    const auto reserve = queue.state(20)->state.nutrition.reserve;
    check(queue.setActiveBatch(std::array<lp::SelectionChange, 2>{{{20, true, command(9)}, {21, false, command(9)}}}, 0ms), "drained atomic batch failed");
    check(queue.waitIdle(10s), "drained batch timeout");
    check(queue.state(20)->active && !queue.state(21)->active && queue.state(20)->state.nutrition.reserve == reserve, "atomic batch pause/resume state wrong");
}
void atomicOrdinaryAdmission() {
    lp::Deferred queue({.maxActors = 2, .maxEvents = 8, .maxEventsPerActor = 2, .batchEvents = 1, .calculationPaused = true});
    check(queue.addActor(20, lp::initialState(0)) && queue.addActor(21, lp::initialState(0)), "action batch register failed");
    const auto first = command(1), second = command(2), hit = command(3), block = command(3);
    check(queue.enqueue(21, first, 0ms) && queue.enqueue(21, second, 0ms), "fill target queue failed");
    eventually([&] { return queue.stats().inFlight == 1; });
    const std::array<lp::ActorCommand, 2> receipt{{{20, hit}, {21, block}}};
    const auto before = lp::encodeDeferred(queue.snapshot());
    const auto scheduled = queue.stats().scheduled;
    check(!queue.enqueueBatch(receipt, 0ms), "full second recipient accepted batch");
    check(lp::encodeDeferred(queue.snapshot()) == before && queue.state(20)->pending == 0,
        "refused batch partially trained first recipient");
    check(queue.stats().scheduled == scheduled, "refused batch changed scheduling");
    queue.setCalculationPaused(false); check(queue.waitIdle(10s), "pre-retry drain failed");
    check(queue.enqueueBatch(receipt, 0ms) && queue.waitIdle(10s), "same receipt retry failed");
    auto expectedAttack = lp::initialState(0), expectedBlock = lp::initialState(0);
    std::optional<lp::SurvivalSample> attackerHeld, blockerHeld;
    reference(expectedAttack, attackerHeld, hit);
    reference(expectedBlock, blockerHeld, first); reference(expectedBlock, blockerHeld, second); reference(expectedBlock, blockerHeld, block);
    same(queue.state(20)->state, expectedAttack); same(queue.state(21)->state, expectedBlock);
    const auto finished = queue.snapshot();
    check(finished.actors[0].committedSequence == 1 && finished.actors[1].committedSequence == 3 && queue.stats().commands == 4,
        "retried receipt duplicated or lost an action");

    lp::Deferred repeated({.maxActors = 2, .maxEvents = 6, .maxEventsPerActor = 3, .calculationPaused = true});
    check(repeated.addActor(20, lp::initialState(0)) && repeated.addActor(21, lp::initialState(0)), "repeated batch register failed");
    const auto empty = lp::encodeDeferred(repeated.snapshot());
    const std::array<lp::ActorCommand, 3> unordered{{{20, command(2)}, {21, command(1)}, {20, command(1)}}};
    check(!repeated.enqueueBatch(unordered, 0ms) && lp::encodeDeferred(repeated.snapshot()) == empty,
        "same-actor batch ignored chronological order");
    const std::array<lp::ActorCommand, 3> ordered{{{20, command(1)}, {21, command(1)}, {20, command(2)}}};
    check(repeated.enqueueBatch(ordered, 0ms), "ordered repeated-actor batch rejected");
    const auto retained = lp::encodeDeferred(repeated.snapshot());
    const auto unchanged = [&] { check(lp::encodeDeferred(repeated.snapshot()) == retained, "failed action batch changed checkpoint"); };
    check(!repeated.enqueueBatch(std::array<lp::ActorCommand, 2>{{{20, command(3)}, {20, command(4)}}}, 0ms), "repeated actor exceeded per-actor limit"); unchanged();
    check(!repeated.enqueueBatch(std::array<lp::ActorCommand, 2>{{{21, command(2)}, {99, command(2)}}}, 0ms), "unknown recipient accepted"); unchanged();
    check(!repeated.enqueueBatch(std::array<lp::ActorCommand, 2>{{{21, command(2)}, {20, command(1)}}}, 0ms), "older second recipient accepted"); unchanged();
    auto invalid = command(3); invalid.units = std::numeric_limits<double>::infinity();
    check(!repeated.enqueueBatch(std::array<lp::ActorCommand, 2>{{{21, command(2)}, {20, invalid}}}, 0ms), "nonfinite batch action accepted"); unchanged();
    check(!repeated.enqueueBatch(std::array<lp::ActorCommand, 2>{{{21, command(2)}, {20, command(3, lp::CommandKind::pause)}}}, 0ms), "action batch admitted selection control"); unchanged();
    check(repeated.enqueueBatch({}, 0ms), "empty action batch must be a no-op"); unchanged();
    repeated.setCalculationPaused(false); check(repeated.waitIdle(10s), "repeated batch drain failed");
    auto repeatedExpected = lp::initialState(0); std::optional<lp::SurvivalSample> repeatedHeld;
    reference(repeatedExpected, repeatedHeld, ordered[0].command); reference(repeatedExpected, repeatedHeld, ordered[2].command);
    same(repeated.state(20)->state, repeatedExpected);

    lp::Deferred global({.maxActors = 2, .maxEvents = 3, .maxEventsPerActor = 3, .calculationPaused = true});
    check(global.addActor(20, lp::initialState(0)) && global.addActor(21, lp::initialState(0)), "global batch register failed");
    check(global.enqueueBatch(std::array<lp::ActorCommand, 2>{{{20, command(1)}, {21, command(1)}}}, 0ms), "initial global batch failed");
    const auto globalBefore = lp::encodeDeferred(global.snapshot());
    check(!global.enqueueBatch(std::array<lp::ActorCommand, 2>{{{20, command(2)}, {21, command(2)}}}, 0ms) &&
        lp::encodeDeferred(global.snapshot()) == globalBefore, "global batch capacity was not atomic");

    // Sequence capacity is checked against the whole same-actor prefix, not
    // separately against the unchanged original checkpoint for each entry.
    lp::Deferred sequences({.maxActors = 2, .calculationPaused = true});
    lp::DeferredCheckpoint sequenceCheckpoint;
    for (const auto id : {20u, 21u}) {
        lp::ActorCheckpoint actor; actor.id = id; actor.state = lp::initialState(0);
        actor.committedSequence = std::numeric_limits<std::uint64_t>::max() - 1;
        sequenceCheckpoint.actors.push_back(actor);
    }
    check(sequences.restore(sequenceCheckpoint), "sequence boundary restore failed");
    const auto sequenceBefore = lp::encodeDeferred(sequences.snapshot());
    check(!sequences.enqueueBatch(std::array<lp::ActorCommand, 3>{{{20, command(1)}, {21, command(1)}, {20, command(2)}}}, 0ms) &&
        lp::encodeDeferred(sequences.snapshot()) == sequenceBefore, "batch overflowed sequence or partially admitted");
    check(sequences.enqueueBatch(std::array<lp::ActorCommand, 2>{{{20, command(1)}, {21, command(1)}}}, 0ms), "last available sequence slots rejected");
    sequences.setCalculationPaused(false); check(sequences.waitIdle(10s), "last sequence slots failed to drain");
    for (const auto& actor : sequences.snapshot().actors)
        check(actor.committedSequence == std::numeric_limits<std::uint64_t>::max(), "last sequence slot lost");

    // At 4096 actors the byte reserve binds before maxEvents. Retain exactly one
    // normal charged slot, then reject a two-recipient receipt without mutation.
    lp::Deferred bytes({.calculationPaused = true});
    lp::DeferredCheckpoint crowded;
    for (std::uint32_t id = 1; id <= 4096; ++id) {
        lp::ActorCheckpoint actor; actor.id = id; actor.state = lp::initialState(0);
        actor.pending.assign(id <= 3071 ? 4 : 3, command(1));
        crowded.actors.push_back(std::move(actor));
    }
    check(bytes.restore(crowded), "byte-pressure restore failed");
    const auto byteBefore = lp::encodeDeferred(bytes.snapshot());
    check(bytes.stats().pending == 15359, "byte-pressure fixture count wrong");
    check(!bytes.enqueueBatch(std::array<lp::ActorCommand, 2>{{{1, command(2)}, {2, command(2)}}}, 0ms) &&
        lp::encodeDeferred(bytes.snapshot()) == byteBefore, "byte reserve did not reject complete receipt");
    check(bytes.enqueue(1, command(2), 0ms), "last normal byte slot rejected");
}
void boundsAndControlReserve() {
    lp::Deferred queue({.maxActors = 2, .maxEvents = 3, .maxEventsPerActor = 2, .batchEvents = 1, .calculationPaused = true});
    check(queue.addActor(20, lp::initialState(0)) && queue.addActor(21, lp::initialState(0)), "bounded registration failed");
    check(!queue.addActor(22, lp::initialState(0)), "actor bound ignored");
    check(queue.enqueue(20, command(1), 0ms) && queue.enqueue(20, command(2), 0ms), "within bound failed");
    const auto snapshot = lp::encodeDeferred(queue.snapshot()); check(!queue.enqueue(20, command(3), 0ms), "peractor bound ignored");
    check(lp::encodeDeferred(queue.snapshot()) == snapshot, "rejected command mutated state");
    check(queue.enqueue(21, command(1), 0ms), "third normal event rejected"); check(!queue.enqueue(21, command(2), 0ms), "global bound ignored");
    for (const auto id : {20u, 21u}) { check(queue.setActive(id, false, command(3), 0ms), "reserved pause failed"); check(queue.setActive(id, true, command(4), 0ms), "reserved resume failed"); }
    check(!queue.setActive(20, false, command(5), 0ms), "peractor controls unbounded");
    auto invalid = command(4); invalid.day = std::numeric_limits<double>::quiet_NaN(); check(!queue.enqueue(21, invalid, 0ms), "NaN admitted");
    queue.setCalculationPaused(false); check(queue.waitIdle(10s), "pressure drain timed out"); check(queue.stats().pending == 0, "admitted commands lost");
    // Worst supported selection toggle: every tracked actor must retain an off/on
    // boundary even when ordinary admission has reached its byte-budget limit.
    constexpr lp::ActorId firstNPC = 0x1000, endNPC = firstNPC + lp::maxOrdinaryActors;
    lp::Deferred crowded({.calculationPaused = true});
    for (auto id = firstNPC; id < endNPC; ++id) check(crowded.addActor(id, lp::initialState(0)), "4096 NPC registrations failed");
    std::size_t accepted{};
    for (unsigned round = 1; round <= 4; ++round) for (auto id = firstNPC; id < endNPC; ++id)
        if (crowded.enqueue(id, command(round), 0ms)) ++accepted;
    check(accepted > 0 && crowded.stats().rejected > 0, "normal queue pressure not reached");
    for (auto id = firstNPC; id < endNPC; ++id) {
        check(crowded.setActive(id, false, command(5), 0ms), "4096 reserved pause failed");
        check(crowded.setActive(id, true, command(6), 0ms), "4096 reserved resume failed");
    }
    for (auto id = firstNPC; id < endNPC; ++id) check(crowded.deferPause(id, command(7), 0ms), "4096 emergency pause failed");
    const auto bytes = lp::encodeDeferred(crowded.snapshot()); check(bytes.size() < 32 * 1024 * 1024, "save byte cap exceeded");
    lp::DeferredCheckpoint restored; check(lp::decodeDeferred(bytes, restored), "full pressure checkpoint decode failed");
    for (const auto& actor : restored.actors) check(actor.pendingPause && actor.pendingPause->day == 7 && !actor.admissionActive, "emergency cutoff missing from full pressure save");
    crowded.setCalculationPaused(false); check(crowded.waitIdle(20s), "crowded queue drain timed out");
    check(crowded.stats().commands == accepted + 12288, "admitted crowded events lost");
    crowded.clear();

    // Start with an old, byte-saturated NPC-only save. A later player enable
    // registers immediately, even though its ordinary actions must wait.
    lp::Deferred expanded({.calculationPaused = true, .reservePlayer = true});
    check(expanded.restore(restored) && expanded.stats().pending == 27648, "Full old NPC-only journal did not restore");
    check(!expanded.addActor(endNPC, lp::initialState(7)), "An extra NPC consumed the player slot");
    check(expanded.addActor(lp::playerActorId, lp::initialState(7), true, 7), "The player slot was blocked by the old NPC budget");
    check(!expanded.addActor(lp::playerActorId, lp::initialState(7)) && !expanded.enqueue(lp::playerActorId, command(8), 0ms),
        "Player identity duplicated or its events bypassed shared pressure");
    const auto expandedBytes = lp::encodeDeferred(expanded.snapshot());
    lp::DeferredCheckpoint roundTrip;
    check(lp::decodeDeferred(expandedBytes, roundTrip) && roundTrip.actors.size() == lp::maxOrdinaryActors + 1 &&
        roundTrip.actors.front().id == lp::playerActorId && expanded.restore(roundTrip), "Reserved player plus NPCs did not reload");
    roundTrip.actors.front().id = endNPC;
    check(!expanded.restore(roundTrip), "Extra nonplayer row accepted from a checkpoint");
    roundTrip.actors.front().id = lp::playerActorId;
    check(expanded.stats().actors == lp::maxOrdinaryActors + 1 && expanded.stats().pending == 27648 && expanded.state(lp::playerActorId)->active,
        "Expanded restore lost a record, a pending NPC action, or the independent player selection");

    expanded.setCalculationPaused(false); check(expanded.waitIdle(20s), "Expanded checkpoint drain timed out");
    check(expanded.stats().commands == 27648 && !expanded.state(firstNPC)->active && expanded.state(lp::playerActorId)->active,
        "Old NPC cutoffs affected the separate player record");
    const auto action = command(8);
    const auto body = profile();
    check(expanded.enqueue(lp::playerActorId, action, 0ms) &&
        expanded.requestProjection(lp::playerActorId, body, true, 44, 0ms) && expanded.waitIdle(5s), "New player action or projection failed");
    auto expected = lp::initialState(7); std::optional<lp::SurvivalSample> previous;
    reference(expected, previous, action);
    const auto result = expanded.takeResults(1);
    check(result.size() == 1 && result[0].id == lp::playerActorId && result[0].morphs == lp::evaluate(expected, *body, true),
        "The later-enabled player did not get the exact projection");
    std::vector<lp::SelectionChange> allOff;
    for (const auto& actor : roundTrip.actors) allOff.push_back({actor.id, false, command(9)});
    check(expanded.setActiveBatch(allOff, 0ms) && expanded.waitIdle(5s) && !expanded.state(lp::playerActorId)->active,
        "Full-size independent scope reload did not include the player");
}

void movementUnderBackpressure(const lp::Configuration& config) {
    constexpr lp::ActorId player = lp::playerActorId, firstNPC = 0x1000;
    constexpr auto endNPC = firstNPC + lp::maxOrdinaryActors;
    constexpr lp::DeferredOptions options{.calculationPaused = true, .reservePlayer = true, .reserveMovement = true};
    lp::Deferred queue(options);
    check(queue.addActor(player, lp::initialState(12), true, 7), "register movement player");
    for (auto id = firstNPC; id < endNPC; ++id)
        check(queue.addActor(id, lp::initialState(12), true, id), "register movement NPC");

    auto idle = command(12, lp::CommandKind::advance);
    idle.rules = config.settings.rules;
    idle.nutrition = config.settings.nutrition;
    std::size_t ordinary{};
    for (; ordinary < options.maxEvents; ++ordinary) {
        const auto id = firstNPC + static_cast<lp::ActorId>(ordinary % lp::maxOrdinaryActors);
        if (!queue.enqueue(id, idle, 0ms)) break;
    }
    check(ordinary == 11260 && queue.stats().pending == ordinary, "expected 4097-actor ordinary byte pressure");

    struct Subject {
        lp::ActorId id;
        double seconds;
        bool airborne;
        lp::MovementCapture movement;
        lp::State expected{lp::initialState(12)};
        std::optional<lp::SurvivalSample> held;
        double captured{};
    };
    std::array<Subject, 4> subjects{{{player, 1, false}, {firstNPC, 1, false},
        {firstNPC + 8, 15, false}, {firstNPC + 9, 15, true}}};
    const auto frame = [](float x, bool airborne = false) {
        return lp::MovementFrame{{x, 0, 0}, 1, 1, false, false, false, false, true, true, airborne};
    };
    for (auto& subject : subjects) {
        subject.movement.observe(frame(0), 0);
        auto sample = idle;
        sample.day = 12.01;
        const auto admitted = lp::captureMovement(queue, subject.movement, subject.id,
            frame(140, subject.airborne), subject.seconds, subject.seconds, config.settings, sample, 0ms);
        check(admitted == (subject.airborne ? lp::MovementAdmission::advanceRefused : lp::MovementAdmission::retained),
            "movement reserve missed a valid interval or admitted an excluded frame");
        if (admitted == lp::MovementAdmission::retained) {
            check(sample.kind == lp::CommandKind::activity && sample.units == subject.seconds, "first interval units lost");
            subject.captured += sample.units;
            reference(subject.expected, subject.held, sample);
        }
    }
    check(queue.stats().pending == ordinary + 3, "unexpected work entered the movement reserve");

    const auto encoded = lp::encodeDeferred(queue.snapshot());
    lp::DeferredCheckpoint saved;
    lp::Deferred restored(options);
    check(lp::decodeDeferred(encoded, saved) && lp::encodeDeferred(saved) == encoded && restored.restore(saved),
        "reserved movement did not survive checkpoint roundtrip");
    for (auto* simulation : {&queue, &restored}) simulation->setCalculationPaused(false);
    check(queue.waitIdle(10s) && restored.waitIdle(10s), "pressured prefix did not drain");
    check(queue.stats().commands == ordinary + 3 && restored.stats().commands == ordinary + 3,
        "co-save replay duplicated or lost a command");
    for (auto& subject : subjects) {
        same(queue.state(subject.id)->state, subject.expected);
        same(restored.state(subject.id)->state, subject.expected);
        auto sample = idle;
        sample.day = 12.02;
        check(lp::captureMovement(queue, subject.movement, subject.id, frame(280),
            subject.seconds, subject.seconds, config.settings, sample, 0ms) == lp::MovementAdmission::retained,
            "recovery capture was refused after draining pressure");
        check(sample.kind == (subject.airborne ? lp::CommandKind::advance : lp::CommandKind::activity),
            "recovery capture bridged the airborne endpoint");
        if (!subject.airborne) subject.captured += sample.units;
        reference(subject.expected, subject.held, sample);
    }
    check(queue.waitIdle(10s), "movement recovery did not drain");
    for (const auto& subject : subjects) same(queue.state(subject.id)->state, subject.expected);
    check(subjects[0].captured == 2 && subjects[1].captured == 2 && subjects[2].captured == 30 && subjects[3].captured == 0,
        "movement pressure did not preserve exactly 2/2/30/0 seconds");

    lp::Deferred perActor({.maxActors = 1, .maxEvents = 3, .maxEventsPerActor = 3,
        .calculationPaused = true, .reserveMovement = true});
    check(perActor.addActor(20, lp::initialState(0)) && perActor.enqueue(20, command(1), 0ms) &&
        perActor.enqueue(20, command(2), 0ms) && !perActor.enqueue(20, command(3), 0ms) &&
        perActor.enqueueMovement(20, command(3), 0ms) && !perActor.enqueueMovement(20, command(4), 0ms),
        "movement reserve escaped normal per-actor bounds");
    check(perActor.setActive(20, false, command(4), 0ms) && perActor.setActive(20, true, command(5), 0ms) &&
        perActor.deferPause(20, command(6), 0ms), "movement reserve consumed selection control capacity");
    check(lp::decodeDeferred(lp::encodeDeferred(perActor.snapshot()), saved) && saved.actors.front().pendingPause,
        "movement plus controls exceeded the existing checkpoint format");
}
void earliestDeadlineAndIdle() {
    lp::Deferred queue; queue.addActor(20, lp::initialState(0));
    check(queue.enqueue(20, command(1), 100ms), "timed admission failed");
    const auto begin = Clock::now();
    for (unsigned i = 0; i < 16; ++i) { std::this_thread::sleep_for(10ms); check(queue.enqueue(20, command(1 + (i + 1) * .01), 100ms), "timed append failed"); }
    check(queue.stats().jobs > 0 && Clock::now() - begin < 2s, "new observations indefinitely postponed due work");
    check(queue.waitIdle(5s), "timed queue timeout"); const auto jobs = queue.stats().jobs;
    std::this_thread::sleep_for(150ms); check(queue.stats().jobs == jobs, "idle worker polls/calculates actors without due work");
    // Cancellation can erase the due-map entry while the worker is inside a
    // timed wait. Exercise that resource boundary repeatedly from the producer.
    for (unsigned i = 0; i < 500; ++i) {
        check(queue.addActor(21, lp::initialState(0)), "timed lifetime register failed");
        check(queue.enqueue(21, command(1), std::chrono::hours(24)), "far due enqueue failed");
        if (i % 4 == 0) std::this_thread::yield();
        check(queue.removeActor(21), "timed lifetime retire failed");
    }
    check(queue.waitIdle(5s), "timed cancellation left orphan due work");
}
void codecAndExtremeValidation() {
    lp::Deferred queue({.maxActors = 1, .calculationPaused = true}); queue.addActor(20, lp::initialState(0));
    auto c = command(1); c.units = 0;
    c.rules.gain.fill(std::numeric_limits<double>::max()); c.rules.decay.fill(std::numeric_limits<double>::max());
    c.rules.graceDays = std::numeric_limits<double>::max(); c.rules.dailyLimit = std::numeric_limits<double>::max();
    c.activity.weights.fill(std::numeric_limits<double>::max()); c.activity.scale = std::numeric_limits<double>::max();
    c.activity.energyPerUnit = std::numeric_limits<double>::max();
    const auto empty = lp::encodeDeferred(queue.snapshot()); check(queue.enqueue(20, c, 0ms), "finite extreme command rejected");
    const auto full = lp::encodeDeferred(queue.snapshot());
    check(full.size() - empty.size() <= 1024, "worst numeric command exceeds charged byte bound");
    lp::DeferredCheckpoint decoded; check(lp::decodeDeferred(full, decoded), "finite extreme command roundtrip failed");
    for (std::size_t i = 0; i < full.size(); i += std::max<std::size_t>(1, full.size() / 100)) {
        auto corrupt = full; corrupt[i] ^= 0x40; check(!lp::decodeDeferred(corrupt, decoded), "mutated envelope accepted");
    }
    auto invalid = queue.snapshot(); invalid.actors[0].committedSequence = std::numeric_limits<std::uint64_t>::max();
    check(!queue.restore(invalid), "sequence overflow accepted");
    invalid = queue.snapshot(); invalid.actors[0].pending[0].day = -1; check(!queue.restore(invalid), "negative event time accepted");
    invalid = queue.snapshot(); invalid.actors[0].admissionActive = false; check(!queue.restore(invalid), "selection mismatch accepted");
    auto oversized = std::vector<std::uint8_t>(32 * 1024 * 1024 + 1); check(!lp::decodeDeferred(oversized, decoded), "oversized envelope accepted");
    queue.setCalculationPaused(false); check(queue.waitIdle(5s), "extreme worker timeout"); check(lp::valid(queue.state(20)->state), "finite extreme state corrupted");
}
double processCpuMilliseconds() {
#ifdef _WIN32
    FILETIME created{}, ended{}, kernel{}, user{};
    if (GetProcessTimes(GetCurrentProcess(), &created, &ended, &kernel, &user)) {
        ULARGE_INTEGER k{}, u{}; k.LowPart = kernel.dwLowDateTime; k.HighPart = kernel.dwHighDateTime;
        u.LowPart = user.dwLowDateTime; u.HighPart = user.dwHighDateTime; return (k.QuadPart + u.QuadPart) / 10000.0;
    }
#endif
    return -1;
}
Json processMemory() {
#ifdef _WIN32
    PROCESS_MEMORY_COUNTERS_EX memory{}; memory.cb = sizeof(memory);
    if (K32GetProcessMemoryInfo(GetCurrentProcess(), reinterpret_cast<PROCESS_MEMORY_COUNTERS*>(&memory), sizeof(memory)))
        return {{"workingSetBytes", memory.WorkingSetSize}, {"privateBytes", memory.PrivateUsage},
            {"processLifetimePeakWorkingSetBytes", memory.PeakWorkingSetSize}};
#endif
    return nullptr;
}
double percentile(std::vector<double> values, double quantile) { std::sort(values.begin(), values.end()); return values[static_cast<std::size_t>((values.size() - 1) * quantile)]; }
void foregroundReadyService(const lp::Configuration& config) {
    lp::Deferred queue({.calculationPaused = true, .reservePlayer = true});
    constexpr lp::ActorId player = lp::playerActorId, companion = 42, firstNPC = 0x1000;
    const auto body = std::make_shared<const lp::Profile>(config.profiles.at("himbo"));
    for (auto id = firstNPC; id < firstNPC + 4095; ++id)
        check(queue.addActor(id, lp::initialState(0)) && queue.requestProjection(id, body, false, 1, 0ms), "Ready NPC backlog");
    for (const auto id : {companion, player})
        check(queue.addActor(id, lp::initialState(0)) && queue.requestProjection(id, body, false, 1, 0ms), "Ready foreground behind NPCs");
    queue.setCalculationPaused(false); check(queue.waitIdle(10s), "Ready backlog settles");
    const auto checkpoint = lp::encodeDeferred(queue.snapshot());
    check(queue.setServiceClass(player, lp::ServiceClass::player) &&
        queue.setServiceClass(companion, lp::ServiceClass::companion), "Classify already-ready foreground");
    check(!queue.setServiceClass(999, lp::ServiceClass::player) &&
        !queue.setServiceClass(firstNPC, static_cast<lp::ServiceClass>(99)), "Invalid ready class refused");
    const auto first = queue.takeResults(2);
    check(first.size() == 2 && first[0].id == player && first[1].id == companion && queue.stats().results == 4095,
        "Foreground publication bypasses NPC backlog within the existing count limit");
    std::set<lp::ActorId> ordinary;
    std::uint64_t token = 1;
    for (unsigned pass = 0; pass < 12; ++pass) {
        ++token;
        check(queue.requestProjection(player, body, false, token, 0ms) &&
            queue.requestProjection(companion, body, false, token, 0ms) && queue.waitIdle(5s), "Continuous foreground publication");
        const auto result = queue.takeResults(1);
        check(result.size() == 1, "One-item publication remains bounded");
        if (result[0].id >= firstNPC) check(ordinary.insert(result[0].id).second, "Ordinary publication repeats");
    }
    check(ordinary.size() == 4 && *ordinary.begin() == firstNPC, "Ordinary publication progresses with continuous foreground");
    check(lp::encodeDeferred(queue.snapshot()) == checkpoint, "Output service never changes durable state/history");

    queue.clear();
    for (const auto id : {lp::ActorId{1}, lp::ActorId{2}, player}) {
        check(queue.addActor(id, lp::initialState(0)) && queue.requestProjection(id, body, false, 1, 0ms) && queue.waitIdle(5s), "Default FIFO source");
    }
    const auto fifo = queue.takeResults(3);
    check(fifo.size() == 3 && fifo[0].id == 1 && fifo[1].id == 2 && fifo[2].id == player,
        "Old callers retain ordinary FIFO, including player ID without a role witness");
    check(queue.setServiceClass(player, lp::ServiceClass::player) && queue.requestProjection(player, body, false, 2, 0ms) &&
        queue.requestProjection(1, body, false, 2, 0ms) && queue.waitIdle(5s), "Restoration source");
    auto saved = queue.snapshot();
    check(queue.restore(saved), "Restore resets ready role state");
    check(queue.setServiceClass(1, lp::ServiceClass::companion) && queue.setServiceClass(player, lp::ServiceClass::player), "Restore accepts fresh role witnesses");
    check(queue.requestProjection(1, body, false, 3, 0ms) && queue.requestProjection(player, body, false, 3, 0ms) && queue.waitIdle(5s), "Fresh restored results");
    const auto restored = queue.takeResults(1);
    check(restored.size() == 1 && restored[0].id == player, "Restore resets lane cursor before fresh player publication");
    check(queue.renewActor(1) && queue.removeActor(player), "Priority actor retirement");
    check(queue.takeResults(8).empty() && queue.stats().results == 0, "Retirement removes ready lane entries");
}

void invalidatedReadyDoesNotFillPublicationPass(const lp::Configuration& config) {
    lp::Deferred queue({.reservePlayer = true});
    constexpr lp::ActorId companion = 42, firstNPC = 0x1000;
    constexpr auto endNPC = firstNPC + lp::maxOrdinaryActors - 1;
    const auto body = std::make_shared<const lp::Profile>(config.profiles.at("himbo"));
    const auto addReady = [&](lp::ActorId id) {
        return queue.addActor(id, lp::initialState(0)) && queue.requestProjection(id, body, false, 1, 0ms);
    };
    for (auto id = firstNPC; id < endNPC; ++id) check(addReady(id), "Full ready population registration");
    check(addReady(companion) && addReady(lp::playerActorId) && queue.waitIdle(10s), "Full ready population did not settle");
    check(queue.setServiceClass(companion, lp::ServiceClass::companion) &&
        queue.setServiceClass(lp::playerActorId, lp::ServiceClass::player) &&
        queue.stats().results == lp::maxOrdinaryActors + 1, "Missing ready entries at capacity");

    queue.setCalculationPaused(true); // No scheduled replacement can publish during this check.
    const auto readyBefore = queue.stats().results;
    const auto boundary = command(1);
    const std::array<lp::SelectionChange, 2> refused{{{firstNPC, false, boundary}, {999, false, boundary}}};
    check(!queue.setActiveBatch(refused, 0ms) && queue.stats().results == readyBefore,
        "Refused selection leaves an already-ready result untouched");
    check(queue.requestProjection(firstNPC + 3, body, true, 2, 0ms) && queue.stats().results == readyBefore - 1,
        "Projection replacement left an obsolete ready node");
    check(queue.setActive(firstNPC + 4, false, boundary, 0ms) && queue.stats().results == readyBefore - 2,
        "Admitted pause left an obsolete ready node");
    check(queue.deferPause(firstNPC + 5, boundary, 0ms) && queue.stats().results == readyBefore - 3,
        "Durable cutoff left an obsolete ready node");

    std::vector<lp::SelectionChange> changes;
    for (auto id = firstNPC + 6; id < endNPC; ++id) changes.push_back({id, false, boundary});
    check(queue.setActiveBatch(changes, 0ms) && queue.stats().results == 5,
        "Bulk admission left obsolete ready nodes for the publication pass");
    check(queue.takeResults(0).empty() && queue.stats().results == 5, "Zero-check publication changed the ready queue");
    const auto first = queue.takeResults(3);
    check(first.size() == 3 && first[0].id == lp::playerActorId && first[1].id == companion && first[2].id == firstNPC &&
        queue.stats().results == 2, "Bounded publication changed service order or consumed too many ready nodes");
    const auto second = queue.takeResults(1);
    check(second.size() == 1 && second[0].id == firstNPC + 1 && queue.stats().results == 1,
        "A small publication pass did not retain the next ordinary result");
    const auto saved = queue.snapshot();
    check(std::count_if(saved.actors.begin(), saved.actors.end(), [](const auto& actor) { return !actor.admissionActive; }) ==
        static_cast<std::ptrdiff_t>(changes.size() + 2), "Publication invalidation changed the durable selection breakpoints");
}

void admittedPauseSuppressesInFlightPublication() {
    lp::Deferred queue({.batchEvents = 1, .calculationPaused = true});
    const auto body = profile();
    check(queue.addActor(20, lp::initialState(0)) && queue.requestProjection(20, body, true, 1, 60s) &&
        queue.enqueue(20, command(1), 0ms), "In-flight active prefix setup");
    eventually([&] { return queue.stats().inFlight == 1; });
    check(queue.setActive(20, false, command(1), 0ms), "Pause admission during in-flight prefix");
    queue.setCalculationPaused(false);
    check(queue.waitIdle(5s) && queue.stats().results == 0 && queue.takeResults(1).empty(),
        "Earlier active prefix republished after pause admission");
    const auto paused = queue.snapshot().actors.front();
    check(!paused.active && paused.committedSequence == 2 && paused.state.regions[0].condition > 0,
        "Suppressing publication lost the committed prefix or selection change");
    check(queue.setActive(20, true, command(2), 0ms) && queue.waitIdle(5s), "Resume after in-flight pause");
    const auto resumed = queue.takeResults(1);
    check(resumed.size() == 1 && resumed[0].token == 1 && resumed[0].revision == queue.state(20)->revision &&
        resumed[0].morphs == lp::evaluate(queue.state(20)->state, *body, true) &&
        queue.snapshot().actors.front().committedSequence == 3, "Resume did not publish the current committed state");
}

Json benchmark(const lp::Configuration& config) {
    Json reports = Json::array();
    for (const unsigned actors : {1u, 16u, 256u, 4096u}) {
        lp::Deferred queue({.reservePlayer = true});
        std::vector<std::shared_ptr<const lp::Profile>> profiles;
        for (const auto* name : {"himbo", "cbbe", "3ba", "bhunp"}) profiles.push_back(std::make_shared<const lp::Profile>(config.profiles.at(name)));
        for (std::uint32_t i = 1; i <= actors; ++i) check(queue.addActor(i, lp::initialState(0)), "benchmark register failed");
        std::vector<lp::State> expected(actors, lp::initialState(0)); std::vector<std::optional<lp::SurvivalSample>> observations(actors);
        std::vector<double> captureMicroseconds, admissionAttemptMicroseconds; std::size_t retries{};
        const auto wallBegin = Clock::now(); const auto cpuBegin = processCpuMilliseconds();
        const unsigned rounds = actors == 1 ? 4000 : actors == 16 ? 250 : 20;
        for (unsigned round = 0; round < rounds; ++round) for (std::uint32_t i = 1; i <= actors; ++i) {
            auto c = command((round + 1) * .1, round % 7 == 0 ? lp::CommandKind::food : lp::CommandKind::activity);
            const auto captured = Clock::now();
            while (true) {
                const auto attempt = Clock::now(); const bool accepted = queue.enqueue(i, c, 0ms);
                admissionAttemptMicroseconds.push_back(std::chrono::duration<double, std::micro>(Clock::now() - attempt).count());
                if (accepted) break;
                ++retries; check(Clock::now() - captured < 10s, "benchmark admission failed to drain"); std::this_thread::sleep_for(1ms);
            }
            captureMicroseconds.push_back(std::chrono::duration<double, std::micro>(Clock::now() - captured).count());
            reference(expected[i - 1], observations[i - 1], c);
            // Model bounded projection cadence, not one mesh update per event.
            if (round % 4 == 3 || round + 1 == rounds) queue.requestProjection(i, profiles[(i - 1) % 4], true, 1, 0ms);
        }
        check(queue.waitIdle(30s), "benchmark drain timed out");
        const auto elapsedMs = std::chrono::duration<double, std::milli>(Clock::now() - wallBegin).count();
        const auto cpuMs = processCpuMilliseconds() - cpuBegin;
        const auto stats = queue.stats();
        for (std::uint32_t i = 1; i <= actors; ++i) same(queue.state(i)->state, expected[i - 1]);
        const auto outputs = queue.takeResults(actors + 1); check(outputs.size() == actors, "benchmark results not coalesced per actor");
        for (const auto& output : outputs) check(output.morphs == lp::evaluate(expected[output.id - 1], *output.profile, true), "benchmark profile mismatch");
        const auto idleJobs = queue.stats().jobs; const auto idleCpuBegin = processCpuMilliseconds();
        std::this_thread::sleep_for(250ms);
        const auto idleCpuMs = processCpuMilliseconds() - idleCpuBegin; check(queue.stats().jobs == idleJobs, "benchmark idle jobs appeared");
        reports.push_back({{"workload", "zero-delay burst stress"}, {"delayMilliseconds", 0}, {"actors", actors}, {"commands", stats.commands}, {"jobs", stats.jobs}, {"elapsedMs", elapsedMs},
            {"processCpuMsIncludingSequentialReference", cpuMs}, {"workerComputeMs", stats.computeMilliseconds},
            {"captureMicroseconds", {{"p50", percentile(captureMicroseconds, .5)}, {"p95", percentile(captureMicroseconds, .95)},
                {"p99", percentile(captureMicroseconds, .99)}, {"max", *std::max_element(captureMicroseconds.begin(), captureMicroseconds.end())}}},
            {"individualAdmissionAttemptMicroseconds", {{"p50", percentile(admissionAttemptMicroseconds, .5)}, {"p95", percentile(admissionAttemptMicroseconds, .95)},
                {"p99", percentile(admissionAttemptMicroseconds, .99)}, {"max", *std::max_element(admissionAttemptMicroseconds.begin(), admissionAttemptMicroseconds.end())}}},
            {"admissionRetries", retries}, {"workerFailures", stats.workerFailures},
            {"belowNormalPriority", stats.lowPriority}, {"idle250msCpuMs", idleCpuMs},
            {"idleJobs", queue.stats().jobs - idleJobs}, {"sequentialStateBitExact", true}, {"fourProfileOutputsExact", true}});
    }
    // Nominal two-second debounce: receive a burst, save without waiting for the
    // worker, then verify the same admitted history after deferred integration.
    {
        constexpr std::uint32_t actors = 256; constexpr unsigned rounds = 20;
        lp::Deferred queue({.reservePlayer = true});
        std::vector<std::shared_ptr<const lp::Profile>> profiles;
        for (const auto* name : {"himbo", "cbbe", "3ba", "bhunp"}) profiles.push_back(std::make_shared<const lp::Profile>(config.profiles.at(name)));
        const auto memoryBefore = processMemory();
        for (std::uint32_t i = 1; i <= actors; ++i) check(queue.addActor(i, lp::initialState(0)), "deferred benchmark register failed");
        std::vector<lp::State> expected(actors, lp::initialState(0)); std::vector<std::optional<lp::SurvivalSample>> observations(actors);
        std::vector<double> admissions;
        const auto begin = Clock::now(); const auto cpuBegin = processCpuMilliseconds();
        for (unsigned round = 0; round < rounds; ++round) for (std::uint32_t i = 1; i <= actors; ++i) {
            const auto c = command((round + 1) * .1, round % 7 == 0 ? lp::CommandKind::food : lp::CommandKind::activity);
            const auto admission = Clock::now(); check(queue.enqueue(i, c, 2000ms), "nominal deferred admission unexpectedly full");
            admissions.push_back(std::chrono::duration<double, std::micro>(Clock::now() - admission).count());
            reference(expected[i - 1], observations[i - 1], c);
            if (round + 1 == rounds) check(queue.requestProjection(i, profiles[(i - 1) % 4], true, 2, 2000ms), "nominal projection failed");
        }
        const auto saveBegin = Clock::now(); const auto saved = queue.snapshot();
        const auto snapshotMs = std::chrono::duration<double, std::milli>(Clock::now() - saveBegin).count();
        const auto encodeBegin = Clock::now(); const auto bytes = lp::encodeDeferred(saved);
        const auto encodeMs = std::chrono::duration<double, std::milli>(Clock::now() - encodeBegin).count();
        const auto decodeBegin = Clock::now(); lp::DeferredCheckpoint decoded;
        check(lp::decodeDeferred(bytes, decoded), "nominal save decode failed");
        const auto decodeMs = std::chrono::duration<double, std::milli>(Clock::now() - decodeBegin).count();
        const auto memoryWithCheckpoint = processMemory();
        std::size_t savedPending{}; for (const auto& actor : saved.actors) savedPending += actor.pending.size() + static_cast<std::size_t>(actor.pendingPause.has_value());
        check(queue.waitIdle(10s), "nominal deferred drain timeout");
        for (std::uint32_t i = 1; i <= actors; ++i) same(queue.state(i)->state, expected[i - 1]);
        auto outputs = queue.takeResults(actors + 1); check(outputs.size() == actors, "nominal outputs not coalesced");
        for (const auto& output : outputs) check(output.morphs == lp::evaluate(expected[output.id - 1], *output.profile, true), "nominal profile mismatch");
        const auto stats = queue.stats();
        reports.push_back({{"workload", "nominal deferred burst with nonblocking save snapshot"}, {"delayMilliseconds", 2000},
            {"actors", actors}, {"commands", stats.commands}, {"jobs", stats.jobs}, {"elapsedMs", std::chrono::duration<double, std::milli>(Clock::now() - begin).count()},
            {"processCpuMsIncludingSequentialReferenceAndCodec", processCpuMilliseconds() - cpuBegin}, {"workerComputeMs", stats.computeMilliseconds},
            {"individualAdmissionAttemptMicroseconds", {{"p50", percentile(admissions, .5)}, {"p95", percentile(admissions, .95)}, {"p99", percentile(admissions, .99)}, {"max", *std::max_element(admissions.begin(), admissions.end())}}},
            {"checkpoint", {{"snapshotMs", snapshotMs}, {"encodeMs", encodeMs}, {"decodeMs", decodeMs}, {"bytes", bytes.size()}, {"savedPendingCommands", savedPending}}},
            {"memoryBeforeActors", memoryBefore}, {"memoryWithQueuedHistoryAndCheckpointCopies", memoryWithCheckpoint}, {"memoryAfterDrain", processMemory()},
            {"workerFailures", stats.workerFailures},
            {"belowNormalPriority", stats.lowPriority}, {"sequentialStateBitExact", true}, {"fourProfileOutputsExact", true}});
    }
    return {{"schema", 2}, {"pass", true}, {"scope", "Actual native Deferred worker and Core; no engine/SKEE/frame-time qualification. Process CPU includes sequential oracle/producer and has coarse Windows accounting. Capture includes retries only in burst-producer timing; individualAdmissionAttempt excludes sleeps. Worker compute is wall time inside pure batch. Memory is the whole test process, not per-actor or game memory."}, {"workloads", reports}};
}
} // namespace
int main(int argc, char** argv) {
    try {
        const auto resources = argc >= 4 ? std::filesystem::path(argv[3]) : std::filesystem::path(__FILE__).parent_path().parent_path().parent_path() / "main/resources";
        const auto config = lp::loadConfiguration(resources);
        if (argc >= 3 && std::string_view(argv[1]) == "--benchmark") {
            const auto report = benchmark(config); std::ofstream output(argv[2]); check(static_cast<bool>(output), "benchmark report open failed");
            output << report.dump(2) << '\n'; check(static_cast<bool>(output), "benchmark report write failed"); std::cout << report.dump(2) << '\n'; return 0;
        }
        foregroundReadyService(config);
        invalidatedReadyDoesNotFillPublicationPass(config); admittedPauseSuppressesInFlightPublication();
        exactSequentialAndProfiles(config); inflightSaveAndLoad(); sessionTransitionsAndRetirement();
        projectionInvalidationAndPause(); durableSelectionAndAtomicBatch(); atomicOrdinaryAdmission(); boundsAndControlReserve(); earliestDeadlineAndIdle(); codecAndExtremeValidation();
        movementUnderBackpressure(config);
        std::cout << "Deferred: 13 groups passed; bounded foreground publication, ready invalidation, 4 actual profiles, exact replay, in-flight save, session/reuse rejection, durable selection/action batch, pressure, due/idle, 2/2/30/0 s movement and checkpoint under saturation\n";
        return 0;
    } catch (const std::exception& e) { std::cerr << "Deferred test failure: " << e.what() << '\n'; return 1; }
}
