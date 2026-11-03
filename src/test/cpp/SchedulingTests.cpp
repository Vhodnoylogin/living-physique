#include "living_physique/MorphQueue.hpp"
#include "living_physique/Observation.hpp"
#include <iostream>
#include <set>
#include <stdexcept>

namespace {
void check(bool condition, const char* message) { if (!condition) throw std::runtime_error(message); }
}
int main() {
    try {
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
        std::cout << "Selection truth table and actual application queue budgets/fairness/coalescing passed\n";
        return 0;
    } catch (const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}
