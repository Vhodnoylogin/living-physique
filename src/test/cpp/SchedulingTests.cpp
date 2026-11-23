#include "living_physique/MorphQueue.hpp"
#include "living_physique/ActorEligibility.hpp"
#include "living_physique/Observation.hpp"
#include "living_physique/SessionClock.hpp"
#include <algorithm>
#include <iostream>
#include <set>
#include <stdexcept>
#include <thread>
#include <vector>

namespace {
void check(bool condition, const char* message) { if (!condition) throw std::runtime_error(message); }

void temporaryFormSuspensionRetainsHistory()
{
    using Eligibility = lp::ActorEligibility;
    struct Case { lp::ActorEligibilityInputs input; Eligibility expected; };
    const Case cases[]{
        {{true, true, true, true, false}, Eligibility::active},
        {{true, true, true, true, true}, Eligibility::active},
        {{true, true, false, true, true}, Eligibility::suspended},
        {{true, true, false, true, false}, Eligibility::excluded},
        {{false, true, false, true, true}, Eligibility::excluded},
        {{true, false, false, true, true}, Eligibility::excluded},
        {{true, true, false, false, true}, Eligibility::excluded},
        {{true, true, true, false, true}, Eligibility::excluded},
    };
    for (const auto& test : cases)
        check(lp::actorEligibility(test.input) == test.expected, "Actor form cleanup policy");

    auto human = lp::initialState(10);
    human.regions[0].condition = 0.0175;
    human.regions[0].dailyLoad = 0.25;
    const auto profile = std::make_shared<lp::Profile>();
    profile->id = "fixture";
    lp::MorphRule arm;
    arm.name = "ArmsBiceps"; arm.above[0] = 0.2; arm.maximum = 0.2;
    profile->morphs.push_back(arm);
    const auto source = lp::evaluate(human, *profile);
    lp::Deferred simulation;
    check(simulation.addActor(42, human, true, 7), "Tracked human source registered");
    lp::DeferredCommand boundary; boundary.day = 10;
    check(simulation.setActive(42, false, boundary, std::chrono::milliseconds(0)), "Temporary form pauses training");
    check(simulation.waitIdle(std::chrono::seconds(5)), "Temporary form pause folds");
    const auto suspended = simulation.state(42);
    check(suspended && !suspended->active && lp::evaluate(suspended->state, *profile) == source,
        "Suspension retains exact human source values");
    lp::DeferredCommand activity; activity.kind = lp::CommandKind::activity;
    activity.day = 20; activity.units = 1; activity.activity.weights[0] = 1;
    check(!simulation.enqueue(42, activity, std::chrono::milliseconds(0)),
        "Suspended nonhuman form cannot train");

    lp::DeferredCheckpoint checkpoint;
    check(lp::decodeDeferred(lp::encodeDeferred(simulation.snapshot()), checkpoint), "Suspended checkpoint roundtrip");
    lp::Deferred restored;
    check(restored.restore(checkpoint), "Suspended history restored");
    // Scoped configuration reload and periodic reconciliation see a missing
    // reference at different days before the actor returns in human form.
    for (const double missingDay : {25.0, 60.0}) {
        const auto cached = restored.state(42);
        check(cached && !cached->active, "Unresolved actor must stay inactive after a previous suspension");
        const auto policy = lp::unresolvedActorEligibility(true, cached->active);
        check(policy == Eligibility::suspended, "All-NPC scope alone cannot resume an unresolved actor");
        boundary.day = missingDay;
        check(restored.setActive(42, policy == Eligibility::active, boundary, std::chrono::milliseconds(0)),
            "Keep the paused actor at the existing boundary");
        check(restored.waitIdle(std::chrono::seconds(5)), "Unresolved actor barriers settle");
        check(lp::encodeDeferred(restored.snapshot()) == lp::encodeDeferred(checkpoint),
            "No time or form changes while the prior suspension has no new witness");
    }
    boundary.day = 100;
    check(restored.setActive(42, true, boundary, std::chrono::milliseconds(0)), "Human form resumes saved history");
    check(restored.requestProjection(42, profile, false, 5, std::chrono::milliseconds(0)), "Resumed source projection");
    check(restored.waitIdle(std::chrono::seconds(5)), "Human form resume folds");
    const auto resumed = restored.state(42);
    check(resumed && resumed->active && resumed->baseId == 7 && resumed->state.day == 100 &&
        resumed->state.regions[0].condition == human.regions[0].condition &&
        resumed->state.regions[0].dailyLoad == human.regions[0].dailyLoad,
        "Beast interval preserves human condition and quota without invented development");
    const auto results = restored.takeResults(1);
    check(results.size() == 1 && results[0].morphs == source,
        "Resumed SKEE input matches the retained human source");
}

void unresolvedScopeRetainsActiveClockAndHonorsOff()
{
    using Eligibility = lp::ActorEligibility;
    check(lp::unresolvedActorEligibility(false, false) == Eligibility::excluded,
        "An inactive actor stays excluded if the new scope does not select it");
    lp::Deferred simulation;
    auto human = lp::initialState(10);
    human.regions[0].condition = 0.5;
    check(simulation.addActor(42, human, true, 7), "Register an observed active NPC");
    constexpr std::chrono::milliseconds immediate{0};
    lp::DeferredCommand boundary;
    boundary.day = 20;
    const auto whileUnresolved = lp::unresolvedActorEligibility(true, simulation.state(42)->active);
    check(whileUnresolved == Eligibility::active && simulation.setActive(42, true, boundary, immediate),
        "All-NPC scope retains an already active unresolved NPC");
    check(simulation.state(42)->state.day == 10, "No periodic activity for an unresolved active NPC");

    boundary.day = 30;
    const auto optedOut = lp::unresolvedActorEligibility(false, simulation.state(42)->active);
    check(optedOut == Eligibility::excluded && simulation.setActive(42, false, boundary, immediate),
        "An explicit scope change still pauses an unresolved active NPC");
    check(simulation.waitIdle(std::chrono::seconds(5)), "Disabled actor barriers settle");
    auto paused = simulation.state(42);
    check(paused && !paused->active && paused->state.day == 30 && paused->state.regions[0].condition < 0.5,
        "Enabled elapsed time is folded at the scope cutoff");

    boundary.day = 100;
    const auto enabledWhileUnresolved = lp::unresolvedActorEligibility(true, paused->active);
    check(enabledWhileUnresolved == Eligibility::suspended &&
        simulation.setActive(42, false, boundary, immediate) &&
        simulation.setActive(42, true, boundary, immediate),
        "Re-enabling scope requires an actual eligible observation to resume");
    check(simulation.waitIdle(std::chrono::seconds(5)), "Observed actor resumes");
    const auto resumed = simulation.state(42);
    check(resumed && resumed->active && resumed->state.day == 100 &&
        resumed->state.regions[0].condition == paused->state.regions[0].condition,
        "The interval between OFF and verified resume does not deplete form");
}
void restoredCalendarJitterDoesNotStarveReceipts()
{
    using namespace std::chrono_literals;
    constexpr double rawDay = 42;
    constexpr double checkpointDay = 42.00005;
    constexpr auto companion = lp::ActorId{42};
    lp::SessionClock beforeSave;
    check(beforeSave.observe(checkpointDay) == checkpointDay && beforeSave.observe(rawDay) == checkpointDay &&
        beforeSave.offset() == 0, "A tolerated backward calendar sample preserves the pre-save high-water day");

    lp::Deferred source({512, 2048, 8, 16, true, true});
    check(source.addActor(lp::playerActorId, lp::initialState(rawDay)), "Register jitter-test player");
    source.setServiceClass(lp::playerActorId, lp::ServiceClass::player);
    lp::DeferredCommand action;
    action.kind = lp::CommandKind::activity;
    action.day = checkpointDay;
    action.units = 1;
    action.activity.weights[0] = 1;
    action.nutrition.mode = lp::NutritionMode::standalone;
    check(source.enqueue(lp::playerActorId, action, 0ms), "Admit the player action before the calendar regresses");
    for (lp::ActorId id = companion; id < companion + 256; ++id) {
        check(source.addActor(id, lp::initialState(rawDay)), "Register jitter-test NPC");
        auto queued = action;
        if (id % 2 == 0) queued.kind = lp::CommandKind::food;
        check(source.enqueue(id, queued, 0ms), "Checkpoint retains mixed activity and food work");
    }
    source.setServiceClass(companion, lp::ServiceClass::companion);
    const auto deadline = std::chrono::steady_clock::now() + 5s;
    while (source.stats().inFlight == 0 && std::chrono::steady_clock::now() < deadline)
        std::this_thread::yield();
    check(source.stats().inFlight == 1, "Take the mixed checkpoint while the source worker owns a local prefix");
    lp::DeferredCheckpoint decoded;
    check(lp::decodeDeferred(lp::encodeDeferred(source.snapshot()), decoded), "Restore the actual pending actor codec");
    check(decoded.actors.size() == 257 && decoded.actors.front().pending.back().day == checkpointDay,
        "Co-save retained the in-flight player tail and the mixed queue");

    for (const bool aligned : {false, true}) {
        lp::Deferred simulation({512, 2048, 8, 16, true, true});
        check(simulation.restore(decoded), "Restore the mixed actor queue");
        lp::SessionClock clock;
        check(clock.restoreOffset(beforeSave.offset()) && clock.observe(rawDay) == rawDay,
            "Existing co-save format stores no session high-water field");
        auto outside = clock;
        check(!outside.restoreCheckpointDay(rawDay + 0.00012) && outside.day() == rawDay && outside.offset() == 0,
            "A future receipt beyond the original tolerance cannot move the restored calendar");
        if (aligned) {
            check(clock.restoreCheckpointDay(checkpointDay) && clock.observe(rawDay + 0.00002) == checkpointDay &&
                clock.offset() == 0, "Restoring a tolerated checkpoint holds the numerical clock without rebasing the offset");
        }

        lp::ObservationInbox inbox;
        lp::Observation receipt;
        receipt.kind = lp::ObservationKind::activity;
        receipt.actor = lp::playerActorId;
        receipt.activity = "smithing";
        receipt.day = clock.day();
        auto followerReceipt = receipt;
        followerReceipt.actor = companion;
        check(inbox.push(receipt) && inbox.push(followerReceipt), "Capture both actors in the restored FIFO");
        auto consume = [&] {
            return inbox.consumeFront([&](const auto& captured) {
                auto command = action;
                command.day = std::min(clock.day(), captured.day);
                return simulation.enqueue(captured.actor, command, 0ms);
            });
        };
        if (aligned) {
            check(consume() && consume() && inbox.empty(), "Both captured actions admit at the saved high-water mark");
            simulation.setCalculationPaused(false);
            check(simulation.waitIdle(5s), "Restored worker settles the mixed prefix and both new receipts");
            const auto committed = simulation.snapshot();
            check(committed.actors[0].committedSequence == 2 && committed.actors[1].committedSequence == 2 &&
                committed.actors[0].state.day == checkpointDay && committed.actors[1].state.day == checkpointDay,
                "Admitted actions apply once without inventing elapsed game time");
        } else {
            check(!consume() && inbox.size() == 2, "The offset-only startup reproduces the stale FIFO head");
            simulation.setCalculationPaused(false);
            check(simulation.waitIdle(5s) && clock.observe(rawDay + 0.01) == rawDay + 0.01 && !consume() && inbox.size() == 2,
                "Without the high-water mark, the fixed old receipt timestamp still blocks both actors after catch-up");
        }
    }
}

void pendingReceiptDoesNotMoveDurableOffCutoff()
{
    using namespace std::chrono_literals;
    for (const bool reload : {false, true}) {
        lp::Deferred simulation({3, 4, 1, 64, true});
        lp::ObservationInbox inbox;
        auto initial = lp::initialState(0);
        initial.regions[0].condition = 0.5;
        check(simulation.addActor(0x14, initial) && simulation.addActor(42, initial), "Pending-cutoff actors");
        lp::DeferredCommand filler;
        check(simulation.enqueue(0x14, filler, 0ms), "Fill unrelated actor's ordinary queue");
        lp::DeferredCommand activity;
        activity.kind = lp::CommandKind::activity; activity.day = 2; activity.units = 1;
        activity.activity.scale = 0.1; activity.activity.weights[0] = 1;
        check(simulation.enqueue(42, activity, 0ms), "Prior companion action is already admitted");
        const lp::ObservationOrigin human{lp::OriginState::eligible, 7, 8};
        lp::Observation head; head.kind = lp::ObservationKind::activity;
        head.actor = 0x14; head.activity = "smithing"; head.units = 1; head.day = 2; head.actorOrigin = human;
        auto tail = head; tail.actor = 42; tail.day = 3;
        check(inbox.push(head) && inbox.push(tail), "Raw FIFO includes both actors");
        check(!inbox.consumeFront([&](const auto&) { return simulation.enqueue(0x14, activity, 0ms); }),
            "Unrelated pressure retains the FIFO head");
        inbox.invalidateOrigins(42); // Safely observed dismissal invalidates this participant only.
        lp::DeferredCommand cutoff; cutoff.day = 5;
        check(simulation.setActive(42, false, cutoff, 0ms), "Known dismissal admits a durable cutoff before raw receipts drain");
        cutoff.day = 9;
        check(simulation.setActive(42, false, cutoff, 0ms), "Repeated observation does not replace the first cutoff");
        auto checkpoint = simulation.snapshot();
        const auto companion = std::find_if(checkpoint.actors.begin(), checkpoint.actors.end(), [](const auto& actor) { return actor.id == 42; });
        check(companion != checkpoint.actors.end() && companion->pending.size() == 2 &&
            companion->pending.back().day == 5 && !companion->admissionActive && inbox.pendingFor(42) == 1,
            "First cutoff stays behind prior admitted work while raw FIFO remains pending");
        if (reload) {
            std::vector<lp::Observation> receipts;
            check(lp::decodeDeferred(lp::encodeDeferred(checkpoint), checkpoint) &&
                lp::decodeObservations(lp::encodeObservations(inbox.snapshot()), receipts) &&
                simulation.restore(checkpoint) && inbox.restore(receipts), "Pending cutoff and FIFO survive checkpoint replay");
        }
        simulation.setCalculationPaused(false);
        check(simulation.waitIdle(5s), "Prior actions and known cutoff settle");
        const auto paused = simulation.state(42);
        const auto expected = lp::advance(lp::trainActivity(initial, 2, 1, activity.activity, activity.rules), 5, cutoff.rules);
        check(paused && !paused->active && paused->state.day == 5 &&
            paused->state.regions[0].condition == expected.regions[0].condition, "Companion stops at the known day, preserving earlier training");
        check(inbox.consumeFront([&](const auto& receipt) {
            check(receipt.actor == 0x14 && receipt.day == 2 && lp::eligible(receipt.actorOrigin), "Other actor keeps original timestamp and origin");
            return simulation.enqueue(0x14, activity, 0ms);
        }), "Unrelated action is admitted once after pressure clears");
        check(inbox.consumeFront([&](const auto& receipt) {
            check(receipt.actor == 42 && receipt.day == 3 && !lp::eligible(receipt.actorOrigin), "Dismissed raw origin stays invalidated in FIFO order");
            return true;
        }) && inbox.empty(), "Invalidated participant is acknowledged without exercise");
        lp::DeferredCommand resume; resume.day = 10;
        check(simulation.setActive(42, true, resume, 0ms) && simulation.waitIdle(5s), "Observed return resumes after raw FIFO drains");
        const auto returned = simulation.state(42);
        check(returned && returned->active && returned->state.day == 10 &&
            returned->state.regions[0].condition == expected.regions[0].condition,
            "Disabled interval does not decay the companion after a delayed raw drain");
        const auto player = simulation.state(0x14);
        check(player && player->state.day == 2 && player->state.regions[0].condition ==
            lp::trainActivity(initial, 2, 1, activity.activity, activity.rules).regions[0].condition,
            "Player receives its own original action exactly once");
    }
}
}
void foregroundApplicationService()
{
    constexpr lp::ActorId player = 0x14, companion = 42, firstNPC = 0x1000;
    lp::MorphQueue queue(4097);
    for (lp::ActorId id = firstNPC; id < firstNPC + 4095; ++id)
        check(queue.put({id, {}}), "Foreground backlog registration");
    check(queue.put({companion, {}}, lp::ServiceClass::companion) &&
        queue.put({player, {}}, lp::ServiceClass::player), "Foreground requests behind NPC backlog");
    std::vector<lp::ActorId> served;
    auto apply = [&](const auto& request) { served.push_back(request.id); return lp::ApplyDisposition::applied; };
    const auto first = queue.drain(2, 32, 1, [] { return 0.; }, apply);
    check(first.applied == 2 && first.checked == 2 && served == std::vector<lp::ActorId>{player, companion},
        "Player and companion bypass ordinary backlog without raising pass limits");
    std::set<lp::ActorId> ordinary;
    for (unsigned pass = 0; pass < 12; ++pass) {
        check(queue.put({player, {}}, lp::ServiceClass::player) &&
            queue.put({companion, {}}, lp::ServiceClass::companion), "Continuous foreground coalescing");
        served.clear();
        const auto drained = queue.drain(1, 1, 1, [] { return 0.; }, apply);
        check(drained.checked == 1 && drained.applied == 1, "One-item service budget remains bounded");
        for (const auto id : served) if (id >= firstNPC) check(ordinary.insert(id).second, "Ordinary FIFO item applied twice");
    }
    check(ordinary.size() == 4 && *ordinary.begin() == firstNPC, "Continuous foreground preserves regular ordinary progress");

    queue.clear(); served.clear();
    check(queue.put({1, {}}) && queue.put({2, {}}) && queue.put({player, {}}), "Default ordinary queue");
    queue.drain(3, 3, 1, [] { return 0.; }, apply);
    check(served == std::vector<lp::ActorId>{1, 2, player}, "Unclassified callers retain original FIFO");
    queue.put({1, {}}); queue.put({2, {}}); queue.put({player, {}});
    check(queue.setServiceClass(player, lp::ServiceClass::player), "Reclassify an already pending actor");
    check(!queue.setServiceClass(999, lp::ServiceClass::player) &&
        !queue.setServiceClass(1, static_cast<lp::ServiceClass>(99)), "Invalid reclassification is refused");
    served.clear(); queue.drain(1, 1, 1, [] { return 0.; }, apply);
    check(served == std::vector<lp::ActorId>{player}, "Reclassification moves pending request without extra work");

    queue.clear(); served.clear();
    queue.put({player, {}}, lp::ServiceClass::player); queue.put({companion, {}}, lp::ServiceClass::companion);
    queue.put({firstNPC, {}});
    double clock = 0;
    auto slow = [&](const auto& request) { served.push_back(request.id); clock += 2; return lp::ApplyDisposition::applied; };
    for (unsigned pass = 0; pass < 3; ++pass) {
        const auto drained = queue.drain(9, 9, 1, [&] { return clock; }, slow);
        check(drained.checked == 1 && drained.applied == 1, "Time cutoff retains lane cursor across passes");
    }
    check(served == std::vector<lp::ActorId>{player, companion, firstNPC}, "Time cutoffs cannot restart foreground priority forever");

    queue.clear(); served.clear();
    queue.put({player, {}}, lp::ServiceClass::player); queue.put({firstNPC, {}}); queue.put({firstNPC+1, {}});
    const auto deferred = queue.drain(3, 3, 1, [] { return 0.; }, [&](const auto& request) {
        served.push_back(request.id);
        return request.id == player ? lp::ApplyDisposition::defer : lp::ApplyDisposition::applied;
    });
    check(deferred.checked == 3 && deferred.applied == 2 && served == std::vector<lp::ActorId>{player, firstNPC, firstNPC+1},
        "Deferred foreground is checked at most once per pass and does not starve NPCs");
    queue.clear(); served.clear();
    queue.put({player, {}}, lp::ServiceClass::player); queue.put({companion, {}}, lp::ServiceClass::companion);
    bool threw = false;
    try { queue.drain(1, 1, 1, [] { return 0.; }, [](const auto&) -> lp::ApplyDisposition { throw std::runtime_error("controlled callback"); }); }
    catch (const std::runtime_error&) { threw = true; }
    check(threw && queue.size() == 2, "Throwing priority callback retains requests");
    queue.drain(1, 1, 1, [] { return 0.; }, apply);
    check(served == std::vector<lp::ActorId>{player}, "Throwing callback preserves next service turn");
}

int main() {
    try {
        temporaryFormSuspensionRetainsHistory();
        unresolvedScopeRetainsActiveClockAndHonorsOff();
        restoredCalendarJitterDoesNotStarveReceipts();
        pendingReceiptDoesNotMoveDurableOffCutoff();
        foregroundApplicationService();
        lp::SessionClock calendar;
        check(!calendar.observe(-1), "Unavailable engine calendar is skipped");
        check(calendar.observe(1) == 1, "Initial game day");
        check(calendar.observe(0.25) == 1, "A new-game calendar rollback consumes no elapsed time");
        check(calendar.observe(0.5) == 1.25, "Time advances immediately using the new calendar origin");
        check(calendar.observe(0.49999) == 1.25 && calendar.offset() == 0.75,
            "Calendar jitter cannot move time backwards or accumulate offsets");
        check(!calendar.observe(std::nan("")) && calendar.day() == 1.25, "Invalid sample preserves physiology");
        lp::SessionClock reloaded;
        check(reloaded.restoreOffset(calendar.offset()) && reloaded.observe(0.5) == calendar.day(),
            "A co-save restores the translated simulation day");
        check(!reloaded.restoreOffset(-0.5) && reloaded.offset() == 0.75, "Malformed saved offset is rejected");
        for (unsigned mask = 0; mask < 8; ++mask) {
            const lp::ActorSelection scope{bool(mask & 1), bool(mask & 2), bool(mask & 4)};
            check(lp::selected(scope, true, false) == bool(mask & 1), "Player independent");
            check(lp::selected(scope, true, true) == bool(mask & 1), "Player wins over companion classification");
            check(lp::selected(scope, false, false) == bool(mask & 4), "Incidental NPC selection");
            check(lp::selected(scope, false, true) == bool(mask & 2), "Companion selection independent of other NPCs");
        }
        lp::MorphQueue queue;
        for (std::uint32_t id = 1; id <= 4096; ++id) check(queue.put({id, {}}), "Bounded queue admission");
        check(!queue.put({4097, {}}), "Capacity refusal explicit");
        check(queue.put({1, {}}) && queue.size() == 4096, "Newest value coalesces");
        double clock{};
        std::set<std::uint32_t> applied;
        auto refresh = [&](const lp::ApplyRequest& request) {
            check(applied.insert(request.id).second, "One refresh per current result");
            clock += 0.75;
            return lp::ApplyDisposition::applied;
        };
        const auto first = queue.drain(100, 256, 1.0, [&] { return clock; }, refresh);
        check(first.applied == 2 && clock == 1.5, "Stop before next refresh; one call may overrun budget");
        const auto second = queue.drain(1, 256, 100, [&] { return clock; }, refresh);
        check(second.applied == 1, "Actor budget independent of time budget");
        for (unsigned turn = 0; queue.size() && turn < 5000; ++turn)
            queue.drain(2, 32, 1, [&] { return clock; }, refresh);
        check(queue.size() == 0 && applied.size() == 4096, "Fair progress over complete queue");
        queue.put({1, {}}); queue.put({2, {}}); queue.put({3, {}});
        const auto deferred = queue.drain(2, 32, 100, [&] { return clock; }, [](const auto& request) {
            return request.id == 1 ? lp::ApplyDisposition::defer : lp::ApplyDisposition::applied;
        });
        check(deferred.checked == 3 && deferred.applied == 2 && queue.size() == 1,
            "Unloaded actor rotates without starving others or busy looping");
        queue.clear();
        queue.put({1, {}}); queue.put({2, {}}); queue.remove(1);
        check(queue.size() == 1, "Retired actors release application capacity");
        queue.drain(2, 32, 100, [&] { return clock; }, [](const auto& request) {
            check(request.id == 2, "Retired queue entries never resolve"); return lp::ApplyDisposition::applied;
        });
        lp::DeferredResult older; older.id = 7; older.revision = 1;
        lp::DeferredResult newer; newer.id = 7; newer.revision = 2;
        queue.put({7, std::move(older)}); queue.put({7, std::move(newer)});
        queue.drain(2, 32, 100, [&] { return clock; }, [](const auto& request) {
            check(request.result && request.result->revision == 2, "Newest calculated snapshot wins");
            return lp::ApplyDisposition::applied;
        });
        queue.put({7, lp::DeferredResult{}}); queue.put({7, {}});
        queue.drain(2, 32, 100, [&] { return clock; }, [](const auto& request) {
            check(!request.result, "Scope clear replaces obsolete morph result");
            return lp::ApplyDisposition::applied;
        });
        // More than one pump's receipts cross midnight. Advancing before the
        // backlog drains would refresh the quota and silently change the result.
        auto chronological = [](bool reload) {
            lp::Deferred simulation;
            lp::ObservationInbox inbox;
            lp::Rules rules;
            lp::Activity activity; activity.weights[0] = 1;
            check(simulation.addActor(1, lp::initialState(0.99)), "Chronological actor");
            for (unsigned i = 0; i < 100; ++i) {
                lp::Observation receipt; receipt.kind = lp::ObservationKind::activity;
                receipt.actor = 1; receipt.activity = "probe"; receipt.day = 0.99; receipt.units = 0.1;
                check(inbox.push(receipt), "Chronological receipt");
            }
            double day = 1.01;
            double lastAdvanceDay = day;
            for (unsigned pump = 0; !inbox.empty(); ++pump) {
                for (const auto& receipt : inbox.pop(32)) {
                    lp::DeferredCommand command; command.kind = lp::CommandKind::activity;
                    command.day = receipt.day; command.units = receipt.units; command.activity = activity; command.rules = rules;
                    check(simulation.enqueue(1, command, std::chrono::milliseconds(0)), "Ordered event admission");
                }
                if (reload && pump == 0) {
                    lp::DeferredCheckpoint checkpoint;
                    std::vector<lp::Observation> receipts;
                    check(lp::decodeDeferred(lp::encodeDeferred(simulation.snapshot()), checkpoint), "Domain checkpoint");
                    check(lp::decodeObservations(lp::encodeObservations(inbox.snapshot()), receipts), "Pending inbox checkpoint");
                    check(simulation.restore(checkpoint) && inbox.restore(receipts), "Paired restoration");
                }
                if (!inbox.pendingFor(1)) {
                    lp::DeferredCommand advance; advance.day = day; advance.rules = rules;
                    lastAdvanceDay = day;
                    check(simulation.enqueue(1, advance, std::chrono::milliseconds(0)), "Idle after older receipts only");
                }
                day += 0.1;
            }
            check(simulation.waitIdle(std::chrono::seconds(5)), "Chronological work completes");
            auto expected = lp::initialState(0.99);
            for (unsigned i = 0; i < 100; ++i) expected = lp::trainActivity(expected, 0.99, 0.1, activity, rules);
            expected = lp::advance(expected, lastAdvanceDay, rules);
            expected.nutrition = lp::advanceNutrition(expected.nutrition, lastAdvanceDay, {});
            const auto result = simulation.state(1)->state;
            check(lp::encode(result) == lp::encode(expected), "Original quota/time preserved across partial inbox drains");
            return lp::encode(result);
        };
        check(chronological(false) == chronological(true), "Live/reloaded receipt backlog produces exact same state");
        // A blocked hit fans out to two actors. If either numerical queue is
        // full, keep the entire raw receipt (including its quota day) until both
        // commands fit. Save/reload while refused must neither lose nor repeat it.
        auto pressuredReceipts = [](bool reload) {
            lp::Deferred simulation({4, 8, 2, 64, true});
            lp::ObservationInbox inbox;
            const auto initial = lp::initialState(0.99);
            check(simulation.addActor(0x14, initial) && simulation.addActor(42, initial), "Pressure actors");
            lp::DeferredCommand filler; filler.day = 0.99;
            filler.nutrition.mode = lp::NutritionMode::standalone;
            check(simulation.enqueue(42, filler) && simulation.enqueue(42, filler), "Fill defender queue");
            lp::Activity melee; melee.weights[0] = 1; melee.energyPerUnit = 0.1;
            lp::Activity block; block.weights[5] = 1; block.energyPerUnit = 0.2;
            lp::Observation hit; hit.actor = 0x14; hit.target = 42; hit.blocked = true; hit.day = 0.99;
            lp::Observation api; api.kind = lp::ObservationKind::activity;
            api.actor = 42; api.activity = "smithing"; api.units = 0.25; api.day = 0.99;
            lp::Observation meal; meal.kind = lp::ObservationKind::food;
            meal.actor = 0x14; meal.source = 7; meal.day = 1.01;
            check(inbox.push(hit) && inbox.push(api) && inbox.push(meal), "Pressure receipts");
            auto commandsFor = [&](const lp::Observation& receipt) {
                auto command = filler; command.day = receipt.day;
                if (receipt.kind == lp::ObservationKind::hit) {
                    command.kind = lp::CommandKind::activity; command.units = 1; command.activity = block;
                    auto attack = command; attack.activity = melee;
                    return std::vector<lp::ActorCommand>{{receipt.target, command}, {receipt.actor, attack}};
                }
                command.kind = receipt.kind == lp::ObservationKind::food ? lp::CommandKind::food : lp::CommandKind::activity;
                command.units = receipt.units; command.activity = melee;
                return std::vector<lp::ActorCommand>{{receipt.actor, command}};
            };
            const auto original = lp::encodeDeferred(simulation.snapshot());
            const auto attempt = [&] { return inbox.consumeFront([&](const auto& receipt) {
                return simulation.enqueueBatch(commandsFor(receipt), std::chrono::milliseconds(0));
            }); };
            check(!attempt() && !attempt(), "Full defender refuses whole hit on repeated pumps");
            check(lp::encodeDeferred(simulation.snapshot()) == original && inbox.size() == 3 &&
                inbox.pendingFor(0x14) == 2 && inbox.pendingFor(42) == 2,
                "Refused hit changes neither actor and retains participant barriers");
            if (reload) {
                lp::DeferredCheckpoint checkpoint; std::vector<lp::Observation> receipts;
                check(lp::decodeDeferred(original, checkpoint) &&
                    lp::decodeObservations(lp::encodeObservations(inbox.snapshot()), receipts), "Pressure save decode");
                check(simulation.restore(checkpoint) && inbox.restore(receipts), "Pressure paired reload");
            }
            simulation.setCalculationPaused(false);
            check(simulation.waitIdle(std::chrono::seconds(5)), "Release initial pressure");
            for (unsigned tries = 0; !inbox.empty() && tries < 20; ++tries) {
                attempt();
                check(simulation.waitIdle(std::chrono::seconds(5)), "Release transient pressure");
            }
            check(inbox.empty() && !inbox.pendingFor(0x14) && !inbox.pendingFor(42), "Every receipt eventually acknowledged");
            auto fold = [](lp::State state, const lp::DeferredCommand& command) {
                auto next = command.kind == lp::CommandKind::activity ?
                    lp::trainActivity(state, command.day, command.units, command.activity, command.rules) :
                    lp::advance(state, command.day, command.rules);
                next.nutrition = lp::advanceNutrition(state.nutrition, command.day, command.nutrition, command.sample);
                if (command.kind == lp::CommandKind::activity) next.nutrition = lp::expendNutrition(next.nutrition,
                    command.day, command.units * command.activity.energyPerUnit, command.nutrition, command.sample);
                if (command.kind == lp::CommandKind::food) next.nutrition = lp::feedNutrition(next.nutrition,
                    command.day, command.units, command.nutrition, command.sample);
                return next;
            };
            auto player = initial; auto npc = fold(fold(initial, filler), filler);
            for (const auto& receipt : {hit, api, meal}) for (const auto& entry : commandsFor(receipt))
                (entry.id == 0x14 ? player : npc) = fold(entry.id == 0x14 ? player : npc, entry.command);
            check(lp::encode(simulation.state(0x14)->state) == lp::encode(player) &&
                lp::encode(simulation.state(42)->state) == lp::encode(npc),
                "Pressured hit/API/food match one chronological admission per actor exactly");
            return std::make_pair(lp::encode(player), lp::encode(npc));
        };
        check(pressuredReceipts(false) == pressuredReceipts(true), "Pressure retry and paired save have identical physiology");
        std::cout << "Selection truth table and actual application queue budgets/fairness/coalescing passed\n";
        return 0;
    } catch (const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}
