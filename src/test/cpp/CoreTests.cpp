#include "living_physique/Core.hpp"
#include "living_physique/MorphWrite.hpp"

#include <algorithm>
#include <array>
#include <bit>
#include <cmath>
#include <cstdint>
#include <exception>
#include <iostream>
#include <iterator>
#include <limits>
#include <span>
#include <stdexcept>
#include <string>
#include <vector>

namespace {
constexpr double infinity = std::numeric_limits<double>::infinity();
constexpr double nan = std::numeric_limits<double>::quiet_NaN();
constexpr lp::Regions armsOnly{1, 0, 0, 0, 0, 0};
constexpr lp::Regions allRegions{1, 1, 1, 1, 1, 1};

// A throwing harness deliberately remains active when NDEBUG is defined.
void check(bool success, const char* message)
{
    if (!success) {
        throw std::runtime_error(message);
    }
}

void near(double actual, double expected, double tolerance = 1e-12)
{
    if (!std::isfinite(actual) || !std::isfinite(expected) ||
        std::abs(actual - expected) > tolerance * std::max(1.0, std::abs(expected))) {
        throw std::runtime_error("numeric mismatch: " + std::to_string(actual) +
                                 " != " + std::to_string(expected));
    }
}

template <class Function>
void rejects(Function&& function)
{
    try {
        function();
    } catch (const std::invalid_argument&) {
        return;
    }
    throw std::runtime_error("invalid input was not rejected with invalid_argument");
}

bool same(const lp::State& a, const lp::State& b)
{
    if (a.day != b.day || a.quotaDay != b.quotaDay ||
        a.nutrition.reserve != b.nutrition.reserve || a.nutrition.day != b.nutrition.day) {
        return false;
    }
    for (std::size_t i = 0; i < lp::regionCount; ++i) {
        if (a.regions[i].condition != b.regions[i].condition ||
            a.regions[i].lastActiveDay != b.regions[i].lastActiveDay ||
            a.regions[i].dailyLoad != b.regions[i].dailyLoad) {
            return false;
        }
    }
    return true;
}

lp::Rules noDecay()
{
    lp::Rules rules;
    rules.decay.fill(0.0);
    return rules;
}

lp::Profile exampleProfile()
{
    lp::MorphRule morph;
    morph.name = "Muscle";
    morph.below = {-0.8, 0.4, 0, 0, 0, 0};
    morph.above = {0.8, -0.4, 0, 0, 0, 0};
    return {"test", "Test profile", true, {morph}};
}

void initialStateAndClockBounds()
{
    const auto state = lp::initialState(10.75);
    check(lp::valid(state), "fresh state invalid");
    near(state.day, 10.75);
    check(state.quotaDay == 10, "initial quota day not floored");
    for (const auto& region : state.regions) {
        near(region.condition, 0);
        near(region.dailyLoad, 0);
        near(region.lastActiveDay, 10.75);
    }
    for (const double invalidDay : {-1.0, nan, infinity, -infinity, 9223372036854775808.0}) {
        rejects([&] { (void)lp::initialState(invalidDay); });
    }
    const auto large = lp::initialState(std::nextafter(9223372036854775808.0, 0.0));
    check(lp::valid(large), "largest representable safe quota day rejected");
    check(large.quotaDay >= 0, "large quota day overflowed");
}

void rulesValidation()
{
    check(lp::valid(lp::Rules{}), "default rules invalid");
    auto rules = lp::Rules{};
    rules.gain[2] = -0.1;
    check(!lp::valid(rules), "negative gain accepted");
    rules = lp::Rules{};
    rules.decay[4] = nan;
    check(!lp::valid(rules), "NaN decay accepted");
    rules = lp::Rules{};
    rules.graceDays = infinity;
    check(!lp::valid(rules), "infinite grace accepted");
    rules = lp::Rules{};
    rules.dailyLimit = -1;
    check(!lp::valid(rules), "negative cap accepted");
    rules.gain.fill(0);
    rules.decay.fill(0);
    rules.graceDays = 0;
    rules.dailyLimit = 0;
    check(lp::valid(rules), "valid zero rules rejected");
}

void stateValidation()
{
    const auto baseline = lp::initialState(5.25);
    auto state = baseline;
    state.day = nan;
    check(!lp::valid(state), "NaN state day accepted");
    state = baseline;
    state.quotaDay = 4;
    check(!lp::valid(state), "mismatched quota accepted");
    for (const double condition : {-1.001, 1.001, nan, infinity}) {
        state = baseline;
        state.regions[0].condition = condition;
        check(!lp::valid(state), "invalid condition accepted");
    }
    for (const double activeDay : {-1.0, 5.5, nan, infinity}) {
        state = baseline;
        state.regions[5].lastActiveDay = activeDay;
        check(!lp::valid(state), "invalid activity day accepted");
    }
    for (const double load : {-0.1, nan, infinity}) {
        state = baseline;
        state.regions[3].dailyLoad = load;
        check(!lp::valid(state), "invalid daily load accepted");
    }
    state = baseline;
    state.regions[0].condition = -1;
    state.regions[1].condition = 1;
    state.regions[2].dailyLoad = std::numeric_limits<double>::max();
    check(lp::valid(state), "finite state boundaries rejected");
}

void graceAndDeclineBelowInitial()
{
    lp::Rules rules;
    rules.decay.fill(0.5);
    rules.graceDays = 2;
    const auto initial = lp::initialState(4.25);
    const auto duringGrace = lp::advance(initial, 6.25, rules);
    for (const auto& region : duringGrace.regions) {
        near(region.condition, 0);
    }
    const auto afterGrace = lp::advance(initial, 7.25, rules);
    near(afterGrace.regions[0].condition, -1 + std::exp(-0.5));
    check(afterGrace.regions[0].condition < 0, "inactivity never fell below initial appearance");
    const auto farFuture = lp::advance(initial, 100000, rules);
    near(farFuture.regions[5].condition, -1);
    check(lp::valid(farFuture), "long absence invalidated state");
}

void exactGraceOverlapAndPartitionInvariance()
{
    lp::Rules rules;
    rules.graceDays = 1.25;
    rules.decay = {0.02, 0.1, 0.3, 0.5, 1.0, 2.0};
    auto initial = lp::initialState(3.5);
    for (std::size_t i = 0; i < lp::regionCount; ++i) {
        initial.regions[i].condition = -0.5 + static_cast<double>(i) * 0.25;
    }
    const auto whole = lp::advance(initial, 9.0, rules);
    auto partitioned = initial;
    for (const double day : {3.6, 4.0, 4.75, 4.8, 5.0, 6.25, 7.0, 9.0}) {
        partitioned = lp::advance(partitioned, day, rules);
    }
    for (std::size_t i = 0; i < lp::regionCount; ++i) {
        const double expected = -1 + (initial.regions[i].condition + 1) *
                                         std::exp(-rules.decay[i] * (9.0 - 4.75));
        near(whole.regions[i].condition, expected);
        near(partitioned.regions[i].condition, expected);
        near(partitioned.regions[i].lastActiveDay, initial.regions[i].lastActiveDay);
    }
}

void trainingGainAndRegionalIsolation()
{
    auto rules = noDecay();
    rules.gain.fill(0.8);
    rules.dailyLimit = 10;
    auto initial = lp::initialState(2.0);
    initial.regions[0].condition = -0.5;
    const auto trained = lp::train(initial, 2.25, 2.0, lp::Regions{0.25, 0, 0, 0, 0, 0}, rules);
    near(trained.regions[0].condition, 1 - 1.5 * std::exp(-0.8 * 0.5));
    near(trained.regions[0].dailyLoad, 0.5);
    near(trained.regions[0].lastActiveDay, 2.25);
    for (std::size_t i = 1; i < lp::regionCount; ++i) {
        near(trained.regions[i].condition, 0);
        near(trained.regions[i].dailyLoad, 0);
        near(trained.regions[i].lastActiveDay, 2.0);
    }
    check(same(initial, lp::train(initial, 2.0, 0, allRegions, rules)),
          "zero activity changed state");
}

void trainingAdvancesBeforeApplyingGain()
{
    lp::Rules rules;
    rules.gain.fill(0.8);
    rules.decay.fill(0.5);
    rules.graceDays = 0;
    const auto initial = lp::initialState(0);
    const auto trained = lp::train(initial, 2, 0.5, armsOnly, rules);
    const double decayed = -1 + std::exp(-1.0);
    near(trained.regions[0].condition, 1 - (1 - decayed) * std::exp(-0.4));
    near(trained.regions[1].condition, decayed);
    near(trained.regions[0].lastActiveDay, 2);
    near(trained.regions[1].lastActiveDay, 0);
}

void dailyCapsAndCalendarReset()
{
    auto rules = noDecay();
    rules.gain.fill(1);
    rules.dailyLimit = 1;
    auto state = lp::train(lp::initialState(10.1), 10.2, 0.75,
                           lp::Regions{1, 0.5, 0, 0, 0, 0}, rules);
    near(state.regions[0].dailyLoad, 0.75);
    near(state.regions[1].dailyLoad, 0.375);
    state = lp::train(state, 10.3, 1, lp::Regions{1, 0.5, 0, 0, 0, 0}, rules);
    near(state.regions[0].dailyLoad, 1);
    near(state.regions[0].condition, 1 - std::exp(-1.0));
    near(state.regions[1].dailyLoad, 0.875);
    const auto capped = lp::train(state, 10.9, 100, armsOnly, rules);
    near(capped.regions[0].condition, state.regions[0].condition);
    near(capped.regions[0].lastActiveDay, 10.9);
    near(capped.regions[1].lastActiveDay, 10.3);
    const auto reset = lp::advance(capped, 11, rules);
    for (const auto& region : reset.regions) {
        near(region.dailyLoad, 0);
    }
    near(reset.regions[0].condition, capped.regions[0].condition);
    const auto nextDay = lp::train(capped, 11.0, 0.25, armsOnly, rules);
    near(nextDay.regions[0].dailyLoad, 0.25);
    near(nextDay.regions[0].condition, 1 - std::exp(-1.25));
    check(nextDay.quotaDay == 11, "calendar cap reset failed");
}

void cappedActivityRefreshesGrace()
{
    lp::Rules rules;
    rules.gain.fill(0);
    rules.decay.fill(0.5);
    rules.graceDays = 0.5;
    rules.dailyLimit = 0;
    const auto initial = lp::initialState(0);
    const auto active = lp::train(initial, 0.4, 1, armsOnly, rules);
    const auto later = lp::advance(active, 0.8, rules);
    near(later.regions[0].condition, 0);
    check(later.regions[1].condition < 0, "capped regional activity refreshed unrelated grace");
    near(active.regions[0].dailyLoad, 0);
}

void loweredCapsDoNotEraseConsumedLoad()
{
    auto rules = noDecay();
    rules.dailyLimit = 3;
    auto state = lp::train(lp::initialState(0), 0.1, 2, armsOnly, rules);
    rules.dailyLimit = 1;
    const auto after = lp::train(state, 0.2, 1, armsOnly, rules);
    near(after.regions[0].dailyLoad, 2);
    near(after.regions[0].condition, state.regions[0].condition);
    near(after.regions[0].lastActiveDay, 0.2);
}

void finiteExtremeActivityAndBounds()
{
    auto rules = noDecay();
    rules.gain.fill(std::numeric_limits<double>::max());
    const double huge = std::numeric_limits<double>::max();
    const auto trained = lp::train(lp::initialState(0), 0.25, huge,
                                   lp::Regions{huge, huge, huge, huge, huge, huge}, rules);
    for (const auto& region : trained.regions) {
        near(region.condition, 1);
        near(region.dailyLoad, 1);
    }
    rules.decay.fill(huge);
    rules.graceDays = 0;
    const auto decayed = lp::advance(trained, 3, rules);
    for (const auto& region : decayed.regions) {
        near(region.condition, -1);
    }
    check(lp::valid(decayed), "extreme finite activity escaped bounds");
    rules.graceDays = huge;
    near(lp::advance(lp::initialState(0), 100, rules).regions[0].condition, 0);
}

void trainingPartitionInvariance()
{
    auto rules = noDecay();
    rules.dailyLimit = 10;
    rules.gain = {0.1, 0.3, 0.7, 1, 1.3, 2};
    const auto initial = lp::initialState(1);
    const auto once = lp::train(initial, 1.5, 2.5, allRegions, rules);
    auto split = initial;
    for (int iteration = 0; iteration < 10; ++iteration) {
        split = lp::train(split, 1.5, 0.25, allRegions, rules);
    }
    for (std::size_t i = 0; i < lp::regionCount; ++i) {
        near(once.regions[i].condition, split.regions[i].condition);
        near(once.regions[i].dailyLoad, split.regions[i].dailyLoad);
    }
}

void rollbackNonfiniteAndInvalidInputAtomicity()
{
    const auto rules = lp::Rules{};
    const auto state = lp::initialState(10.5);
    const auto saved = lp::encode(state);
    for (const double day : {10.4, -1.0, nan, infinity, -infinity, 9223372036854775808.0}) {
        rejects([&] { (void)lp::advance(state, day, rules); });
        rejects([&] { (void)lp::train(state, day, 1, allRegions, rules); });
    }
    for (const double units : {-0.1, nan, infinity, -infinity}) {
        rejects([&] { (void)lp::train(state, 11, units, allRegions, rules); });
    }
    for (const double weight : {-0.1, nan, infinity, -infinity}) {
        auto weights = allRegions;
        weights[5] = weight;
        rejects([&] { (void)lp::train(state, 11, 1, weights, rules); });
    }
    auto badRules = rules;
    badRules.gain[5] = nan;
    rejects([&] { (void)lp::train(state, 11, 1, allRegions, badRules); });
    rejects([&] { (void)lp::advance(state, 11, badRules); });
    auto badState = state;
    badState.regions[5].lastActiveDay = 11;
    rejects([&] { (void)lp::advance(badState, 11, rules); });
    rejects([&] { (void)lp::train(badState, 11, 1, allRegions, rules); });
    rejects([&] { (void)lp::encode(badState); });
    check(lp::encode(state) == saved, "rejected operation changed source state");
}

void morphSignsSumsClampsAndZeros()
{
    auto profile = exampleProfile();
    auto state = lp::initialState(0);
    state.regions[0].condition = -0.5;
    state.regions[1].condition = 0.5;
    auto values = lp::evaluate(state, profile);
    near(values.at("Muscle"), -0.6, 1e-6);
    state.regions[0].condition = 0.5;
    state.regions[1].condition = -0.5;
    near(lp::evaluate(state, profile).at("Muscle"), 0.6, 1e-6);
    profile.morphs[0].minimum = -0.25;
    profile.morphs[0].maximum = 0.25;
    near(lp::evaluate(state, profile).at("Muscle"), 0.25);
    state.regions[0].condition = -0.5;
    state.regions[1].condition = 0.5;
    near(lp::evaluate(state, profile).at("Muscle"), -0.25);
    values = lp::evaluate(lp::initialState(0), profile);
    check(values.size() == 1 && values.contains("Muscle"), "zero morph was omitted");
    near(values.at("Muscle"), 0);
    profile.morphs[0].minimum = 0;
    profile.morphs[0].maximum = 0;
    near(lp::evaluate(state, profile).at("Muscle"), 0);
}

void profileValidationAndUnsupported()
{
    const auto baseline = exampleProfile();
    check(lp::valid(baseline), "example profile invalid");
    auto profile = baseline;
    profile.id.clear();
    check(!lp::valid(profile), "empty profile id accepted");
    profile = baseline;
    profile.id = std::string("Foo\0Bar", 7);
    check(!lp::valid(profile), "embedded NUL profile id accepted");
    profile = baseline;
    profile.morphs[0].name.clear();
    check(!lp::valid(profile), "empty morph name accepted");
    profile = baseline;
    profile.morphs[0].name = std::string("Foo\0Bar", 7);
    check(!lp::valid(profile), "embedded NUL morph name accepted");
    profile = baseline;
    profile.morphs.push_back(profile.morphs[0]);
    check(!lp::valid(profile), "duplicate morph names accepted");
    profile = baseline;
    profile.morphs[0].minimum = 2;
    check(!lp::valid(profile), "reversed limits accepted");
    profile = baseline;
    profile.morphs[0].minimum = 0.125;
    check(!lp::valid(profile), "positive-only clamp changed initial appearance");
    rejects([&] { (void)lp::evaluate(lp::initialState(0), profile); });
    profile = baseline;
    profile.morphs[0].maximum = -0.125;
    check(!lp::valid(profile), "negative-only clamp changed initial appearance");
    rejects([&] { (void)lp::evaluate(lp::initialState(0), profile); });
    for (const double invalid : {nan, infinity, -infinity}) {
        profile = baseline;
        profile.morphs[0].below[4] = invalid;
        check(!lp::valid(profile), "nonfinite below coefficient accepted");
        profile = baseline;
        profile.morphs[0].above[2] = invalid;
        check(!lp::valid(profile), "nonfinite above coefficient accepted");
        profile = baseline;
        profile.morphs[0].maximum = invalid;
        check(!lp::valid(profile), "nonfinite morph bound accepted");
    }
    profile = baseline;
    profile.morphs[0].maximum = std::numeric_limits<double>::max();
    check(!lp::valid(profile), "unrepresentable float limit accepted");
    rejects([&] { (void)lp::evaluate(lp::initialState(0), profile); });
    profile = baseline;
    profile.supported = false;
    check(!lp::valid(profile), "unsupported profile retained morphs");
    rejects([&] { (void)lp::evaluate(lp::initialState(0), profile); });
    profile.morphs.clear();
    check(lp::valid(profile), "empty unsupported profile invalid");
    check(lp::evaluate(lp::initialState(0), profile).empty(), "unsupported profile produced morphs");
    auto badState = lp::initialState(0);
    badState.regions[0].condition = nan;
    rejects([&] { (void)lp::evaluate(badState, baseline); });
}

void morphExtremeFiniteCoefficients()
{
    auto profile = exampleProfile();
    const double huge = std::numeric_limits<double>::max();
    profile.morphs[0].above = {huge, huge, 0, 0, 0, 0};
    auto state = lp::initialState(0);
    for (auto& region : state.regions) {
        region.condition = 1;
    }
    check(lp::valid(profile), "finite extreme coefficients rejected");
    near(lp::evaluate(state, profile).at("Muscle"), 1);
    profile.morphs[0].above = {-huge, -huge, 0, 0, 0, 0};
    near(lp::evaluate(state, profile).at("Muscle"), -1);
    profile.morphs[0].above = {huge, -huge, 0.25, 0, 0, 0};
    near(lp::evaluate(state, profile).at("Muscle"), 0.25);
}

void morphProviderIdentityValidation()
{
    for (const auto* alias : {"muscle", "MUSCLE"}) {
        for (const bool zero : {false, true}) {
            auto profile = exampleProfile();
            auto duplicate = profile.morphs.front();
            duplicate.name = alias;
            if (zero) {
                duplicate.below.fill(0.0); duplicate.above.fill(0.0);
                duplicate.nutritionBelow = duplicate.nutritionAbove = 0.0;
            }
            profile.morphs.push_back(duplicate);
            check(!lp::valid(profile), "case-only output aliases accepted");
            rejects([&] { (void)lp::evaluate(lp::initialState(0), profile); });
        }
    }
    auto profile = exampleProfile();
    auto distinct = profile.morphs.front();
    distinct.name = "mUsClE2";
    profile.morphs.push_back(distinct);
    check(lp::valid(profile), "distinct provider output name rejected");
    auto state = lp::initialState(0);
    state.regions[0].condition = .5;
    const auto values = lp::evaluate(state, profile);
    check(values.size() == 2 && values.contains("Muscle") && values.contains("mUsClE2") &&
        !values.contains("muscle2"), "valid authored output spelling changed");
    near(values.at("Muscle"), values.at("mUsClE2"));
}

void sharedProjectionBindingRegression()
{
    const double huge = std::numeric_limits<double>::max();
    lp::MorphRule cancellation;
    cancellation.name = "ZCancellation";
    cancellation.above = {huge, -huge, 0, 0, 0, 0};
    cancellation.below = cancellation.above;
    cancellation.nutritionAbove = 0.5;
    cancellation.nutritionBelow = -0.5;
    lp::MorphRule signedRange;
    signedRange.name = "ASignedRange";
    signedRange.above = {-2, 0.4, 0, 0, 0, 0};
    signedRange.below = {2, 0.4, 0, 0, 0, 0};
    signedRange.minimum = -0.375;
    signedRange.maximum = 0.625;
    lp::MorphRule tiny;
    tiny.name = "MTinyGain";
    tiny.above[0] = 1e-7;
    tiny.below[0] = -2e-7;
    lp::MorphRule zero;
    zero.name = "Zero";
    zero.above.fill(-0.0);
    zero.below.fill(-0.0);
    zero.nutritionAbove = -0.0;
    zero.nutritionBelow = -0.0;
    const lp::Profile profile{"binding", "Numerical binding regression", true,
        {cancellation, signedRange, tiny, zero}};
    auto state = lp::initialState(0);
    state.regions[0].condition = 1;
    state.regions[1].condition = 1;
    state.nutrition.reserve = 0.5;
    const auto withoutNutrition = lp::evaluate(state, profile);
    const auto withNutrition = lp::evaluate(state, profile, true);
    check(withNutrition.size() == 4, "named outputs were omitted or duplicated");
    check(withoutNutrition.at("ZCancellation") == 0.0F &&
        withNutrition.at("ZCancellation") == 0.25F,
        "optional seventh term changed large-coefficient cancellation");
    check(withNutrition.at("ASignedRange") == -0.375F,
        "target order or signed lower bound changed");
    check(withNutrition.at("MTinyGain") == static_cast<float>(1e-7),
        "binary64 coefficients were pruned or rounded before evaluation");
    check(withNutrition.at("Zero") == 0.0F && !std::signbit(withNutrition.at("Zero")),
        "explicit neutral output changed");
    check(lp::morphWrite(0.001F, withNutrition.at("Zero"), 0.002, false) == lp::MorphWrite::clear,
        "numerical zero no longer clears a previous owned contribution");

    state.regions[0].condition = -1;
    state.regions[1].condition = -1;
    state.nutrition.reserve = -0.5;
    const auto negative = lp::evaluate(state, profile, true);
    check(negative.at("ZCancellation") == -0.25F &&
        negative.at("ASignedRange") == 0.625F &&
        negative.at("MTinyGain") == static_cast<float>(-2e-7),
        "negative endpoint bindings or signed upper bound changed");
    check(lp::evaluate(state, {"empty", "Empty checked profile", true, {}}).empty(),
        "empty checked matrix produced output");
}

void write32(std::vector<std::uint8_t>& bytes, std::size_t offset, std::uint32_t value)
{
    for (unsigned shift = 0; shift < 32; shift += 8) {
        bytes[offset++] = static_cast<std::uint8_t>(value >> shift);
    }
}

void write64(std::vector<std::uint8_t>& bytes, std::size_t offset, std::uint64_t value)
{
    for (unsigned shift = 0; shift < 64; shift += 8) {
        bytes[offset++] = static_cast<std::uint8_t>(value >> shift);
    }
}

void repairChecksum(std::vector<std::uint8_t>& bytes)
{
    std::uint32_t checksum = 2166136261u;
    for (std::size_t i = 0; i < bytes.size() - 4; ++i) {
        checksum = (checksum ^ bytes[i]) * 16777619u;
    }
    write32(bytes, bytes.size() - 4, checksum);
}

lp::State serializableState()
{
    auto state = lp::initialState(123.75);
    for (std::size_t i = 0; i < lp::regionCount; ++i) {
        auto& region = state.regions[i];
        region.condition = -1.0 + static_cast<double>(i) * 0.4;
        region.lastActiveDay = 100.0 + static_cast<double>(i) * 0.5;
        region.dailyLoad = static_cast<double>(i) * 0.125;
    }
    return state;
}

void serializationRoundTripAndStableLayout()
{
    const auto state = serializableState();
    const auto bytes = lp::encode(state);
    check(bytes.size() == 192, "unexpected schema 2 byte count");
    check(bytes[0] == 'L' && bytes[1] == 'P' && bytes[2] == 'S' && bytes[3] == 'T',
          "wire magic changed");
    check(bytes[4] == 2 && bytes[5] == 0 && bytes[6] == 0 && bytes[7] == 0,
          "schema not little endian");
    check(bytes[8] == 176 && bytes[9] == 0 && bytes[10] == 0 && bytes[11] == 0,
          "payload size not explicit little endian");
    check(bytes[20] == 123 && bytes[21] == 0 && bytes[27] == 0,
          "quota day encoding changed");
    check(bytes[28 + 6] == 0xf0 && bytes[28 + 7] == 0xbf,
          "condition double not IEEE-754 little endian");
    auto restored = lp::initialState(0);
    check(lp::decode(bytes, restored), "round trip decode failed");
    check(same(state, restored), "round trip changed state fields");
    check(lp::encode(restored) == bytes, "re-encode not byte stable");
    for (const auto& extra : {lp::initialState(0), lp::initialState(0.999),
                              lp::initialState(std::nextafter(9223372036854775808.0, 0.0))}) {
        check(lp::decode(lp::encode(extra), restored), "boundary state round trip failed");
        check(same(extra, restored), "boundary state changed on round trip");
    }
}

void serializationRejectsTruncationTrailingAndCorruptionAtomically()
{
    const auto bytes = lp::encode(serializableState());
    const auto sentinel = lp::initialState(987.5);
    auto destination = sentinel;
    for (std::size_t length = 0; length < bytes.size(); ++length) {
        check(!lp::decode(std::span<const std::uint8_t>(bytes.data(), length), destination),
              "truncated payload accepted");
        check(same(destination, sentinel), "truncated decode changed destination");
    }
    auto changed = bytes;
    changed.push_back(0);
    check(!lp::decode(changed, destination), "trailing byte accepted");
    check(same(destination, sentinel), "trailing-byte decode changed destination");
    for (std::size_t offset = 0; offset < bytes.size(); ++offset) {
        changed = bytes;
        changed[offset] ^= 1;
        check(!lp::decode(changed, destination), "single-bit corruption accepted");
        check(same(destination, sentinel), "corrupt decode changed destination");
    }
}

void serializationValidatesPayloadEvenWithValidChecksum()
{
    const auto bytes = lp::encode(serializableState());
    const auto sentinel = lp::initialState(987.5);
    auto destination = sentinel;
    auto mustReject = [&](std::vector<std::uint8_t> changed) {
        repairChecksum(changed);
        check(!lp::decode(changed, destination), "semantically corrupt payload accepted");
        check(same(destination, sentinel), "invalid payload changed destination");
    };
    auto changed = bytes;
    changed[0] = 'X';
    mustReject(changed);
    changed = bytes;
    write32(changed, 4, 3);
    mustReject(changed);
    changed = bytes;
    write32(changed, 8, 159);
    mustReject(changed);
    for (const double invalidDay : {nan, infinity, -1.0, 9223372036854775808.0}) {
        changed = bytes;
        write64(changed, 12, std::bit_cast<std::uint64_t>(invalidDay));
        mustReject(changed);
    }
    changed = bytes;
    write64(changed, 20, 124);
    mustReject(changed);
    for (const double badCondition : {nan, infinity, -1.01, 1.01}) {
        changed = bytes;
        write64(changed, 28, std::bit_cast<std::uint64_t>(badCondition));
        mustReject(changed);
    }
    changed = bytes;
    write64(changed, 36, std::bit_cast<std::uint64_t>(124.0));
    mustReject(changed);
    changed = bytes;
    write64(changed, 44, std::bit_cast<std::uint64_t>(-0.1));
    mustReject(changed);
    for (const double invalidReserve : {nan, infinity, -1.01, 1.01}) {
        changed = bytes;
        write64(changed, 172, std::bit_cast<std::uint64_t>(invalidReserve));
        mustReject(changed);
    }
    for (const double invalidClock : {nan, infinity, -1.0, 124.0}) {
        changed = bytes;
        write64(changed, 180, std::bit_cast<std::uint64_t>(invalidClock));
        mustReject(changed);
    }
}

void nutritionStandaloneAndDisabled()
{
    lp::NutritionRules rules;
    const lp::NutritionState initial{0, 2};
    auto next = lp::feedNutrition(initial, 50, 1, rules);
    near(next.reserve, 0);
    near(next.day, 50);
    rules.mode = lp::NutritionMode::standalone;
    next = lp::advanceNutrition(initial, 9, rules);
    near(next.reserve, -0.5);
    near(lp::advanceNutrition(initial, 100000, rules).reserve, -1);
    auto split = initial;
    for (unsigned i = 1; i <= 28; ++i) split = lp::advanceNutrition(split, 2 + i * 0.25, rules);
    near(split.reserve, next.reserve);
    auto fed = initial;
    for (unsigned i = 0; i < 100; ++i) fed = lp::feedNutrition(fed, 2, rules.maxMeal, rules);
    near(fed.reserve, 1);
    const auto meal = lp::feedNutrition(initial, 2, 3, rules);
    auto mealSplit = lp::feedNutrition(initial, 2, 1, rules);
    mealSplit = lp::feedNutrition(mealSplit, 2, 2, rules);
    near(meal.reserve, mealSplit.reserve);
    near(lp::advanceNutrition(meal, 3, rules).reserve, 0);
    near(lp::expendNutrition(meal, 2, 3, rules).reserve, initial.reserve);
    near(lp::expendNutrition(meal, 2, std::numeric_limits<double>::max(), rules).reserve, -1);
    rejects([&] { (void)lp::expendNutrition(meal, 2, -1, rules); });
    rules.mode = lp::NutritionMode::off;
    near(lp::advanceNutrition(fed, 1000000, rules).reserve, 1);
    near(lp::expendNutrition(fed, 2, 1000, rules).reserve, 1);
    rejects([&] { (void)lp::advanceNutrition(initial, 1, rules); });
    rejects([&] { (void)lp::feedNutrition(initial, 2, nan, rules); });
    rejects([&] { (void)lp::feedNutrition(initial, 2, 9, rules); });
    rules.reserveDays = 0;
    check(!lp::valid(rules), "zero nutrition timescale accepted");
}

void nutritionSurvivalAndIndependence()
{
    lp::NutritionRules rules;
    rules.mode = lp::NutritionMode::survival;
    const lp::NutritionState initial{0.25, 0};
    check(lp::nutritionSource(rules) == lp::NutritionSource::unavailable, "missing Survival falsely linked");
    near(lp::advanceNutrition(initial, 100, rules).reserve, 0.25);
    near(lp::feedNutrition(initial, 100, 8, rules).reserve, 0.25);
    const lp::SurvivalSample hungry{true, true, 1, 0.08};
    near(lp::advanceNutrition(initial, 7, rules, hungry).reserve, -0.25);
    auto split = lp::advanceNutrition(initial, 3, rules, hungry);
    split = lp::advanceNutrition(split, 7, rules, hungry);
    near(split.reserve, -0.25);
    near(lp::feedNutrition(initial, 0, 3, rules, hungry).reserve, initial.reserve);
    const lp::SurvivalSample threshold{true, true, 0.08, 0.08};
    near(lp::feedNutrition(initial, 0, 3, rules, threshold).reserve, initial.reserve);
    const lp::SurvivalSample fed{true, true, 0, 0.08};
    near(lp::advanceNutrition(initial, 100, rules, fed).reserve, initial.reserve);
    check(lp::feedNutrition(initial, 0, 3, rules, fed).reserve > initial.reserve, "well-fed surplus never credited");
    const auto afterMeal = lp::feedNutrition(initial, 0, 3, rules, fed);
    near(lp::expendNutrition(afterMeal, 0, 3, rules, fed).reserve, initial.reserve);
    near(lp::expendNutrition(initial, 0, 3, rules).reserve, initial.reserve);
    rules.mode = lp::NutritionMode::automatic;
    check(lp::nutritionSource(rules) == lp::NutritionSource::standalone, "auto lacks standalone fallback");
    check(lp::nutritionSource(rules, {false, false, 0, 0.08, false}) == lp::NutritionSource::unavailable,
        "loaded provider with unknown enabled mode silently uses standalone");
    check(lp::nutritionSource(rules, {false, false, 0, 0.08, true}) == lp::NutritionSource::standalone,
        "known disabled or absent provider cannot fall back to standalone");
    check(lp::nutritionSource(rules, hungry) == lp::NutritionSource::survival, "auto misses enabled Survival");
    check(lp::nutritionSource(rules, {false, true, 0}) == lp::NutritionSource::unavailable,
        "broken enabled Survival silently uses standalone");
    auto invalid = hungry; invalid.hunger = nan;
    rejects([&] { (void)lp::advanceNutrition(initial, 7, rules, invalid); });
    auto state = lp::initialState(0);
    state.nutrition.reserve = 0.5;
    auto trained = lp::train(state, 1, 1, allRegions, noDecay());
    near(trained.nutrition.reserve, 0.5);
    trained.nutrition = lp::feedNutrition(trained.nutrition, trained.day, 3, rules, fed);
    const auto expected = lp::train(state, 1, 1, allRegions, noDecay());
    for (std::size_t i = 0; i < lp::regionCount; ++i) near(trained.regions[i].condition, expected.regions[i].condition);
    auto profile = exampleProfile();
    profile.morphs[0].nutritionAbove = 0.7;
    profile.morphs[0].nutritionBelow = -0.6;
    near(lp::evaluate(state, profile).at("Muscle"), 0);
    near(lp::evaluate(state, profile, true).at("Muscle"), 0.35, 1e-6);
    state.nutrition.reserve = -0.5;
    near(lp::evaluate(state, profile, true).at("Muscle"), -0.3, 1e-6);
    profile.morphs[0].nutritionAbove = nan;
    check(!lp::valid(profile), "nonfinite nutrition coefficient accepted");
}

void serializationLegacyNutritionMigration()
{
    const auto original = serializableState();
    auto bytes = lp::encode(original);
    // Exact historical schema-1 payload: unchanged first 160 payload bytes.
    bytes.erase(bytes.begin() + 172, bytes.begin() + 188);
    write32(bytes, 4, 1);
    write32(bytes, 8, 160);
    repairChecksum(bytes);
    check(bytes.size() == 176, "legacy fixture layout");
    auto restored = lp::initialState(0);
    check(lp::decode(bytes, restored), "legacy schema no longer loads");
    check(same(original, restored), "legacy muscle/quota migration lost data");
    near(restored.nutrition.reserve, 0);
    near(restored.nutrition.day, restored.day);
    check(lp::encode(restored).size() == 192, "legacy state was not upgraded on write");
    const auto sentinel = restored;
    bytes[28] ^= 1;
    check(!lp::decode(bytes, restored) && same(sentinel, restored), "corrupt legacy decode not atomic");
}

void exactMorphRemovalIgnoresUpdateThreshold()
{
    constexpr double epsilon = 0.002;
    float owned = 0.0F;
    bool hasOwned = false;
    const auto apply = [&](float value) {
        switch (lp::morphWrite(owned, value, epsilon, false)) {
        case lp::MorphWrite::keep: break;
        case lp::MorphWrite::set: owned = value; hasOwned = true; break;
        case lp::MorphWrite::clear: owned = 0.0F; hasOwned = false; break;
        }
    };
    apply(0.0035F);
    check(hasOwned && owned == 0.0035F, "initial owned contribution was suppressed");
    apply(0.001F);
    check(hasOwned && owned == 0.001F, "small nonzero contribution was not reached");
    apply(0.0F);
    check(!hasOwned && owned == 0.0F, "sub-threshold contribution survived exact removal");
    check(lp::morphWrite(0.001F, 0.0015F, epsilon, false) == lp::MorphWrite::keep,
        "ordinary nonzero epsilon suppression changed");
    check(lp::morphWrite(0.001F, 0.0015F, epsilon, true) == lp::MorphWrite::set,
        "reset must restore even a small nonzero contribution");
    check(lp::morphWrite(-0.001F, -0.0F, epsilon, false) == lp::MorphWrite::clear,
        "negative contribution survived exact removal");
    check(lp::morphWrite(0.0F, 0.0F, epsilon, false) == lp::MorphWrite::keep,
        "already absent contribution triggered a redundant update");
    check(lp::morphWrite(0.1F, std::numeric_limits<float>::quiet_NaN(), epsilon, false) == lp::MorphWrite::keep,
        "nonfinite desired contribution was written");
    check(lp::morphWrite(std::numeric_limits<float>::quiet_NaN(), 0.0F, epsilon, false) == lp::MorphWrite::clear,
        "nonfinite previous contribution survived removal");
}
} // namespace

int main()
{
    struct Test {
        const char* name;
        void (*run)();
    };
    const Test tests[]{
        {"initial state and clock bounds", initialStateAndClockBounds},
        {"rules validation", rulesValidation},
        {"state validation", stateValidation},
        {"grace and decline below initial", graceAndDeclineBelowInitial},
        {"exact grace overlap and partition invariance", exactGraceOverlapAndPartitionInvariance},
        {"training gain and regional isolation", trainingGainAndRegionalIsolation},
        {"training advances before gain", trainingAdvancesBeforeApplyingGain},
        {"daily caps and calendar reset", dailyCapsAndCalendarReset},
        {"capped activity refreshes grace", cappedActivityRefreshesGrace},
        {"lowered caps preserve consumed load", loweredCapsDoNotEraseConsumedLoad},
        {"finite extreme activity and bounds", finiteExtremeActivityAndBounds},
        {"training partition invariance", trainingPartitionInvariance},
        {"invalid inputs and rollback atomicity", rollbackNonfiniteAndInvalidInputAtomicity},
        {"morph signs sums clamps and zeros", morphSignsSumsClampsAndZeros},
        {"profile validation and unsupported", profileValidationAndUnsupported},
        {"morph extreme finite coefficients", morphExtremeFiniteCoefficients},
        {"provider output-name identity", morphProviderIdentityValidation},
        {"shared projection named bindings and numeric preservation", sharedProjectionBindingRegression},
        {"serialization round trip and layout", serializationRoundTripAndStableLayout},
        {"serialization truncation corruption atomicity", serializationRejectsTruncationTrailingAndCorruptionAtomically},
        {"serialization payload validation", serializationValidatesPayloadEvenWithValidChecksum},
        {"nutrition standalone disabled and partition invariance", nutritionStandaloneAndDisabled},
        {"nutrition Survival source and fitness independence", nutritionSurvivalAndIndependence},
        {"legacy state migration retains regions and quotas", serializationLegacyNutritionMigration},
        {"exact morph removal ignores update threshold", exactMorphRemovalIgnoresUpdateThreshold},
    };
    unsigned failed = 0;
    for (const auto& test : tests) {
        try {
            test.run();
            std::cout << "PASS: " << test.name << '\n';
        } catch (const std::exception& error) {
            ++failed;
            std::cerr << "FAIL: " << test.name << ": " << error.what() << '\n';
        } catch (...) {
            ++failed;
            std::cerr << "FAIL: " << test.name << ": unknown exception\n";
        }
    }
    std::cout << (std::size(tests) - failed) << '/' << std::size(tests) << " tests passed\n";
    return failed == 0 ? 0 : 1;
}
