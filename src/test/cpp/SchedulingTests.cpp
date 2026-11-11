#include "living_physique/MorphQueue.hpp"
#include "living_physique/Observation.hpp"
#include "living_physique/SessionClock.hpp"
#include <iostream>
#include <set>
#include <stdexcept>

namespace {
void check(bool condition, const char* message) { if (!condition) throw std::runtime_error(message); }
}
int main() {
    try {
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
            check(lp::selected(scope, false, false) == bool(mask & 4), "Incidental NPC selection");
            check(lp::selected(scope, false, true) == bool(mask & 6), "All NPCs includes companions");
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
