#include "living_physique/Deferred.hpp"
#include "living_physique/Observation.hpp"
#include "living_physique/PapyrusActivity.hpp"

#include <nlohmann/json.hpp>
#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <iostream>
#include <limits>
#include <stdexcept>

namespace {
void check(bool value, const char* message) { if (!value) throw std::runtime_error(message); }
lp::Observation hit(std::uint32_t actor = 0x14) {
    lp::Observation value;
    value.actor = actor;
    value.target = 0xFF000123;
    value.source = 0x12345;
    value.blocked = true;
    value.power = true;
    return value;
}
lp::Observation food() {
    lp::Observation value;
    value.kind = lp::ObservationKind::food;
    value.actor = 0x12345;
    value.source = 0x45678;
    value.day = 123.125;
    return value;
}
lp::Observation activity() {
    lp::Observation value;
    value.kind = lp::ObservationKind::activity;
    value.actor = 0x14;
    value.activity = "swim";
    value.units = 31.25;
    value.day = 123.125;
    return value;
}
void u32(std::vector<std::uint8_t>& bytes, std::uint32_t value) {
    for (unsigned shift = 0; shift < 32; shift += 8)
        bytes.push_back(static_cast<std::uint8_t>(value >> shift));
}
std::uint32_t checksum(std::span<const std::uint8_t> bytes) {
    std::uint32_t result = 2166136261u;
    for (auto byte : bytes) result = (result ^ byte) * 16777619u;
    return result;
}
std::vector<std::uint8_t> framed(std::string_view json, std::uint32_t schema = 1) {
    std::vector<std::uint8_t> result{'L', 'P', 'I', 'N'};
    u32(result, schema);
    u32(result, static_cast<std::uint32_t>(json.size()));
    result.insert(result.end(), json.begin(), json.end());
    u32(result, checksum(result));
    return result;
}
void rejected(const std::vector<std::uint8_t>& bytes) {
    std::vector<lp::Observation> result{food()};
    const auto original = result;
    check(!lp::decodeObservations(bytes, result), "Malformed record accepted");
    check(result == original, "Failed decode changed caller state");
}
void originProvenance() {
    const lp::ObservationOrigin human{lp::OriginState::eligible, 7, 0x13746};
    const lp::ObservationOrigin otherHuman{lp::OriginState::eligible, 8, 0x13746};
    const lp::ObservationOrigin wolf{lp::OriginState::ineligible, 7, 0xCDD84};
    check(lp::sameEligibleOrigin(human, human) && !lp::sameEligibleOrigin(wolf, wolf), "Only observed eligible human origins admit credit");
    check(!lp::eligible({}) && !lp::sameEligibleOrigin({}, human), "Unknown first-actor origin is rejected until observation");
    auto meal = food(); meal.actorOrigin = human;
    lp::ObservationInbox inbox;
    check(inbox.push(meal), "Observed human food receipt");
    const auto before = inbox.snapshot();
    check(!inbox.consumeFront([](const auto&) { return false; }) && inbox.snapshot() == before,
        "Backpressure retains the exact origin, time and FIFO");
    std::vector<lp::Observation> loaded;
    check(lp::decodeObservations(lp::encodeObservations(inbox.snapshot()), loaded) && loaded == before &&
        lp::sameEligibleOrigin(loaded[0].actorOrigin, human), "Eligible raw food survives save/load without losing provenance");
    auto action = activity(); action.actorOrigin = human;
    check(lp::decodeObservations(lp::encodeObservations(std::span{&action, 1}), loaded) && loaded[0] == action,
        "Eligible API activity survives save/load");
    {
        lp::ObservationInbox startingInbox;
        check(startingInbox.restore(before), "Restored eligible inbox exists before starting Views are rebound");
        const auto notify = [&](bool ready, bool starting, std::uint64_t callback, std::uint64_t current) {
            if (lp::mayInvalidateNotifiedOrigins(ready, starting, callback, current))
                startingInbox.invalidateOrigins(meal.actor);
        };
        notify(false, false, 4, 4); // Load staging, suspended or reverted: no active world.
        notify(false, true, 3, 4); // Callback retained from the preceding world.
        check(startingInbox.snapshot() == before, "Inactive and old-epoch notifications cannot touch a retained inbox");
        notify(false, true, 4, 4); // beginSession(false), before first startSession/tick.
        notify(false, true, 4, 4); // Delivered H-W-H notifications, still no View.
        check(lp::decodeObservations(lp::encodeObservations(startingInbox.snapshot()), loaded) &&
            !lp::sameEligibleOrigin(loaded[0].actorOrigin, human),
            "Starting-window notifications fence saved eligible credit before current human View can bind");
        check(startingInbox.restore(before), "Restore independent ready-window fixture");
        notify(true, false, 4, 4);
        check(!lp::sameEligibleOrigin(startingInbox.snapshot()[0].actorOrigin, human) &&
            !lp::mayInvalidateNotifiedOrigins(true, false, 3, 4), "Ready window still requires the current world epoch");
    }
    check(inbox.invalidateOrigins(meal.actor) == 1, "Race notification invalidates the pending participant");
    check(lp::decodeObservations(lp::encodeObservations(inbox.snapshot()), loaded) &&
        loaded[0].actorOrigin.state == lp::OriginState::invalidated && !lp::sameEligibleOrigin(loaded[0].actorOrigin, human),
        "Human-wolf-human delay and save cannot revive invalidated credit");
    unsigned credits{};
    check(inbox.consumeFront([&](const auto& receipt) { credits += lp::sameEligibleOrigin(receipt.actorOrigin, human); return true; }) &&
        credits == 0 && inbox.empty(), "Delayed stale food is acknowledged without credit after human return");
    meal.actorOrigin = wolf;
    check(!lp::sameEligibleOrigin(meal.actorOrigin, human), "Wolf-origin receipt never reclassifies from current human form");

    meal.actorOrigin = human;
    const auto remap = [](std::uint32_t& id) {
        if (!id) return true;
        if (id == 7) id = 0x03000007;
        else if (id == 0x13746) id = 0x03013746;
        else id += 0x03000000;
        return true;
    };
    check(remap(meal.actor) && remap(meal.source), "Existing receipt actor/source remap");
    lp::remapOrigin(meal.actorOrigin, remap);
    check(meal.actor == 0x03012345 && meal.source == 0x03045678 &&
        lp::sameEligibleOrigin(meal.actorOrigin, {lp::OriginState::eligible, 0x03000007, 0x03013746}),
        "Stable actor/base/race provenance follows form remapping");
    lp::remapOrigin(meal.actorOrigin, [](std::uint32_t&) { return false; });
    check(meal.actorOrigin.state == lp::OriginState::invalidated && lp::valid(meal.actorOrigin), "Missing remap invalidates instead of adopting a new actor form");

    auto blocked = hit(); blocked.actorOrigin = human; blocked.targetOrigin = otherHuman;
    inbox.clear(); check(inbox.push(blocked), "Two eligible blocked-hit participants");
    const auto blockedBefore = inbox.snapshot();
    check(!inbox.consumeFront([](const auto&) { return false; }) && inbox.snapshot() == blockedBefore &&
        inbox.pendingFor(blocked.actor) == 1 && inbox.pendingFor(blocked.target) == 1, "Blocked-hit batch refusal retains both origins atomically");
    check(inbox.invalidateOrigins(blocked.actor) == 1 && !lp::sameEligibleOrigin(inbox.snapshot()[0].actorOrigin, human) &&
        lp::sameEligibleOrigin(inbox.snapshot()[0].targetOrigin, otherHuman), "A changed attacker cannot erase the valid defender's origin");
    unsigned attackerCredits{}, defenderCredits{};
    check(inbox.consumeFront([&](const auto& receipt) {
        attackerCredits += lp::sameEligibleOrigin(receipt.actorOrigin, human);
        defenderCredits += lp::sameEligibleOrigin(receipt.targetOrigin, otherHuman); return true;
    }) && attackerCredits == 0 && defenderCredits == 1 && !inbox.pendingFor(blocked.target), "Only still-eligible participant receives one credit");
    inbox.restore(blockedBefore);
    inbox.clear(); // Runtime's existing world invalidation/revert boundary.
    check(inbox.empty() && !inbox.pendingFor(blocked.actor), "World revert cannot retain an old pending form witness");
    auto current = human;
    lp::invalidate(current); // Successful config replacement clears cached View admissibility.
    check(!lp::eligible(current) && !lp::sameEligibleOrigin(human, current), "New config needs a new safe observation; no cached eligible replay");
    current = human;
    check(lp::sameEligibleOrigin(human, current), "Refused config replacement preserves prior eligible witness");

    const auto legacy = framed("[[1,74565,0,284280,false,false,false,\"\",1,123.125]]");
    check(lp::decodeObservations(legacy, loaded) && loaded[0].actorOrigin.state == lp::OriginState::unknown &&
        !lp::sameEligibleOrigin(loaded[0].actorOrigin, human), "Legacy v1 decodes explicitly unknown rather than inventing human origin");
    const std::vector<lp::Observation> example{blocked};
    const auto encoded = lp::encodeObservations(example);
    const auto json = nlohmann::json::parse(std::string(encoded.begin() + 12, encoded.end() - 4));
    for (const auto& bad : {nlohmann::json::array({4, 7, 0x13746}), nlohmann::json::array({1, 0, 0x13746}),
            nlohmann::json::array({0, 7, 0x13746}), nlohmann::json::array({1, -1, 0x13746}),
            nlohmann::json::array({1, 7, 4294967296ULL}), nlohmann::json::array({1, 7})}) {
        auto changed = json; changed[0][10] = bad; rejected(framed(changed.dump(), lp::observationSchemaVersion));
    }
}
void frozenFoodSampling() {
    const lp::SurvivalSample hungry{true, true, 0.4, 0.08};
    const lp::SurvivalSample fed{true, true, 0, 0.08};
    const lp::SurvivalSample unavailable{false, true, 0, 0.08};
    const lp::SurvivalSample disabled{true, false, 0, 0.08};
    const lp::SurvivalSample unknownMode{false, false, 0, 0.08, false};
    const lp::ObservationOrigin human{lp::OriginState::eligible, 7, 0x13746};
    const lp::NutritionState initial{0.25, 123.125};
    lp::NutritionRules rules; rules.mode = lp::NutritionMode::survival;
    const auto onePortion = rules.foodPortion / rules.basalPerDay / rules.reserveDays;
    // This fake provider changes before numerical capacity returns. Physiology
    // runs only on successful admission, using the receipt's first safe sample.
    for (const auto first : {hungry, fed, unavailable, disabled, unknownMode}) {
        lp::ObservationInbox live;
        auto meal = food(); meal.actorOrigin = human;
        check(live.push(meal), "Sampled food fixture admission");
        auto provider = first;
        unsigned providerReads{}, creditedMeals{};
        auto prepare = [&](lp::ObservationInbox& inbox, bool capacity, lp::NutritionState& state) {
            return inbox.consumeFront([&](const lp::Observation& receipt) {
                if (!receipt.foodSample) { ++providerReads; check(inbox.freezeFoodSample(provider), "First food sample freeze"); }
                check(receipt.foodSample == first, "Preparation uses the first provider sample");
                if (!capacity) return false;
                state = lp::feedNutrition(state, receipt.day, rules.foodPortion, rules, *receipt.foodSample);
                ++creditedMeals;
                return true;
            });
        };
        auto liveState = initial;
        check(!prepare(live, false, liveState) && liveState.reserve == initial.reserve && !creditedMeals,
            "Refused preparation cannot feed physiology");
        auto frozen = live.snapshot();
        check(frozen.size() == 1 && frozen[0].foodSample == first, "Refusal retains first sample");
        auto untouched = frozen[0]; untouched.foodSample.reset();
        check(untouched == meal && live.pendingFor(meal.actor) == 1 && live.size() == 1,
            "Freezing changes no day, origin, FIFO length or participant count");
        provider = first == fed ? hungry : fed;
        check(live.freezeFoodSample(provider) && live.snapshot() == frozen,
            "Explicit repeated freeze never overwrites any valid first sample");
        check(!prepare(live, false, liveState) && live.snapshot() == frozen && providerReads == 1,
            "Changed provider and repeated refusal retain the original decision");
        std::vector<lp::Observation> loaded;
        check(lp::decodeObservations(lp::encodeObservations(frozen), loaded) && loaded == frozen,
            "Frozen sample survives LPIN roundtrip");
        lp::ObservationInbox restored;
        check(restored.restore(loaded) && restored.pendingFor(meal.actor) == 1, "Frozen food restore preserves participant count");
        auto loadedState = initial;
        check(prepare(live, true, liveState) && prepare(restored, true, loadedState), "Both continuation paths admit exactly one meal");
        const auto expected = first == fed ? initial.reserve + onePortion : initial.reserve;
        check(std::abs(liveState.reserve - expected) <= 1e-12 && liveState.reserve == loadedState.reserve,
            "Admission timing and save/load cannot change the sampled meal gate");
        check(!prepare(live, true, liveState) && !prepare(restored, true, loadedState) && creditedMeals == 2 &&
            providerReads == 1 && !live.pendingFor(meal.actor) && !restored.pendingFor(meal.actor),
            "Acknowledged meal is never fed twice and retry never rereads provider");
        lp::ObservationInbox invalidated;
        check(invalidated.restore(frozen) && invalidated.invalidateOrigins(meal.actor) == 1 &&
            invalidated.snapshot()[0].foodSample == first && !lp::sameEligibleOrigin(invalidated.snapshot()[0].actorOrigin, human),
            "Origin invalidation preserves sample without restoring food eligibility");
    }
    {
        lp::ObservationInbox inbox;
        check(!inbox.freezeFoodSample(fed) && inbox.empty(), "Empty FIFO cannot freeze food sample");
        check(inbox.push(hit()) && inbox.push(food()), "Nonfood-head fixture");
        const auto before = inbox.snapshot();
        check(!inbox.freezeFoodSample(fed) && inbox.snapshot() == before && inbox.pendingFor(0x14) == 1 &&
            inbox.pendingFor(0xFF000123) == 1 && inbox.pendingFor(food().actor) == 1,
            "Freeze cannot skip a nonfood head or mutate participants");
        (void)inbox.pop(1);
        const auto unsampled = inbox.snapshot();
        for (const auto invalid : {lp::SurvivalSample{true, true, -0.1, 0.08},
                lp::SurvivalSample{true, true, 1.1, 0.08}, lp::SurvivalSample{true, true, 0, 1},
                lp::SurvivalSample{true, true, std::numeric_limits<double>::quiet_NaN(), 0.08},
                lp::SurvivalSample{true, true, 0, 0.08, false}}) {
            check(!inbox.freezeFoodSample(invalid) && inbox.snapshot() == unsampled,
                "Invalid input cannot freeze or mutate an unsampled food head");
            auto bad = food(); bad.foodSample = invalid;
            check(!lp::valid(bad) && !inbox.push(bad), "Invalid food sample cannot enter inbox");
        }
        check(inbox.freezeFoodSample(fed), "Freeze valid sample after rejected inputs");
        const auto sampled = inbox.snapshot();
        check(!inbox.freezeFoodSample({true, true, 0, std::numeric_limits<double>::infinity()}) && inbox.snapshot() == sampled,
            "Invalid retry input cannot alter an already frozen food sample");
        auto bad = hit(); bad.foodSample = fed;
        check(!lp::valid(bad) && !inbox.push(bad), "Hit cannot carry food sample");
        bad = activity(); bad.foodSample = fed;
        check(!lp::valid(bad) && !inbox.push(bad), "API activity cannot carry food sample");
        auto off = rules; off.mode = lp::NutritionMode::off;
        check(lp::feedNutrition(initial, initial.day, off.foodPortion, off, *sampled[0].foodSample).reserve == initial.reserve,
            "Frozen sample cannot enable food credit under off rules");
    }
    {
        lp::ObservationInbox inbox;
        auto meal = food(); meal.actorOrigin = human;
        check(inbox.push(meal), "Freeze-then-throw fixture admission");
        bool threw{};
        try {
            inbox.consumeFront([&](const lp::Observation&) -> bool {
                check(inbox.freezeFoodSample(fed), "First sample freezes before failed preparation");
                throw std::runtime_error("preparation failed after sample freeze");
            });
        } catch (const std::runtime_error&) { threw = true; }
        auto expected = meal; expected.foodSample = fed;
        check(threw && inbox.snapshot() == std::vector{expected} && inbox.pendingFor(meal.actor) == 1,
            "Preparation exception retains frozen sample, original origin/day and participant count");
        check(inbox.freezeFoodSample(hungry) && inbox.snapshot() == std::vector{expected},
            "Retry after exception cannot replace the first provider sample");
    }
    auto meal = food(); meal.actorOrigin = human; meal.foodSample = fed;
    const auto bytes = lp::encodeObservations(std::span{&meal, 1});
    const auto json = nlohmann::json::parse(std::string(bytes.begin() + 12, bytes.end() - 4));
    for (const auto& invalid : {nlohmann::json::object(), nlohmann::json::array(),
            nlohmann::json::array({true, true, 0, 0.08}), nlohmann::json::array({true, true, 0, 0.08, true, 0}),
            nlohmann::json::array({1, true, 0, 0.08, true}), nlohmann::json::array({true, 1, 0, 0.08, true}),
            nlohmann::json::array({true, true, 0, 0.08, 1}), nlohmann::json::array({true, true, true, 0.08, true}),
            nlohmann::json::array({true, true, 0, "0.08", true}), nlohmann::json::array({true, true, -1, 0.08, true}),
            nlohmann::json::array({true, true, 2, 0.08, true}), nlohmann::json::array({true, true, 0, 1, true}),
            nlohmann::json::array({true, true, 0, 0.08, false})}) {
        auto bad = json; bad[0][12] = invalid; rejected(framed(bad.dump(), lp::observationSchemaVersion));
    }
    auto nonfood = json; nonfood[0][0] = 0; nonfood[0][3] = 0;
    rejected(framed(nonfood.dump(), lp::observationSchemaVersion));
    nonfood = json; nonfood[0][0] = 2; nonfood[0][3] = 0; nonfood[0][7] = "smithing";
    rejected(framed(nonfood.dump(), lp::observationSchemaVersion));
    auto v3 = json; v3[0].erase(v3[0].begin() + 13);
    std::vector<lp::Observation> migrated;
    check(lp::decodeObservations(framed(v3.dump(), 3), migrated) && migrated == std::vector{meal},
        "LPIN v3 preserves its frozen sample while leaving food rules unassigned");
    auto v2 = v3; v2[0].erase(v2[0].begin() + 12);
    auto unsampledMeal = meal; unsampledMeal.foodSample.reset();
    check(lp::decodeObservations(framed(v2.dump(), 2), migrated) && migrated == std::vector{unsampledMeal},
        "LPIN v2 migration preserves origins and awaits first food sample");
    lp::ObservationInbox legacy;
    check(legacy.restore(migrated) && legacy.freezeFoodSample(hungry) && legacy.snapshot()[0].foodSample == hungry,
        "Migrated v2 food freezes on later safe preparation");
    auto v1 = v2; v1[0].erase(v1[0].begin() + 10, v1[0].end());
    check(lp::decodeObservations(framed(v1.dump(), 1), migrated) && !migrated[0].foodSample &&
        migrated[0].actorOrigin.state == lp::OriginState::unknown && !lp::sameEligibleOrigin(migrated[0].actorOrigin, human),
        "LPIN v1 remains unsampled and excluded for unknown provenance");
    auto nullSample = v3; nullSample[0][12] = nullptr;
    check(lp::decodeObservations(framed(nullSample.dump(), 3), migrated) && migrated == std::vector{unsampledMeal},
        "LPIN v3 allows a not-yet-sampled food receipt");
}

void capturedFoodRules() {
    using namespace std::chrono_literals;
    const lp::NutritionRules survival{lp::NutritionMode::survival, 2, 8, 1.5, 4};
    const lp::NutritionRules standalone{lp::NutritionMode::standalone, 4, 5, 2.5, 6};
    const lp::NutritionRules off{lp::NutritionMode::off, 6, 10, 0.5, 2};
    const lp::SurvivalSample fed{true, true, 0.05, 0.08};
    const lp::SurvivalSample hungry{true, true, 0.145, 0.08};
    const lp::SurvivalSample unavailable{false, true, 0, 0.08};
    struct Case {
        lp::NutritionRules original, later;
        lp::SurvivalSample first, laterSample;
        double credit;
    };
    const Case cases[]{
        {survival, standalone, hungry, fed, 0},
        {survival, off, fed, hungry, 1.5 / 2 / 8},
        {standalone, survival, unavailable, hungry, 2.5 / 4 / 5},
    };
    auto meal = food();
    meal.actorOrigin = {lp::OriginState::eligible, 7, 0x13746};
    auto initial = lp::initialState(meal.day);
    initial.nutrition.reserve = 0.25;
    for (const auto& test : cases) {
        const auto reserveWithRestoredMode =
            lp::feedNutrition(initial.nutrition, meal.day, test.later.foodPortion, test.later, test.first).reserve;
        check(std::abs(reserveWithRestoredMode - (initial.nutrition.reserve + test.credit)) > 1e-6,
            "Fixture must distinguish the original meal rules from the restored mode");
        meal.foodRules = test.original;
        for (const bool preparedBeforeSave : {false, true}) {
            lp::Deferred simulation({.maxEventsPerActor = 1, .calculationPaused = true});
            lp::DeferredCommand earlier;
            earlier.day = meal.day;
            earlier.nutrition = test.original;
            earlier.sample = test.first;
            check(simulation.addActor(meal.actor, initial, true, 7) &&
                simulation.enqueue(meal.actor, earlier, 0ms), "Numerical queue pressure fixture");
            lp::ObservationInbox inbox;
            check(inbox.push(meal), "Capture raw meal under its original nutrition rules");
            auto expectedReceipt = meal;
            if (preparedBeforeSave) {
                check(!inbox.consumeFront([&](const auto&) {
                    auto command = earlier;
                    check(inbox.prepareFood(command) && command.nutrition == test.original &&
                        command.sample == test.first && command.kind == lp::CommandKind::food &&
                        command.units == test.original.foodPortion, "Prepare the meal before numerical refusal");
                    return simulation.enqueue(meal.actor, command, 0ms);
                }), "Full numerical queue must retain the prepared raw receipt");
                expectedReceipt.foodSample = test.first;
            }
            const auto inboxBytes = lp::encodeObservations(inbox.snapshot());
            lp::DeferredCheckpoint checkpoint;
            std::vector<lp::Observation> receipts;
            check(lp::decodeDeferred(lp::encodeDeferred(simulation.snapshot()), checkpoint) &&
                lp::decodeObservations(inboxBytes, receipts, lp::observationSchemaVersion) &&
                receipts == std::vector{expectedReceipt}, "Restore the original food context and optional preparation sample");
            check(!lp::decodeObservations(inboxBytes, receipts, 3) && receipts == std::vector{expectedReceipt},
                "SKSE LPIN version must identify the matching payload without replacing decoded observations");
            lp::ObservationInbox loaded;
            check(simulation.restore(checkpoint) && loaded.restore(receipts), "Restore both co-save queues");
            simulation.setCalculationPaused(false);
            check(simulation.waitIdle(5s), "Saved numerical prefix settles without consuming the raw meal");
            check(loaded.consumeFront([&](const auto& receipt) {
                auto command = earlier;
                command.day = receipt.day;
                command.nutrition = test.later;
                command.sample = preparedBeforeSave ? test.laterSample : test.first;
                check(loaded.prepareFood(command) && command.nutrition == test.original &&
                    command.sample == test.first && command.kind == lp::CommandKind::food &&
                    command.units == test.original.foodPortion && command.day == meal.day,
                    "Raw meal uses its captured coefficients and first real sample after restoring under a different mode");
                return simulation.enqueue(meal.actor, command, 0ms);
            }) && loaded.empty() && simulation.waitIdle(5s), "Restored raw meal commits once");
            const auto player = simulation.snapshot().actors.front();
            check(player.committedSequence == 2 && player.pending.empty() && player.state.day == meal.day &&
                player.observation == test.first &&
                std::abs(player.state.nutrition.reserve - (initial.nutrition.reserve + test.credit)) <= 1e-12,
                "Numerical replay preserves hungry, surplus and standalone food decisions despite a different restored mode");
        }
    }

    meal.foodRules = survival;
    const auto bytes = lp::encodeObservations(std::span{&meal, 1});
    const auto json = nlohmann::json::parse(std::string(bytes.begin() + 12, bytes.end() - 4));
    for (const auto& invalid : {nlohmann::json::object(), nlohmann::json::array({2, 2, 8, 1.5}),
            nlohmann::json::array({2, 2, 8, 1.5, 4, 0}), nlohmann::json::array({2.0, 2, 8, 1.5, 4}),
            nlohmann::json::array({-1, 2, 8, 1.5, 4}), nlohmann::json::array({4, 2, 8, 1.5, 4}),
            nlohmann::json::array({true, 2, 8, 1.5, 4}), nlohmann::json::array({2, true, 8, 1.5, 4}),
            nlohmann::json::array({2, 0, 8, 1.5, 4}), nlohmann::json::array({2, 2, 0, 1.5, 4}),
            nlohmann::json::array({2, 2, 8, 0, 4}), nlohmann::json::array({2, 2, 8, 1.5, 1})}) {
        auto bad = json;
        bad[0][13] = invalid;
        rejected(framed(bad.dump(), lp::observationSchemaVersion));
    }
    auto nonfood = activity();
    nonfood.foodRules = survival;
    check(!lp::valid(nonfood), "Only a food receipt may carry food rules");
    auto nonfoodWire = json;
    nonfoodWire[0][0] = 0;
    rejected(framed(nonfoodWire.dump(), lp::observationSchemaVersion));

    auto legacyJson = json;
    legacyJson[0].erase(legacyJson[0].begin() + 13);
    std::vector<lp::Observation> legacy;
    lp::ObservationInbox inbox;
    check(lp::decodeObservations(framed(legacyJson.dump(), 3), legacy, 3) &&
        !legacy.front().foodRules && inbox.restore(legacy), "Legacy LPIN3 carries no food rules");
    check(!inbox.consumeFront([&](const auto&) {
        lp::DeferredCommand command;
        command.nutrition = standalone;
        command.sample = hungry;
        check(inbox.prepareFood(command) && command.nutrition == standalone, "Legacy uses current rules on first preparation");
        return false;
    }), "Legacy first preparation can be refused by the numerical queue");
    check(inbox.consumeFront([&](const auto& receipt) {
        lp::DeferredCommand command;
        command.nutrition = off;
        command.sample = fed;
        return receipt.foodRules == standalone && inbox.prepareFood(command) && command.nutrition == standalone &&
            command.units == standalone.foodPortion && command.sample == hungry;
    }), "Legacy retries retain the first preparation rules and sample together");
}

void foodGateAndRefreshOrder() {
    using namespace std::chrono_literals;
    constexpr double mealDay = 10;
    const lp::NutritionRules rules{lp::NutritionMode::survival};
    const lp::SurvivalSample hungry{true, true, 0.8, 0.08};
    const lp::SurvivalSample fed{true, true, 0.05, 0.08};
    const lp::SurvivalSample disabled{true, false, 0.782, 0.08};
    const lp::ObservationOrigin human{lp::OriginState::eligible, 7, 0x13746};
    const auto boundary = [&](double day, const lp::SurvivalSample& sample) {
        lp::DeferredCommand command;
        command.day = day;
        command.nutrition = rules;
        command.sample = sample;
        return command;
    };
    const auto initial = lp::initialState(mealDay);
    auto meal = food();
    meal.actor = lp::playerActorId;
    meal.day = mealDay;
    meal.actorOrigin = human;
    meal.foodRules = rules;
    auto earlierHit = hit(meal.actor);
    earlierHit.day = 11;
    earlierHit.blocked = false;
    earlierHit.power = false;
    earlierHit.actorOrigin = human;
    struct Case { lp::SurvivalSample frozen; double refreshDay; bool earlierHit; };
    for (const auto& test : std::array{Case{hungry, 10, false}, Case{fed, 10, false},
                                     Case{hungry, 12, false}, Case{hungry, 12, true}}) {
        lp::Deferred simulation({.maxEventsPerActor = 2, .calculationPaused = true});
        const auto prefix = boundary(mealDay, test.frozen);
        check(simulation.addActor(meal.actor, initial, true, 7) && simulation.enqueue(meal.actor, prefix, 0ms) &&
            simulation.enqueue(meal.actor, prefix, 0ms), "Fill the numerical queue before food preparation");
        lp::ObservationInbox inbox;
        check(inbox.push(meal) && (!test.earlierHit || inbox.push(earlierHit)), "Keep the raw chronological food and hit receipts");
        check(!inbox.consumeFront([&](const auto&) {
            auto command = prefix;
            check(inbox.prepareFood(command) && command.sample == test.frozen &&
                !inbox.canRefreshFoodSurvival(command, prefix), "Freeze the first read without adding a duplicate sample");
            return simulation.enqueue(meal.actor, command, 0ms);
        }), "Numerical refusal retains the meal with its frozen sample");

        lp::DeferredCheckpoint checkpoint;
        std::vector<lp::Observation> receipts;
        check(lp::decodeDeferred(lp::encodeDeferred(simulation.snapshot()), checkpoint) &&
            lp::decodeObservations(lp::encodeObservations(inbox.snapshot()), receipts, lp::observationSchemaVersion) &&
            receipts.size() == (test.earlierHit ? 2 : 1) && receipts.front().foodSample == test.frozen &&
            simulation.restore(checkpoint) && inbox.restore(receipts), "Restore the exact prepared meal and any historical hit");
        simulation.setCalculationPaused(false);
        check(simulation.waitIdle(5s), "Settle only the numerical prefix");
        const auto fresh = boundary(test.refreshDay, disabled);
        const auto admitMeal = [&](const lp::Observation& receipt) {
            auto command = boundary(receipt.day, fresh.sample);
            check(inbox.prepareFood(command) && command.kind == lp::CommandKind::food && command.sample == test.frozen &&
                command.day == mealDay, "First meal gate and day survive retry and reload");
            check(inbox.canRefreshFoodSurvival(command, fresh) == !test.earlierHit,
                "A fresh provider read can follow food only if it cannot overtake a same-player receipt");
            if (test.earlierHit) return simulation.enqueue(meal.actor, command, 0ms);
            const std::array batch{lp::ActorCommand{meal.actor, command}, lp::ActorCommand{meal.actor, fresh}};
            return simulation.enqueueBatch(batch, 0ms);
        };

        simulation.setCalculationPaused(true);
        if (!test.earlierHit) {
            check(simulation.enqueue(meal.actor, prefix, 0ms) && !inbox.consumeFront(admitMeal) &&
                simulation.state(meal.actor)->pending == 1 && inbox.snapshot() == receipts,
                "With only one free slot, neither the meal nor its fresh sample may commit");
            simulation.setCalculationPaused(false);
            check(simulation.waitIdle(5s), "Release the last slot for the full meal batch");
            simulation.setCalculationPaused(true);
        }
        check(inbox.consumeFront(admitMeal), "Admit the meal or the complete meal and refresh");
        const auto queued = simulation.snapshot().actors.front().pending;
        check(queued.size() == (test.earlierHit ? 1 : 2) && queued.front().kind == lp::CommandKind::food &&
            queued.front().sample == test.frozen && queued.front().day == mealDay &&
            (test.earlierHit || (queued.back().kind == lp::CommandKind::advance && queued.back().sample == disabled &&
                                queued.back().day == test.refreshDay)),
            "The original meal and the current advance remain distinct ordered commands");
        simulation.setCalculationPaused(false);
        check(simulation.waitIdle(5s), "Settle the historical food at its own date");

        auto expected = lp::feedNutrition(initial.nutrition, mealDay, rules.foodPortion, rules, test.frozen);
        constexpr auto arms = static_cast<std::size_t>(lp::Region::arms);
        constexpr auto legs = static_cast<std::size_t>(lp::Region::legs);
        if (test.earlierHit) {
            check(inbox.pendingFor(meal.actor) == 1 && simulation.state(meal.actor)->tailDay == mealDay,
                "A later fresh read must leave the older hit admissible at its original date");
            check(inbox.consumeFront([&](const auto& receipt) {
                check(receipt == earlierHit, "Process the original raw hit before refreshing the provider sample");
                auto historical = boundary(receipt.day, disabled);
                historical.kind = lp::CommandKind::activity;
                historical.units = 1;
                historical.activity.weights[arms] = 1;
                historical.activity.energyPerUnit = 0.4;
                expected = lp::advanceNutrition(expected, receipt.day, rules, test.frozen);
                expected = lp::expendNutrition(expected, receipt.day, historical.activity.energyPerUnit, rules, disabled);
                return simulation.enqueue(meal.actor, historical, 0ms);
            }) && inbox.empty() && simulation.enqueue(meal.actor, fresh, 0ms) && simulation.waitIdle(5s),
                "Advance to the fresh sample only after the intervening hit");
        }
        check(inbox.empty(), "No raw food or activity remains after provider refresh");
        expected = lp::advanceNutrition(expected, fresh.day, rules, test.earlierHit ? disabled : test.frozen);
        check(lp::decodeDeferred(lp::encodeDeferred(simulation.snapshot()), checkpoint) &&
            checkpoint.actors.size() == 1 && checkpoint.actors.front().observation == disabled &&
            checkpoint.actors.front().state.day == fresh.day &&
            std::abs(checkpoint.actors.front().state.nutrition.reserve - expected.reserve) <= 1e-12 &&
            checkpoint.actors.front().committedSequence == 5 && simulation.restore(checkpoint),
            "Persist the fresh held sample, the original meal result and any historical activity exactly once");
        auto exercise = boundary(fresh.day + 1, disabled);
        exercise.kind = lp::CommandKind::activity;
        exercise.units = 2;
        exercise.activity.weights[legs] = 1;
        exercise.activity.energyPerUnit = 0.25;
        check(simulation.enqueue(meal.actor, exercise, 0ms) && simulation.waitIdle(5s), "First exercise after refreshing the held sample");
        const auto final = simulation.snapshot().actors.front();
        check(final.committedSequence == 6 && final.state.nutrition.day == exercise.day &&
            final.state.regions[legs].dailyLoad > 0 && (final.state.regions[arms].condition > 0) == test.earlierHit &&
            std::abs(final.state.nutrition.reserve - expected.reserve) <= 1e-12,
            "Disabled provider keeps the reserve through the next interval and exercise while regional training still applies");
    }
}
}

int main() {
    try {
        originProvenance();
        frozenFoodSampling();
        capturedFoodRules();
        foodGateAndRefreshOrder();
        {
            lp::Settings settings;
            settings.activities.emplace("smithing", lp::Activity{});
            settings.activities.emplace("powerAttack", lp::Activity{});
            check(lp::papyrusActivityName(settings, "Smithing") == "smithing" &&
                lp::papyrusActivityName(settings, "SMITHING") == "smithing" &&
                lp::papyrusActivityName(settings, "powerattack") == "powerAttack", "Resolve interned Papyrus activity to authored spelling");
            auto receipt = activity();
            receipt.activity = lp::papyrusActivityName(settings, "Smithing");
            receipt.units = 100.0;
            lp::ObservationInbox activities;
            check(activities.push(receipt), "Valid smithing units accepted");
            std::vector<lp::Observation> saved;
            check(lp::decodeObservations(lp::encodeObservations(activities.snapshot()), saved) &&
                saved.size() == 1 && settings.activities.contains(saved.front().activity), "Restored receipt resolves through exact numerical lookup");
            settings.activities.emplace("SMITHING", lp::Activity{});
            check(lp::papyrusActivityName(settings, "smithing").empty() && lp::papyrusActivityName(settings, "other").empty(),
                "Ambiguous and unknown Papyrus names must not target any activity");
        }
        std::vector<lp::Observation> sample{hit(), food(), hit(), activity()};
        sample[1].foodSample = lp::SurvivalSample{true, true, 0.4, 0.08};
        check(std::all_of(sample.begin(), sample.end(), [](const auto& value) { return lp::valid(value); }),
            "Valid fixture rejected");
        lp::ObservationInbox inbox;
        for (const auto& value : sample) check(inbox.push(value), "Receipt admission failed");
        check(inbox.pendingFor(0x14) == 3 && inbox.pendingFor(0xFF000123) == 2 &&
            inbox.pendingFor(0x12345) == 1 && !inbox.pendingFor(0) && !inbox.pendingFor(99),
            "Count both hit participants and repeated actor receipts");
        check(inbox.pop(0).empty() && inbox.size() == 4, "Zero drain mutated inbox");
        const auto first = inbox.pop(2);
        check(first == std::vector<lp::Observation>(sample.begin(), sample.begin() + 2), "FIFO drain order");
        check(inbox.snapshot() == std::vector<lp::Observation>(sample.begin() + 2, sample.end()), "Snapshot order");
        check(inbox.pendingFor(0x14) == 2 && inbox.pendingFor(0xFF000123) == 1 && !inbox.pendingFor(0x12345),
            "FIFO drain decrements participant counts");
        check(inbox.restore(sample), "Inbox restore failed");
        check(inbox.snapshot() == sample, "Restore must replace, not append");
        check(inbox.pendingFor(0x14) == 3 && inbox.pendingFor(0xFF000123) == 2 && inbox.pendingFor(0x12345) == 1,
            "Restore rebuilds counts without adding old counts");
        check(inbox.pop(std::numeric_limits<std::size_t>::max()) == sample && inbox.empty(), "Bounded oversized drain");
        check(!inbox.pendingFor(0x14) && !inbox.pendingFor(0xFF000123) && !inbox.pendingFor(0x12345),
            "Complete drain removes participant counts");

        {
            lp::ObservationInbox retry;
            check(retry.restore(sample), "Retry fixture");
            const auto original = retry.snapshot();
            for (unsigned attempt = 0; attempt < 3; ++attempt) {
                check(!retry.consumeFront([&](const auto& receipt) {
                    check(receipt == sample.front(), "Retry always sees the original FIFO head"); return false;
                }), "Refusal not acknowledged");
                check(retry.snapshot() == original && retry.pendingFor(0x14) == 3 &&
                    retry.pendingFor(0xFF000123) == 2, "Refusal preserves receipt and both participants");
            }
            bool threw{};
            try {
                retry.consumeFront([](const auto&) -> bool { throw std::runtime_error("failed preparation"); });
            } catch (const std::runtime_error&) { threw = true; }
            check(threw, "Consumer exception did not escape");
            check(retry.snapshot() == original, "Preparation exception preserves original receipt");
            check(retry.consumeFront([](const auto&) { return true; }) && retry.size() == 3 &&
                retry.pendingFor(0x14) == 2 && retry.pendingFor(0xFF000123) == 1,
                "Success acknowledges exactly one receipt and both participant counts");
            retry.clear();
            bool called{};
            check(!retry.consumeFront([&](const auto&) { called = true; return true; }) && !called,
                "Empty inbox never invokes consumer");
        }

        {
            lp::ObservationInbox participants;
            auto self = hit(77); self.target = 77;
            auto targetOnly = hit(0); targetOnly.target = 88;
            auto actorOnly = hit(99); actorOnly.target = 0;
            check(participants.push(self) && participants.push(self) && participants.push(targetOnly) &&
                participants.push(actorOnly), "Participant fixture admission");
            check(participants.pendingFor(77) == 2 && participants.pendingFor(88) == 1 &&
                participants.pendingFor(99) == 1 && !participants.pendingFor(0),
                "Self-hit counted once per receipt, zero IDs excluded");
            (void)participants.pop(1);
            check(participants.pendingFor(77) == 1, "Self-hit drain decrements exactly once");
            const auto receipts = participants.snapshot();
            participants.clear();
            check(!participants.pendingFor(77) && !participants.pendingFor(88) && !participants.pendingFor(99),
                "Clear resets every participant count");
            std::vector<lp::Observation> decoded;
            check(lp::decodeObservations(lp::encodeObservations(receipts), decoded) && participants.restore(decoded),
                "Participant clear/load restore");
            check(participants.pendingFor(77) == 1 && participants.pendingFor(88) == 1 && participants.pendingFor(99) == 1,
                "Load restores receipt counts for both participants");
        }

        {
            lp::ObservationInbox continuing;
            auto stamped = food(); stamped.day = 3.5;
            check(continuing.push(hit()) && continuing.push(stamped) && continuing.push(activity()),
                "Mixed timestamp fixture admission");
            check(continuing.stampUnassigned(3.99), "Checkpoint timestamp assignment");
            const auto saved = continuing.snapshot();
            check(saved[0].day == 3.99 && saved[1].day == 3.5 && saved[2].day == 123.125,
                "Stamp only previously unstamped originals");
            std::vector<lp::Observation> loaded;
            check(lp::decodeObservations(lp::encodeObservations(saved), loaded), "Timestamp checkpoint decode");
            lp::ObservationInbox restored;
            check(restored.restore(loaded), "Timestamp checkpoint restore");
            // Drain occurs after midnight. Re-stamping at the later observation
            // time must not change the quota day of either continuation path.
            check(continuing.stampUnassigned(4.25) && restored.stampUnassigned(4.25), "Next-day timestamp assignment");
            check(continuing.pop(1024) == restored.pop(1024),
                "Live next-day drain must exactly match loading the saved timestamps");
            const std::vector<lp::Observation> mixed{hit(), stamped};
            check(continuing.restore(mixed), "Invalid timestamp fixture restore");
            for (const auto invalidDay : {-1.0, -0.1, std::numeric_limits<double>::quiet_NaN(),
                std::numeric_limits<double>::infinity(), 9223372036854775808.0}) {
                check(!continuing.stampUnassigned(invalidDay), "Invalid stamp day accepted");
                check(continuing.snapshot() == mixed, "Invalid stamp must leave all receipt times unchanged");
            }
            continuing.clear();
            check(continuing.stampUnassigned(0.0) && continuing.empty(), "Empty timestamp assignment");
        }

        auto bytes = lp::encodeObservations(sample);
        check(bytes[0] == 'L' && bytes[4] == 4 && bytes[5] == 0 && bytes[6] == 0 && bytes[7] == 0,
            "Little-endian schema header");
        std::vector<lp::Observation> roundTrip;
        check(lp::decodeObservations(bytes, roundTrip) && roundTrip == sample,
            "Roundtrip must preserve duplicate hits, order, fractional day and unstamped day");
        for (std::size_t index = 0; index < bytes.size(); ++index) {
            auto corrupt = bytes;
            corrupt[index] ^= 1;
            rejected(corrupt);
        }
        for (std::size_t length = 0; length < bytes.size(); ++length)
            rejected(std::vector<std::uint8_t>(bytes.begin(), bytes.begin() + length));
        auto trailing = bytes;
        trailing.push_back(0);
        rejected(trailing);
        rejected(framed("[]", 5));
        rejected(framed("{}"));
        rejected(framed("null"));
        rejected(framed("[[]]"));
        rejected(framed("[[2,20,0,0,false,false,false,\"run\",1,-1,0]]"));
        auto json = nlohmann::json::parse(std::string(bytes.begin() + 12, bytes.end() - 4));
        const auto badField = [&](std::size_t index, nlohmann::json value) {
            auto bad = json;
            bad[0][index] = std::move(value);
            rejected(framed(bad.dump(), lp::observationSchemaVersion));
        };
        badField(0, -1);
        badField(0, 3);
        badField(0, 0.0);
        badField(1, -1);
        badField(1, 4294967296ULL);
        badField(1, 18446744073709551615ULL);
        badField(1, "20");
        badField(4, 1);
        badField(5, "true");
        badField(7, nullptr);
        badField(8, 0);
        badField(8, 10001);
        badField(8, nullptr);
        badField(9, -0.5);
        badField(9, 9223372036854775808.0);
        rejected(framed(std::string(10000, '[') + std::string(10000, ']')));
        rejected(framed(std::string(1024 * 1024, ' ')));
        rejected(framed("[[2,20,0,0,false,false,false,\"\xFF\",1,-1]]"));
        rejected(framed("[[2,20,0,0,false,false,false,\"\\u0000\",1,-1]]"));
        rejected(framed("[[2,20,0,0,false,false,false,\"run\",NaN,-1]]"));

        std::vector<lp::Observation> full(lp::ObservationInbox::capacity, activity());
        full.back().activity = std::string(128, 'x');
        check(inbox.restore(full) && inbox.size() == lp::ObservationInbox::capacity, "Restore maximum inbox");
        check(inbox.pendingFor(0x14) == lp::ObservationInbox::capacity, "Maximum queue participant count");
        const auto before = inbox.snapshot();
        check(!inbox.push(hit()) && inbox.snapshot() == before, "Full admission must not evict oldest receipt");
        check(inbox.pendingFor(0x14) == lp::ObservationInbox::capacity && !inbox.pendingFor(0xFF000123),
            "Capacity refusal must not increment existing or new participants");
        check(lp::decodeObservations(lp::encodeObservations(full), roundTrip) && roundTrip == full,
            "Maximum inbox roundtrip");
        full.push_back(hit());
        check(!inbox.restore(full) && inbox.snapshot() == before, "Oversized restore must be atomic");
        check(inbox.pendingFor(0x14) == lp::ObservationInbox::capacity && !inbox.pendingFor(0xFF000123),
            "Failed restore must preserve participant counts");
        bool thrown{};
        try { (void)lp::encodeObservations(full); } catch (const std::invalid_argument&) { thrown = true; }
        check(thrown, "Encode must reject excessive receipts");
        auto tooMany = nlohmann::json::array();
        for (std::size_t index = 0; index <= lp::ObservationInbox::capacity; ++index) tooMany.push_back(json[0]);
        rejected(framed(tooMany.dump(), lp::observationSchemaVersion));

        auto invalid = sample;
        invalid[0].day = std::numeric_limits<double>::infinity();
        check(!inbox.restore(invalid) && inbox.snapshot() == before, "Invalid restore must be atomic");
        inbox.clear();
        for (const auto& value : {std::string("\xC0\xAF"), std::string("\xED\xA0\x80"),
            std::string("\xF4\x90\x80\x80"), std::string("\xE2\x82")}) {
            auto bad = activity(); bad.activity = value;
            check(!inbox.push(bad), "Malformed UTF-8 admitted");
        }
        auto unicode = activity();
        unicode.activity = "\xD0\xB1\xD0\xB5\xD0\xB3"; // UTF-8 Russian activity identifier
        check(inbox.push(unicode), "UTF-8 activity name rejected");
        unicode.activity = R"(run\\\"[][]{{}})";
        check(inbox.push(unicode), "Escaped JSON name admitted");
        auto snapshot = inbox.snapshot();
        check(lp::decodeObservations(lp::encodeObservations(snapshot), roundTrip) && roundTrip == snapshot,
            "Depth guard must ignore brackets and escaped quotes in names");
        for (const auto day : {-2.0, std::numeric_limits<double>::quiet_NaN(),
            std::numeric_limits<double>::infinity(), 9223372036854775808.0}) {
            auto bad = activity(); bad.day = day;
            check(!inbox.push(bad), "Invalid day admitted");
        }
        auto bad = hit(); bad.actor = bad.target = 0;
        check(!inbox.push(bad), "Hit needs at least one actor ID");
        bad = food(); bad.source = 0;
        check(!inbox.push(bad), "Food needs source ID");
        bad = activity(); bad.activity.clear();
        check(!inbox.push(bad), "Activity needs name");
        bad = activity(); bad.activity = std::string(129, 'x');
        check(!inbox.push(bad), "Activity name bound");
        bad = activity(); bad.kind = static_cast<lp::ObservationKind>(255);
        check(!inbox.push(bad), "Unknown kind admitted");

        std::uint32_t random = 0x13579BDF;
        for (std::size_t trial = 0; trial < 1000; ++trial) {
            std::vector<std::uint8_t> arbitrary(trial % 127);
            for (auto& byte : arbitrary) {
                random ^= random << 13; random ^= random >> 17; random ^= random << 5;
                byte = static_cast<std::uint8_t>(random);
            }
            rejected(arbitrary);
        }
        check(lp::decodeObservations(lp::encodeObservations({}), roundTrip) && roundTrip.empty(), "Empty roundtrip");
        std::cout << "Observation inbox/codec checks passed\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
