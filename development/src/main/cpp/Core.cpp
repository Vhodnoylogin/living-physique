#include "living_physique/Core.hpp"
#include "Projection.h"

#include <algorithm>
#include <bit>
#include <cmath>
#include <limits>
#include <stdexcept>

static_assert(morph_matrix::interfaceVersion == 1);

namespace lp {
namespace {
constexpr double maximumDayExclusive = 9223372036854775808.0; // 2^63
constexpr std::uint32_t schema = 2;
constexpr std::uint32_t legacyPayloadSize = 16 + regionCount * 24;
constexpr std::uint32_t payloadSize = legacyPayloadSize + 16;
constexpr std::size_t encodedSize = 12 + payloadSize + 4;
static_assert(sizeof(double) == 8 && std::numeric_limits<double>::is_iec559);

bool validDay(double day) noexcept
{
    // The exclusive upper bound makes floor(day) -> int64_t well-defined.
    return std::isfinite(day) && day >= 0.0 && day < maximumDayExclusive;
}

bool nonnegativeFinite(double value) noexcept
{
    return std::isfinite(value) && value >= 0.0;
}

bool sameMorphIdentityImpl(std::string_view left, std::string_view right) noexcept
{
    if (left.size() != right.size()) return false;
    constexpr auto foldAscii = [](char value) {
        return value >= 'A' && value <= 'Z' ? static_cast<char>(value + ('a' - 'A')) : value;
    };
    for (std::size_t index = 0; index < left.size(); ++index)
        if (foldAscii(left[index]) != foldAscii(right[index])) return false;
    return true;
}

double attenuation(double rate, double interval) noexcept
{
    if (rate == 0.0 || interval == 0.0) {
        return 1.0;
    }
    if (interval > 1.0 && rate > std::numeric_limits<double>::max() / interval) {
        return 0.0;
    }
    return std::exp(-rate * interval);
}

void require(bool condition, const char* message)
{
    if (!condition) {
        throw std::invalid_argument(message);
    }
}

void append32(std::vector<std::uint8_t>& bytes, std::uint32_t value)
{
    for (unsigned shift = 0; shift < 32; shift += 8) {
        bytes.push_back(static_cast<std::uint8_t>(value >> shift));
    }
}

void append64(std::vector<std::uint8_t>& bytes, std::uint64_t value)
{
    for (unsigned shift = 0; shift < 64; shift += 8) {
        bytes.push_back(static_cast<std::uint8_t>(value >> shift));
    }
}

std::uint32_t read32(std::span<const std::uint8_t> bytes, std::size_t offset) noexcept
{
    std::uint32_t value = 0;
    for (unsigned shift = 0; shift < 32; shift += 8) {
        value |= static_cast<std::uint32_t>(bytes[offset++]) << shift;
    }
    return value;
}

std::uint64_t read64(std::span<const std::uint8_t> bytes, std::size_t offset) noexcept
{
    std::uint64_t value = 0;
    for (unsigned shift = 0; shift < 64; shift += 8) {
        value |= static_cast<std::uint64_t>(bytes[offset++]) << shift;
    }
    return value;
}

std::uint32_t checksum(std::span<const std::uint8_t> bytes) noexcept
{
    // FNV-1a detects accidental corruption; it is not an authentication code.
    std::uint32_t hash = 2166136261u;
    for (const auto byte : bytes) {
        hash = (hash ^ byte) * 16777619u;
    }
    return hash;
}
} // namespace

bool sameMorphIdentity(std::string_view left, std::string_view right) noexcept
{
    return sameMorphIdentityImpl(left, right);
}

std::string_view responseName(Response response) noexcept
{
    switch (response) {
    case Response::linear: return "linear";
    case Response::signedSmoothstep: return "signedSmoothstep";
    }
    return "invalid";
}

struct CompiledProjection {
    std::vector<MorphRule> source;
    bool supported{};
    unsigned schemaVersion{};
    Response athleticResponse{}, nutritionResponse{};
    std::vector<morph_matrix::Edge> edges;
    std::vector<morph_matrix::Target> targets;
};

bool valid(const Rules& rules) noexcept
{
    if (!nonnegativeFinite(rules.graceDays) || !nonnegativeFinite(rules.dailyLimit)) {
        return false;
    }
    for (std::size_t i = 0; i < regionCount; ++i) {
        if (!nonnegativeFinite(rules.gain[i]) || !nonnegativeFinite(rules.decay[i])) {
            return false;
        }
    }
    return true;
}

bool valid(const NutritionRules& rules) noexcept
{
    return rules.mode >= NutritionMode::off && rules.mode <= NutritionMode::automatic &&
        std::isfinite(rules.basalPerDay) && rules.basalPerDay >= 0.001 && rules.basalPerDay <= 1000 &&
        std::isfinite(rules.reserveDays) && rules.reserveDays >= 0.01 && rules.reserveDays <= 10000 &&
        std::isfinite(rules.maxMeal) && rules.maxMeal > 0 && rules.maxMeal <= 1000 &&
        std::isfinite(rules.foodPortion) && rules.foodPortion > 0 && rules.foodPortion <= rules.maxMeal;
}
bool valid(const NutritionState& state) noexcept
{
    return validDay(state.day) && std::isfinite(state.reserve) && state.reserve >= -1 && state.reserve <= 1;
}
bool valid(const SurvivalSample& sample) noexcept
{
    return (!sample.available || sample.modeKnown) && std::isfinite(sample.hunger) &&
        sample.hunger >= 0 && sample.hunger <= 1 && std::isfinite(sample.wellFedThreshold) &&
        sample.wellFedThreshold >= 0 && sample.wellFedThreshold < 1;
}
std::string_view nutritionModeName(NutritionMode mode) noexcept
{
    switch (mode) {
    case NutritionMode::off: return "off";
    case NutritionMode::standalone: return "standalone";
    case NutritionMode::survival: return "survival";
    case NutritionMode::automatic: return "auto";
    }
    return "invalid";
}
std::string_view nutritionSourceName(NutritionSource source) noexcept
{
    switch (source) {
    case NutritionSource::off: return "off";
    case NutritionSource::standalone: return "standalone";
    case NutritionSource::survival: return "survival";
    case NutritionSource::unavailable: return "unavailable";
    }
    return "invalid";
}
NutritionSource nutritionSource(const NutritionRules& rules, const SurvivalSample& sample)
{
    require(valid(rules), "invalid nutrition rules");
    require(valid(sample), "invalid survival sample");
    switch (rules.mode) {
    case NutritionMode::off: return NutritionSource::off;
    case NutritionMode::standalone: return NutritionSource::standalone;
    case NutritionMode::survival:
        return sample.available && sample.enabled ? NutritionSource::survival : NutritionSource::unavailable;
    case NutritionMode::automatic:
        if (!sample.modeKnown) return NutritionSource::unavailable;
        return sample.enabled ? (sample.available ? NutritionSource::survival : NutritionSource::unavailable)
            : NutritionSource::standalone;
    }
    throw std::invalid_argument("invalid nutrition mode");
}
NutritionState advanceNutrition(const NutritionState& state, double day,
    const NutritionRules& rules, const SurvivalSample& sample)
{
    require(valid(state), "invalid nutrition state");
    require(validDay(day) && day >= state.day, "nutrition clock must be finite and monotonic");
    const auto source = nutritionSource(rules, sample);
    NutritionState next{state.reserve, day};
    const auto elapsed = day - state.day;
    if (source == NutritionSource::standalone) {
        next.reserve = std::clamp(state.reserve - elapsed / rules.reserveDays, -1.0, 1.0);
    } else if (source == NutritionSource::survival) {
        // Survival owns hunger. Its observed hunger replaces standalone basal
        // demand, rather than applying a second hunger simulation. One sample
        // is held over this interval; missing history is not reconstructed.
        const auto deprivation = std::max(0.0, sample.hunger - sample.wellFedThreshold) /
            (1.0 - sample.wellFedThreshold);
        next.reserve = std::clamp(state.reserve - deprivation * (elapsed / rules.reserveDays), -1.0, 1.0);
    }
    return next;
}
NutritionState feedNutrition(const NutritionState& state, double day, double portions,
    const NutritionRules& rules, const SurvivalSample& sample)
{
    require(valid(rules), "invalid nutrition rules");
    require(std::isfinite(portions) && portions > 0 && portions <= rules.maxMeal,
        "food portions must be finite, positive, and at most maxMeal");
    auto next = advanceNutrition(state, day, rules, sample);
    const auto source = nutritionSource(rules, sample);
    if (source == NutritionSource::standalone ||
        (source == NutritionSource::survival && sample.hunger < sample.wellFedThreshold)) {
        // In Survival, ordinary hunger relief is entirely owned by Bethesda.
        // Only food observed below the stage-1 boundary adds body reserve.
        // This low-hunger gate does not inspect Bethesda's private hasBonus.
        next.reserve = std::clamp(next.reserve + portions / rules.basalPerDay / rules.reserveDays, -1.0, 1.0);
    }
    return next;
}
NutritionState expendNutrition(const NutritionState& state, double day, double portions,
    const NutritionRules& rules, const SurvivalSample& sample)
{
    require(std::isfinite(portions) && portions >= 0, "activity energy must be finite and nonnegative");
    auto next = advanceNutrition(state, day, rules, sample);
    const auto source = nutritionSource(rules, sample);
    if (source == NutritionSource::standalone || source == NutritionSource::survival) {
        // Divide before multiplying and clamp against remaining reserve first,
        // so even a finite extreme integration demand cannot overflow.
        const auto remainingPortions = (next.reserve + 1.0) * rules.basalPerDay * rules.reserveDays;
        next.reserve = portions >= remainingPortions ? -1.0 :
            std::clamp(next.reserve - portions / rules.basalPerDay / rules.reserveDays, -1.0, 1.0);
    }
    return next;
}

bool valid(const State& state) noexcept
{
    if (!validDay(state.day) || state.quotaDay != static_cast<std::int64_t>(std::floor(state.day)) ||
        !valid(state.nutrition) || state.nutrition.day > state.day) {
        return false;
    }
    for (const auto& region : state.regions) {
        if (!std::isfinite(region.condition) || region.condition < -1.0 || region.condition > 1.0 ||
            !nonnegativeFinite(region.lastActiveDay) || region.lastActiveDay > state.day ||
            !nonnegativeFinite(region.dailyLoad)) {
            return false;
        }
    }
    return true;
}

State initialState(double day)
{
    require(validDay(day), "initial day must be finite, nonnegative, and below 2^63");
    State state{};
    state.day = day;
    state.quotaDay = static_cast<std::int64_t>(std::floor(day));
    state.nutrition.day = day;
    for (auto& region : state.regions) {
        region.lastActiveDay = day;
    }
    return state;
}

State advance(const State& state, double day, const Rules& rules)
{
    require(valid(state), "invalid simulation state");
    require(valid(rules), "invalid simulation rules");
    require(validDay(day) && day >= state.day, "simulation clock must be finite and monotonic");

    State next = state;
    next.day = day;
    next.quotaDay = static_cast<std::int64_t>(std::floor(day));
    for (std::size_t i = 0; i < regionCount; ++i) {
        auto& region = next.regions[i];
        const double decayStart = std::max(state.day, region.lastActiveDay + rules.graceDays);
        if (day > decayStart) {
            region.condition = std::clamp(
                -1.0 + (region.condition + 1.0) * attenuation(rules.decay[i], day - decayStart),
                -1.0, 1.0);
        }
        if (next.quotaDay != state.quotaDay) {
            region.dailyLoad = 0.0;
        }
    }
    return next;
}

State train(const State& state, double day, double units,
            const Regions& weights, const Rules& rules)
{
    require(nonnegativeFinite(units), "activity units must be finite and nonnegative");
    for (const double weight : weights) {
        require(nonnegativeFinite(weight), "activity weights must be finite and nonnegative");
    }
    State next = advance(state, day, rules);
    for (std::size_t i = 0; i < regionCount; ++i) {
        if (units == 0.0 || weights[i] == 0.0) {
            continue;
        }
        auto& region = next.regions[i];
        const double remaining = std::max(0.0, rules.dailyLimit - region.dailyLoad);
        // Cap before multiplying so finite but huge activity cannot overflow.
        const double accepted = units >= remaining / weights[i]
                                    ? remaining
                                    : units * weights[i];
        if (accepted > 0.0) {
            region.dailyLoad = std::min(rules.dailyLimit, region.dailyLoad + accepted);
            region.condition = std::clamp(
                1.0 - (1.0 - region.condition) * attenuation(rules.gain[i], accepted),
                -1.0, 1.0);
        }
        // Positive activity preserves the grace period even after today's cap.
        region.lastActiveDay = day;
    }
    return next;
}

bool valid(const Profile& profile) noexcept
{
    if (profile.id.empty() || profile.id.find('\0') != std::string::npos ||
        (!profile.supported && !profile.morphs.empty()) ||
        (profile.schemaVersion != 1 && profile.schemaVersion != 2) ||
        responseName(profile.athleticResponse) == "invalid" || responseName(profile.nutritionResponse) == "invalid") {
        return false;
    }
    constexpr double floatLimit = static_cast<double>(std::numeric_limits<float>::max());
    for (std::size_t index = 0; index < profile.morphs.size(); ++index) {
        const auto& morph = profile.morphs[index];
        if (morph.name.empty() || morph.name.find('\0') != std::string::npos ||
            !std::isfinite(morph.minimum) || !std::isfinite(morph.maximum) ||
            morph.minimum > 0.0 || morph.maximum < 0.0 ||
            morph.minimum > morph.maximum || morph.minimum < -floatLimit || morph.maximum > floatLimit ||
            !std::isfinite(morph.nutritionBelow) || !std::isfinite(morph.nutritionAbove) ||
            (morph.athleticResponse && responseName(*morph.athleticResponse) == "invalid") ||
            (morph.nutritionResponse && responseName(*morph.nutritionResponse) == "invalid")) {
            return false;
        }
        for (std::size_t previous = 0; previous < index; ++previous) {
            if (sameMorphIdentity(profile.morphs[previous].name, morph.name)) {
                return false;
            }
        }
        for (std::size_t i = 0; i < regionCount; ++i) {
            if (!std::isfinite(morph.below[i]) || !std::isfinite(morph.above[i])) {
                return false;
            }
        }
    }
    return true;
}

void compileProfile(Profile& profile)
{
    require(valid(profile), "invalid morph profile");
    auto plan = std::make_shared<CompiledProjection>();
    plan->source = profile.morphs;
    plan->supported = profile.supported;
    plan->schemaVersion = profile.schemaVersion;
    plan->athleticResponse = profile.athleticResponse;
    plan->nutritionResponse = profile.nutritionResponse;
    constexpr std::size_t inputCount = regionCount + 1;
    require(profile.morphs.size() <= std::numeric_limits<std::size_t>::max() / inputCount,
        "morph profile exceeds numerical index range");
    plan->edges.reserve(profile.morphs.size() * inputCount);
    plan->targets.reserve(profile.morphs.size());
    for (std::size_t target = 0; target < profile.morphs.size(); ++target) {
        const auto& morph = profile.morphs[target];
        plan->targets.push_back({morph.minimum, morph.maximum, 1.0});
        for (std::size_t input = 0; input < inputCount; ++input) {
            const bool nutrition = input == regionCount;
            const auto response = nutrition ? morph.nutritionResponse.value_or(profile.nutritionResponse)
                                            : morph.athleticResponse.value_or(profile.athleticResponse);
            const double gain = nutrition ? morph.nutritionAbove : morph.above[input];
            const double negativeGain = nutrition ? morph.nutritionBelow : morph.below[input];
            if (profile.schemaVersion == 2 && gain == 0.0 && negativeGain == 0.0) continue;
            plan->edges.push_back({.input = input, .target = target,
                .function = response == Response::linear ? 6U : morph_matrix::signedEndpointSmoothstep,
                .gain = gain, .negativeGain = negativeGain});
        }
    }
    profile.projection = std::move(plan);
}

std::shared_ptr<const CompiledProjection> bindProjection(const Profile& profile)
{
    require(valid(profile), "invalid morph profile");
    auto plan = profile.projection;
    if (!plan || plan->source != profile.morphs || plan->athleticResponse != profile.athleticResponse ||
        plan->nutritionResponse != profile.nutritionResponse || plan->supported != profile.supported ||
        plan->schemaVersion != profile.schemaVersion) {
        Profile bound = profile;
        compileProfile(bound);
        plan = std::move(bound.projection);
    }
    return plan;
}

MorphValues evaluate(const State& state, const Profile& profile, bool includeNutrition)
{
    return evaluate(state, *bindProjection(profile), includeNutrition);
}

MorphValues evaluate(const State& state, const CompiledProjection& projection, bool includeNutrition)
{
    require(valid(state), "invalid simulation state");
    MorphValues values;
    if (!projection.supported) return values;
    // The shared evaluator owns every endpoint product, both layers' single
    // reduction, the one output bound and final binary32 rounding.
    constexpr std::size_t inputCount = regionCount + 1;
    std::array<double, inputCount> inputs{};
    for (std::size_t index = 0; index < regionCount; ++index)
        inputs[index] = state.regions[index].condition;
    if (includeNutrition) inputs[regionCount] = state.nutrition.reserve;
    std::vector<morph_matrix::Workspace> work(projection.targets.size());
    std::vector<double> outputs(projection.targets.size());
    const morph_matrix::NumericPolicy policy{
        .reduction = morph_matrix::Reduction::scaledCompensated,
        .result = morph_matrix::Precision::binary32};
    const auto status = morph_matrix::evaluate(inputCount, projection.edges.size(),
        projection.targets.size(),
        [&](std::size_t index) noexcept { return inputs[index]; },
        [&](std::size_t index) noexcept {
            auto edge = projection.edges[index];
            if (!includeNutrition && edge.input == regionCount) edge.gain = edge.negativeGain = 0.0;
            return edge;
        },
        [&](std::size_t index) noexcept {
            return projection.targets[index];
        }, work.data(), policy,
        [&](std::size_t index, double value) noexcept { outputs[index] = value; });
    require(status == morph_matrix::EvaluationStatus::ok, "invalid numerical projection");
    for (std::size_t index = 0; index < projection.source.size(); ++index) {
        values.emplace(projection.source[index].name, static_cast<float>(outputs[index]));
    }
    return values;
}

std::vector<std::uint8_t> encode(const State& state)
{
    require(valid(state), "cannot encode invalid simulation state");
    // Schema 2, exactly 192 bytes, all integers and IEEE-754 doubles little endian:
    // [0..3] "LPST", [4..7] u32 schema, [8..11] u32 payload size (176),
    // [12..19] day f64, [20..27] quotaDay i64, then six regions in enum order,
    // each condition f64, lastActiveDay f64, dailyLoad f64 (24 bytes).
    // Nutrition reserve/day f64 follow at offsets 172/180. The final u32 is
    // FNV-1a over every preceding byte, including the header.
    std::vector<std::uint8_t> bytes;
    bytes.reserve(encodedSize);
    bytes.insert(bytes.end(), {'L', 'P', 'S', 'T'});
    append32(bytes, schema);
    append32(bytes, payloadSize);
    append64(bytes, std::bit_cast<std::uint64_t>(state.day));
    append64(bytes, std::bit_cast<std::uint64_t>(state.quotaDay));
    for (const auto& region : state.regions) {
        append64(bytes, std::bit_cast<std::uint64_t>(region.condition));
        append64(bytes, std::bit_cast<std::uint64_t>(region.lastActiveDay));
        append64(bytes, std::bit_cast<std::uint64_t>(region.dailyLoad));
    }
    append64(bytes, std::bit_cast<std::uint64_t>(state.nutrition.reserve));
    append64(bytes, std::bit_cast<std::uint64_t>(state.nutrition.day));
    append32(bytes, checksum(bytes));
    return bytes;
}

bool decode(std::span<const std::uint8_t> bytes, State& result) noexcept
{
    if (bytes.size() < 16 || bytes[0] != 'L' || bytes[1] != 'P' ||
        bytes[2] != 'S' || bytes[3] != 'T') return false;
    const auto version = read32(bytes, 4);
    const bool legacy = version == 1;
    const auto expectedPayload = legacy ? legacyPayloadSize : payloadSize;
    if ((!legacy && version != schema) || bytes.size() != 16 + expectedPayload ||
        read32(bytes, 8) != expectedPayload ||
        read32(bytes, bytes.size() - 4) != checksum(bytes.first(bytes.size() - 4))) {
        return false;
    }
    State candidate{};
    candidate.day = std::bit_cast<double>(read64(bytes, 12));
    candidate.quotaDay = std::bit_cast<std::int64_t>(read64(bytes, 20));
    std::size_t offset = 28;
    for (auto& region : candidate.regions) {
        region.condition = std::bit_cast<double>(read64(bytes, offset));
        region.lastActiveDay = std::bit_cast<double>(read64(bytes, offset + 8));
        region.dailyLoad = std::bit_cast<double>(read64(bytes, offset + 16));
        offset += 24;
    }
    candidate.nutrition = legacy ? NutritionState{0.0, candidate.day} : NutritionState{
        std::bit_cast<double>(read64(bytes, offset)), std::bit_cast<double>(read64(bytes, offset + 8))};
    if (!valid(candidate)) {
        return false;
    }
    result = candidate;
    return true;
}
} // namespace lp
