#include "living_physique/Observation.hpp"
#include "living_physique/PapyrusActivity.hpp"

#include <nlohmann/json.hpp>
#include <algorithm>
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
        lp::sameEligibleOrigin(loaded[0].actorOrigin, human), "Eligible v2 raw food survives save/load without losing provenance");
    auto action = activity(); action.actorOrigin = human;
    check(lp::decodeObservations(lp::encodeObservations(std::span{&action, 1}), loaded) && loaded[0] == action,
        "Eligible v2 API activity survives save/load");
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
        auto changed = json; changed[0][10] = bad; rejected(framed(changed.dump(), 2));
    }
}
}

int main() {
    try {
        originProvenance();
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
        const std::vector<lp::Observation> sample{hit(), food(), hit(), activity()};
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
        check(bytes[0] == 'L' && bytes[4] == 2 && bytes[5] == 0 && bytes[6] == 0 && bytes[7] == 0,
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
        rejected(framed("[]", 3));
        rejected(framed("{}"));
        rejected(framed("null"));
        rejected(framed("[[]]"));
        rejected(framed("[[2,20,0,0,false,false,false,\"run\",1,-1,0]]"));
        auto json = nlohmann::json::parse(std::string(bytes.begin() + 12, bytes.end() - 4));
        const auto badField = [&](std::size_t index, nlohmann::json value) {
            auto bad = json;
            bad[0][index] = std::move(value);
            rejected(framed(bad.dump(), 2));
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
        rejected(framed(tooMany.dump(), 2));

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
