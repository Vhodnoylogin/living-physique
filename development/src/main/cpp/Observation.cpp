#include "living_physique/Observation.hpp"
#include "living_physique/Deferred.hpp"

#include <nlohmann/json.hpp>
#include <algorithm>
#include <cmath>
#include <limits>
#include <stdexcept>
#include <string_view>

namespace lp {
namespace {
using Json = nlohmann::json;
constexpr std::size_t maximumBytes = 1024 * 1024;
constexpr double maximumDayExclusive = 9223372036854775808.0;

bool utf8(std::string_view text) noexcept {
    std::uint32_t point{}, minimum{};
    unsigned continuation{};
    for (const unsigned char byte : text) {
        if (continuation) {
            if ((byte & 0xC0u) != 0x80u) return false;
            point = (point << 6) | (byte & 0x3Fu);
            if (!--continuation && (point < minimum || point > 0x10FFFFu ||
                (point >= 0xD800u && point <= 0xDFFFu))) return false;
        } else if (byte < 0x80u) {
            if (!byte) return false;
        } else if (byte >= 0xC2u && byte <= 0xDFu) {
            point = byte & 0x1Fu; minimum = 0x80u; continuation = 1;
        } else if (byte >= 0xE0u && byte <= 0xEFu) {
            point = byte & 0x0Fu; minimum = 0x800u; continuation = 2;
        } else if (byte >= 0xF0u && byte <= 0xF4u) {
            point = byte & 0x07u; minimum = 0x10000u; continuation = 3;
        } else return false;
    }
    return continuation == 0;
}

void append32(std::vector<std::uint8_t>& bytes, std::uint32_t value) {
    for (unsigned shift = 0; shift < 32; shift += 8)
        bytes.push_back(static_cast<std::uint8_t>(value >> shift));
}
std::uint32_t read32(std::span<const std::uint8_t> bytes, std::size_t offset) noexcept {
    std::uint32_t value{};
    for (unsigned shift = 0; shift < 32; shift += 8)
        value |= static_cast<std::uint32_t>(bytes[offset++]) << shift;
    return value;
}
std::uint32_t checksum(std::span<const std::uint8_t> bytes) noexcept {
    std::uint32_t hash = 2166136261u;
    for (const auto byte : bytes) hash = (hash ^ byte) * 16777619u;
    return hash;
}
bool boundedDepth(std::span<const std::uint8_t> json) noexcept {
    bool quoted{}, escaped{};
    unsigned depth{};
    for (const auto byte : json) {
        if (quoted) {
            if (escaped) escaped = false;
            else if (byte == '\\') escaped = true;
            else if (byte == '"') quoted = false;
        } else if (byte == '"') quoted = true;
        else if (byte == '[' || byte == '{') {
            if (++depth > 8) return false;
        } else if (byte == ']' || byte == '}') {
            if (!depth) return false;
            --depth;
        }
    }
    return !quoted && !depth;
}
std::uint32_t unsigned32(const Json& value) {
    if (!value.is_number_integer() || (!value.is_number_unsigned() && value.get<std::int64_t>() < 0))
        throw std::invalid_argument("Observation integer required");
    const auto result = value.get<std::uint64_t>();
    if (result > std::numeric_limits<std::uint32_t>::max())
        throw std::invalid_argument("Observation integer overflow");
    return static_cast<std::uint32_t>(result);
}
double number(const Json& value) {
    if (!value.is_number()) throw std::invalid_argument("Observation number required");
    const auto result = value.get<double>();
    if (!std::isfinite(result)) throw std::invalid_argument("Observation finite number required");
    return result;
}
} // namespace

bool valid(const ObservationOrigin& origin) noexcept {
    switch (origin.state) {
    case OriginState::unknown: return !origin.base && !origin.race;
    case OriginState::eligible:
    case OriginState::ineligible: return origin.base && origin.race;
    case OriginState::invalidated: return (!origin.base) == (!origin.race);
    }
    return false;
}
bool eligible(const ObservationOrigin& origin) noexcept {
    return origin.state == OriginState::eligible && valid(origin);
}
bool sameEligibleOrigin(const ObservationOrigin& captured, const ObservationOrigin& current) noexcept {
    return eligible(captured) && eligible(current) && captured == current;
}
void invalidate(ObservationOrigin& origin) noexcept {
    origin.state = OriginState::invalidated;
}
bool valid(const Observation& observation) noexcept {
    if (!valid(observation.actorOrigin) || !valid(observation.targetOrigin) ||
        (observation.foodSample && (observation.kind != ObservationKind::food || !valid(*observation.foodSample))) ||
        (observation.foodRules && (observation.kind != ObservationKind::food || !valid(*observation.foodRules))) ||
        (!observation.actor && observation.actorOrigin.state != OriginState::unknown) ||
        (!observation.target && observation.targetOrigin.state != OriginState::unknown) ||
        !std::isfinite(observation.day) || (observation.day != -1.0 &&
        (observation.day < 0 || observation.day >= maximumDayExclusive)) ||
        !std::isfinite(observation.units) || observation.units <= 0 || observation.units > 10000)
        return false;
    switch (observation.kind) {
    case ObservationKind::hit:
        return (observation.actor || observation.target) && observation.activity.empty() && observation.units == 1;
    case ObservationKind::food:
        return observation.actor && observation.source && !observation.target &&
            !observation.blocked && !observation.power && !observation.bash &&
            observation.activity.empty() && observation.units == 1;
    case ObservationKind::activity:
        return observation.actor && !observation.target && !observation.source &&
            !observation.blocked && !observation.power && !observation.bash &&
            !observation.activity.empty() && observation.activity.size() <= 128 && utf8(observation.activity);
    }
    return false;
}

bool ObservationInbox::push(Observation observation) {
    if (pending_.size() >= capacity || !valid(observation)) return false;
    const auto actor = observation.actor;
    const auto target = observation.target != actor ? observation.target : 0;
    bool actorCounted{}, targetCounted{};
    const auto undo = [&](std::uint32_t id) {
        const auto found = counts_.find(id);
        if (!--found->second) counts_.erase(found);
    };
    try {
        if (actor) { ++counts_[actor]; actorCounted = true; }
        if (target) { ++counts_[target]; targetCounted = true; }
        pending_.push_back(std::move(observation));
    } catch (...) {
        if (actorCounted) undo(actor);
        if (targetCounted) undo(target);
        throw;
    }
    return true;
}
std::vector<Observation> ObservationInbox::pop(std::size_t maximum) {
    maximum = std::min(maximum, pending_.size());
    std::vector<Observation> result;
    result.reserve(maximum);
    while (result.size() < maximum) {
        result.push_back(pending_.front());
        acknowledgeFront();
    }
    return result;
}
void ObservationInbox::acknowledgeFront() noexcept {
    const auto& observation = pending_.front();
    const auto decrement = [&](std::uint32_t id) {
        if (!id) return;
        const auto found = counts_.find(id);
        if (!--found->second) counts_.erase(found);
    };
    decrement(observation.actor);
    if (observation.target != observation.actor) decrement(observation.target);
    pending_.pop_front();
}
std::vector<Observation> ObservationInbox::snapshot() const {
    return {pending_.begin(), pending_.end()};
}
bool ObservationInbox::restore(std::span<const Observation> observations) {
    if (observations.size() > capacity ||
        !std::all_of(observations.begin(), observations.end(), [](const auto& value) { return valid(value); }))
        return false;
    std::deque<Observation> candidate(observations.begin(), observations.end());
    std::unordered_map<std::uint32_t, std::size_t> counts;
    for (const auto& observation : observations) {
        if (observation.actor) ++counts[observation.actor];
        if (observation.target && observation.target != observation.actor) ++counts[observation.target];
    }
    pending_.swap(candidate);
    counts_.swap(counts);
    return true;
}
bool ObservationInbox::stampUnassigned(double day) noexcept {
    if (!std::isfinite(day) || day < 0 || day >= maximumDayExclusive) return false;
    for (auto& observation : pending_)
        if (observation.day == -1.0) observation.day = day;
    return true;
}
bool ObservationInbox::freezeFoodSample(const SurvivalSample& sample) noexcept {
    if (pending_.empty() || pending_.front().kind != ObservationKind::food || !valid(sample)) return false;
    auto& frozen = pending_.front().foodSample;
    if (!frozen) frozen = sample;
    return true;
}
bool ObservationInbox::prepareFood(DeferredCommand& boundary) noexcept {
    if (pending_.empty() || pending_.front().kind != ObservationKind::food) return false;
    auto& meal = pending_.front();
    const auto rules = meal.foodRules.value_or(boundary.nutrition);
    if (!valid(rules) || !freezeFoodSample(boundary.sample)) return false;
    meal.foodRules = rules;
    boundary.kind = CommandKind::food;
    boundary.nutrition = rules;
    boundary.units = rules.foodPortion;
    boundary.sample = *meal.foodSample;
    return true;
}
bool ObservationInbox::canRefreshFoodSurvival(const DeferredCommand& meal, const DeferredCommand& current) const noexcept {
    return !pending_.empty() && pending_.front().kind == ObservationKind::food &&
        meal.sample != current.sample && meal.day <= current.day &&
        (meal.day == current.day || pendingFor(pending_.front().actor) == 1);
}
std::size_t ObservationInbox::pendingFor(std::uint32_t actor) const noexcept {
    const auto found = counts_.find(actor);
    return found == counts_.end() ? 0 : found->second;
}
std::size_t ObservationInbox::invalidateOrigins(std::uint32_t actor) noexcept {
    if (!actor) return 0;
    std::size_t changed{};
    for (auto& receipt : pending_) {
        const auto mark = [&](std::uint32_t id, ObservationOrigin& origin) {
            if (id == actor && origin.state != OriginState::invalidated) { invalidate(origin); ++changed; }
        };
        mark(receipt.actor, receipt.actorOrigin); mark(receipt.target, receipt.targetOrigin);
    }
    return changed;
}

std::vector<std::uint8_t> encodeObservations(std::span<const Observation> observations) {
    if (observations.size() > ObservationInbox::capacity)
        throw std::invalid_argument("Too many observations");
    auto payload = Json::array();
    for (const auto& observation : observations) {
        if (!valid(observation)) throw std::invalid_argument("Invalid observation");
        const auto origin = [](const ObservationOrigin& value) {
            return Json::array({static_cast<unsigned>(value.state), value.base, value.race});
        };
        const auto sample = observation.foodSample ? Json::array({observation.foodSample->available,
            observation.foodSample->enabled, observation.foodSample->hunger,
            observation.foodSample->wellFedThreshold, observation.foodSample->modeKnown}) : Json(nullptr);
        const auto rules = observation.foodRules ? Json::array({static_cast<unsigned>(observation.foodRules->mode),
            observation.foodRules->basalPerDay, observation.foodRules->reserveDays,
            observation.foodRules->foodPortion, observation.foodRules->maxMeal}) : Json(nullptr);
        payload.push_back(Json::array({static_cast<unsigned>(observation.kind), observation.actor,
            observation.target, observation.source, observation.blocked, observation.power,
            observation.bash, observation.activity, observation.units, observation.day,
            origin(observation.actorOrigin), origin(observation.targetOrigin), sample, rules}));
    }
    const auto json = payload.dump();
    if (json.size() > maximumBytes - 16) throw std::invalid_argument("Observation record exceeds 1 MiB");
    std::vector<std::uint8_t> bytes;
    bytes.reserve(json.size() + 16);
    bytes.insert(bytes.end(), {'L', 'P', 'I', 'N'});
    append32(bytes, observationSchemaVersion);
    append32(bytes, static_cast<std::uint32_t>(json.size()));
    bytes.insert(bytes.end(), json.begin(), json.end());
    append32(bytes, checksum(bytes));
    return bytes;
}
bool decodeObservations(std::span<const std::uint8_t> bytes, std::vector<Observation>& observations,
    std::uint32_t expectedVersion) noexcept {
    try {
        if (bytes.size() < 16 || bytes.size() > maximumBytes || bytes[0] != 'L' || bytes[1] != 'P' ||
            bytes[2] != 'I' || bytes[3] != 'N' ||
            read32(bytes, 8) != bytes.size() - 16 ||
            read32(bytes, bytes.size() - 4) != checksum(bytes.first(bytes.size() - 4))) return false;
        const auto schema = read32(bytes, 4);
        if (schema < 1 || schema > observationSchemaVersion || (expectedVersion && schema != expectedVersion)) return false;
        const auto payload = bytes.subspan(12, bytes.size() - 16);
        if (!boundedDepth(payload)) return false;
        const auto root = Json::parse(payload.begin(), payload.end());
        if (!root.is_array() || root.size() > ObservationInbox::capacity) return false;
        constexpr std::size_t fields[] = {10, 12, 13, 14};
        std::vector<Observation> candidate;
        candidate.reserve(root.size());
        for (const auto& row : root) {
            if (!row.is_array() || row.size() != fields[schema - 1]) return false;
            const auto kind = unsigned32(row[0]);
            if (kind > static_cast<unsigned>(ObservationKind::activity)) return false;
            Observation observation;
            observation.kind = static_cast<ObservationKind>(kind);
            observation.actor = unsigned32(row[1]);
            observation.target = unsigned32(row[2]);
            observation.source = unsigned32(row[3]);
            observation.blocked = row[4].get<bool>();
            observation.power = row[5].get<bool>();
            observation.bash = row[6].get<bool>();
            observation.activity = row[7].get<std::string>();
            observation.units = number(row[8]);
            observation.day = number(row[9]);
            if (schema >= 2) {
                const auto origin = [](const Json& value) {
                    if (!value.is_array() || value.size() != 3) throw std::invalid_argument("Invalid observation origin");
                    const auto state = unsigned32(value[0]);
                    if (state > static_cast<unsigned>(OriginState::invalidated)) throw std::invalid_argument("Invalid origin state");
                    return ObservationOrigin{static_cast<OriginState>(state), unsigned32(value[1]), unsigned32(value[2])};
                };
                observation.actorOrigin = origin(row[10]); observation.targetOrigin = origin(row[11]);
            }
            if (schema >= 3 && !row[12].is_null()) {
                const auto& sample = row[12];
                if (!sample.is_array() || sample.size() != 5 || !sample[0].is_boolean() ||
                    !sample[1].is_boolean() || !sample[4].is_boolean()) return false;
                observation.foodSample = SurvivalSample{sample[0].get<bool>(), sample[1].get<bool>(),
                    number(sample[2]), number(sample[3]), sample[4].get<bool>()};
            }
            if (schema >= 4 && !row[13].is_null()) {
                const auto& rules = row[13];
                if (!rules.is_array() || rules.size() != 5) return false;
                const auto mode = unsigned32(rules[0]);
                if (mode > static_cast<unsigned>(NutritionMode::automatic)) return false;
                observation.foodRules = NutritionRules{static_cast<NutritionMode>(mode),
                    number(rules[1]), number(rules[2]), number(rules[3]), number(rules[4])};
            }
            if (!valid(observation)) return false;
            candidate.push_back(std::move(observation));
        }
        observations.swap(candidate);
        return true;
    } catch (...) { return false; }
}
} // namespace lp
