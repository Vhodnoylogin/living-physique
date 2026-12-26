#include "living_physique/Config.hpp"
#include "living_physique/Workbench.hpp"
#include <nlohmann/json.hpp>
#include <algorithm>
#include <bit>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <future>
#include <iostream>
#include <limits>
#include <stdexcept>

namespace {
using Json = nlohmann::json;
unsigned checks{};
void check(bool value, const char* message) { ++checks; if (!value) throw std::runtime_error(message); }
Json read(const std::filesystem::path& path) { std::ifstream f(path); Json j; f >> j; return j; }
const auto root = std::filesystem::path(__FILE__).parent_path().parent_path().parent_path().parent_path();
Json definition() {
    return {{"schema", 2}, {"id", "probe"}, {"description", "Two-layer test"}, {"supported", true},
        {"outputs", Json::array({{{"name", "MyMorph"}, {"minimum", -1}, {"maximum", 1}}})},
        {"matrices", {
            {"athletic", {{"response", "signedSmoothstep"}, {"rows", Json::array({
                {{"output", "mymorph"}, {"above", {{"arms", 1.25}}}, {"below", {{"arms", -.75}}}}})}}},
            {"nutrition", {{"response", "signedSmoothstep"}, {"rows", Json::array({
                {{"output", "MYMORPH"}, {"above", {{"reserve", -.5}}}, {"below", {{"reserve", -.25}}}}})}}}}}};
}
Json envelope(const Json& profile) {
    auto settings = read(root / "src/test/resources/legacy-schema1-3cfc8c8/settings.json");
    settings["maleProfile"] = settings["femaleProfile"] = "probe";
    return {{"settings", settings}, {"profiles", Json::array({profile})}};
}
lp::Profile parse(const Json& profile) { return lp::parseConfiguration(envelope(profile).dump()).profiles.at("probe"); }
void rejected(const auto& change) {
    auto j = definition(); change(j); bool failed = false;
    try { (void)parse(j); } catch (const std::exception&) { failed = true; }
    check(failed, "Malformed two-layer profile accepted");
}
void bindingAndResponses() {
    auto j = definition(); const auto p = parse(j);
    check(p.projection && p.schemaVersion == 2 && p.morphs.size() == 1, "Compiled union has one shared output");
    auto state = lp::initialState(0); const auto before = lp::encode(state);
    auto values = lp::evaluate(state, p, true);
    check(values.size() == 1 && values.contains("MyMorph") && !values.contains("mymorph"), "Output definition owns spelling");
    check(values.at("MyMorph") == 0 && !std::signbit(values.at("MyMorph")), "Neutral result is canonical zero");
    check(lp::encode(state) == before, "Projection changed physiology");
    state.regions[0].condition = .25;
    check(lp::evaluate(state, p, true).at("MyMorph") == .1953125F, "Inherited shared S quarter response");
    state.regions[0].condition = -.25;
    check(lp::evaluate(state, p, true).at("MyMorph") == -.1171875F, "Independent negative S endpoint");
    state.regions[0].condition = 1; state.nutrition.reserve = 1;
    check(lp::evaluate(state, p, true).at("MyMorph") == .75F, "Both layers sum before the single clamp");
    check(lp::evaluate(state, p, false).at("MyMorph") == 1.F, "Disabled nutrition contributes no term");
    auto huge = j;
    huge["matrices"]["athletic"]["rows"][0]["above"]["arms"] = std::numeric_limits<double>::max();
    huge["matrices"]["nutrition"]["rows"][0]["above"]["reserve"] = -std::numeric_limits<double>::max();
    check(lp::evaluate(state, parse(huge), true).at("MyMorph") == 0.F, "Layers retain huge-coefficient cancellation");
    huge["matrices"]["athletic"]["rows"][0]["above"]["arms"] = 16777217.;
    huge["matrices"]["nutrition"]["rows"][0]["above"]["reserve"] = -16777216.;
    check(lp::evaluate(state, parse(huge), true).at("MyMorph") == 1.F, "Layer terms are not rounded separately to float32");
    j["matrices"]["athletic"]["rows"][0]["response"] = "linear";
    state.regions[0].condition = .25; state.nutrition.reserve = 0;
    check(lp::evaluate(state, parse(j), true).at("MyMorph") == .3125F, "Row overrides layer response");
    j = definition(); j["matrices"]["athletic"].erase("response"); j["matrices"]["nutrition"].erase("response");
    check(lp::evaluate(state, parse(j), true).at("MyMorph") == .3125F, "Omitted response remains linear");
    auto changed = p; changed.morphs[0].above[0] = 2;
    check(lp::evaluate(state, changed).at("MyMorph") == .3125F, "Edited value profile cannot use stale compiled coefficients");
    check(lp::evaluate(state, p).at("MyMorph") == .1953125F, "Edited copy did not change immutable plan");
    float previous = -1;
    for (unsigned i = 0; i <= 100; ++i) {
        state.regions[0].condition = i / 100.;
        const auto value = lp::evaluate(state, p).at("MyMorph");
        check(value >= previous, "Positive branch must be monotone"); previous = value;
    }
    auto onlyReserve = definition(); onlyReserve["matrices"]["athletic"]["rows"] = Json::array();
    state.nutrition.reserve = -1;
    const auto zero = lp::evaluate(state, parse(onlyReserve), false).at("MyMorph");
    check(zero == 0 && !std::signbit(zero), "Disabled isolated layer has true positive zero");
    onlyReserve["outputs"].push_back({{"name", "ZeroOutput"}, {"minimum", 0}, {"maximum", 0}});
    const auto complete = lp::evaluate(state, parse(onlyReserve), true);
    check(complete.size() == 2 && complete.at("ZeroOutput") == 0, "Result contains the full common output union");
}
void lastOutputSlot() {
    auto source = definition();
    for (int index = 1; index < 512; ++index) {
        source["outputs"].push_back({{"name", "Body" + std::to_string(index)}, {"minimum", -1}, {"maximum", 1}});
    }
    auto& rows = source["matrices"]["athletic"]["rows"];
    rows.push_back({{"output", "body511"}, {"above", {{"legs", .5}}}});
    check(parse(source).morphs.back().above.back() == .5, "Last slot receives its case-folded input");
    rejected([&](auto& candidate) {
        candidate = source;
        candidate["matrices"]["athletic"]["rows"].push_back({{"output", "BODY511"}});
    });
}
void invalidDefinitions() {
    rejected([](auto& j) { j["outputs"].push_back({{"name", "mYmOrPh"}, {"minimum", 0}, {"maximum", 0}}); });
    for (const auto* layer : {"athletic", "nutrition"}) {
        rejected([&](auto& j) { auto alias = j["matrices"][layer]["rows"][0]; alias["output"] = "MyMorph";
            alias["above"] = alias["below"] = Json::object(); j["matrices"][layer]["rows"].push_back(alias); });
        rejected([&](auto& j) { j["matrices"][layer]["response"] = "typo"; });
        rejected([&](auto& j) { j["matrices"][layer]["rows"][0]["response"] = 7; });
    }
    rejected([](auto& j) { j["matrices"].erase("nutrition"); });
    rejected([](auto& j) { j["matrices"]["third"] = j["matrices"]["athletic"]; });
    rejected([](auto& j) { j["matrices"]["athletic"]["rows"][0]["output"] = "missing"; });
    rejected([](auto& j) { j["matrices"]["athletic"]["rows"][0]["above"] = {{"reserve", 1}}; });
    rejected([](auto& j) { j["matrices"]["nutrition"]["rows"][0]["above"] = {{"arms", 1}}; });
    rejected([](auto& j) { j["outputs"][0].erase("minimum"); });
    rejected([](auto& j) { j["outputs"][0]["minimum"] = .01; });
    rejected([](auto& j) { j["outputs"][0]["maximum"] = std::numeric_limits<double>::infinity(); });
    rejected([](auto& j) { j["morphs"] = Json::array(); });
    rejected([](auto& j) { j["schema"] = 1; j["morphs"] = Json::array(); });
    rejected([](auto& j) { j["schema"] = 4294967297ULL; });
}
void defaultsAndFrozenEndpoints() {
    const auto current = lp::loadConfiguration(root / "src/main/resources");
    const auto legacy = lp::loadConfiguration(root / "src/test/resources/legacy-schema1-3cfc8c8");
    for (const auto* family : {"himbo", "3ba", "cbbe", "bhunp"}) {
        const auto authored = read(root / "src/main/resources/profiles" / (std::string(family) + ".json"));
        for (const auto& layer : authored.at("matrices")) for (const auto& row : layer.at("rows")) {
            unsigned links = 0;
            for (const auto* side : {"above", "below"}) if (row.contains(side)) {
                check(!row.at(side).empty(), "Default omits empty side maps");
                for (const auto& value : row.at(side)) { check(value.get<double>() != 0.0, "Default omits zero links"); ++links; }
            }
            check(links != 0, "Default omits empty rows");
        }
        const auto& p = current.profiles.at(family);
        auto expected = legacy.profiles.at(family);
        if (expected.id == "bhunp") {
            // Physical TRI measurement found inverse posterior polarity. Keep
            // the frozen profile intact and allow just this calibrated row.
            const auto butt = std::ranges::find(expected.morphs, "Butt", &lp::MorphRule::name);
            check(butt != expected.morphs.end(), "Frozen BHUNP posterior output");
            butt->above = {};
            butt->below = {};
            butt->nutritionAbove = -.30;
            butt->nutritionBelow = .15;
            lp::compileProfile(expected);
        } else if (expected.id == "3ba") {
            // The NeverNude centre strip also deforms under combined reserve and training.
            for (auto& rule : expected.morphs) {
                if (rule.name == "Thighs")
                    rule.maximum = rule.above[static_cast<std::size_t>(lp::Region::legs)] = .14;
                if (rule.name == "ChubbyLegs") rule.maximum = rule.nutritionAbove = .04;
                if (rule.name == "ChubbyButt") rule.maximum = rule.nutritionAbove = .20;
            }
            lp::compileProfile(expected);
        } else if (expected.id == "cbbe") {
            // Preserve the older reference and apply only the NeverNude calibration.
            const auto rule = [&expected](std::string_view name) -> lp::MorphRule& {
                const auto found = std::ranges::find(expected.morphs, name, &lp::MorphRule::name);
                check(found != expected.morphs.end(), "Frozen CBBE calibration output");
                return *found;
            };
            rule("Thighs").maximum = .28;
            auto& butt = rule("Butt");
            butt.maximum = .94;
            butt.nutritionAbove = .64;
            auto& legsThin = rule("LegsThin");
            legsThin.minimum = -.20;
            legsThin.nutritionAbove = -.20;
            for (auto name : {"ChubbyLegs", "ChubbyButt"}) {
                rule(name).maximum = 0;
                rule(name).nutritionAbove = 0;
            }
            expected.morphs.push_back(lp::MorphRule{
                .name = "SlimThighs", .minimum = -.18, .maximum = 0, .nutritionAbove = -.18});
            lp::compileProfile(expected);
        }
        check(p.schemaVersion == 2 && p.projection && p.athleticResponse == lp::Response::signedSmoothstep &&
              p.nutritionResponse == lp::Response::signedSmoothstep, "Every shipped layer explicitly chooses S");
        check(p.morphs == expected.morphs, "Endpoint coefficients must match frozen defaults plus explicit calibration");
        for (unsigned mask = 0; mask < 64; ++mask) for (const double reserve : {-1., 0., 1.}) {
            auto state = lp::initialState(0); state.nutrition.reserve = reserve;
            for (unsigned i = 0; i < lp::regionCount; ++i) state.regions[i].condition = (mask & (1U << i)) ? 1 : -1;
            check(lp::evaluate(state, p, true) == lp::evaluate(state, expected, true),
                "S corners must match the reference linear endpoint values");
        }
        auto neutral = lp::initialState(0), hungry = neutral, surplus = neutral;
        hungry.nutrition.reserve = -.5; surplus.nutrition.reserve = .5;
        check(lp::encode(neutral) == lp::encode(lp::initialState(0)), "Projection does not mutate stored training axes");
        check(lp::evaluate(hungry, p, false) == lp::evaluate(surplus, p, false), "Nutrition masking is independent of reserve");
    }
}
void immutablePlanLifetime() {
    auto profile = parse(definition());
    auto plan = lp::bindProjection(profile);
    auto state = lp::initialState(0); state.regions[0].condition = .25; state.nutrition.reserve = .5;
    const auto expected = lp::evaluate(state, *plan, true);
    std::promise<void> release; const auto gate = release.get_future().share();
    std::vector<std::future<bool>> readers;
    for (unsigned i = 0; i < 3; ++i) readers.push_back(std::async(std::launch::async, [plan, state, expected, gate] {
        gate.wait();
        for (unsigned n = 0; n < 32; ++n) if (lp::evaluate(state, *plan, true) != expected) return false;
        return true;
    }));
    profile = lp::Profile{}; plan.reset(); // Only the already-captured immutable plans remain.
    release.set_value();
    for (auto& reader : readers) check(reader.get(), "Concurrent immutable plan owns names/bounds after source retirement");
}
}
int main() {
    try { bindingAndResponses(); lastOutputSlot(); invalidDefinitions(); defaultsAndFrozenEndpoints(); immutablePlanLifetime(); }
    catch (const std::exception& e) { std::cerr << "FAIL after " << checks << ": " << e.what() << '\n'; return 1; }
    std::cout << checks << " two-layer binding/default/compatibility checks passed\n";
}
