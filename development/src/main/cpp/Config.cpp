#include "living_physique/Config.hpp"
#include <nlohmann/json.hpp>
#include <algorithm>
#include <bitset>
#include <cmath>
#include <fstream>
#include <stdexcept>

namespace lp {
namespace {
using Json = nlohmann::json;
constexpr std::size_t maxProfileOutputs = 512;
void require(bool condition, const std::string& message) {
    if (!condition) throw std::invalid_argument(message);
}
Json read(const std::filesystem::path& path) {
    require(std::filesystem::file_size(path) <= 1024 * 1024, "Configuration file exceeds 1 MiB");
    std::ifstream file(path);
    require(file.good(), "Cannot open configuration: " + path.string());
    return Json::parse(file);
}
double number(const Json& value) {
    require(value.is_number(), "Expected numeric setting");
    const double result = value.get<double>();
    require(std::isfinite(result), "Non-finite setting");
    return result;
}
Regions regions(const Json& object, Regions fallback = {}) {
    require(object.is_object(), "Region settings must be an object");
    for (const auto& [key, value] : object.items()) {
        const auto region = std::find(regionNames.begin(), regionNames.end(), key);
        require(region != regionNames.end(), "Unknown region: " + key);
        fallback[static_cast<std::size_t>(region - regionNames.begin())] = number(value);
    }
    return fallback;
}
void schema(const Json& data) {
    require(data.is_object() && data.at("schema").is_number_integer() && data.at("schema") == 1,
            "Expected schema 1");
}
void keys(const Json& object, std::initializer_list<std::string_view> allowed) {
    require(object.is_object(), "Expected configuration object");
    for (const auto& [key, value] : object.items()) {
        (void)value;
        require(std::find(allowed.begin(), allowed.end(), key) != allowed.end(), "Unknown profile field: " + key);
    }
}
Response response(const Json& value) {
    const auto name = value.get<std::string>();
    if (name == "linear") return Response::linear;
    require(name == "signedSmoothstep", "Unknown profile response: " + name);
    return Response::signedSmoothstep;
}
Profile profile(const Json& data) {
    require(data.is_object() && data.at("schema").is_number_integer(), "Expected profile schema");
    require(data.at("schema") == 1 || data.at("schema") == 2, "Expected profile schema 1 or 2");
    Profile p;
    p.schemaVersion = data.at("schema").get<unsigned>();
    p.id = data.at("id").get<std::string>();
    p.description = data.at("description").get<std::string>();
    p.supported = data.at("supported").get<bool>();
    if (p.schemaVersion == 1) {
      require(!data.contains("outputs") && !data.contains("matrices"), "Mixed profile layouts");
      require(data.at("morphs").is_array() && data.at("morphs").size() <= maxProfileOutputs, "Invalid morph list");
      p.morphs.reserve(data.at("morphs").size());
      for (const auto& entry : data.at("morphs")) {
        MorphRule m;
        m.name = entry.at("name").get<std::string>();
        m.below = regions(entry.value("below", Json::object()));
        m.above = regions(entry.value("above", Json::object()));
        if (entry.contains("nutritionBelow")) m.nutritionBelow = number(entry.at("nutritionBelow"));
        if (entry.contains("nutritionAbove")) m.nutritionAbove = number(entry.at("nutritionAbove"));
        if (entry.contains("minimum")) m.minimum = number(entry.at("minimum"));
        if (entry.contains("maximum")) m.maximum = number(entry.at("maximum"));
        p.morphs.push_back(std::move(m));
      }
    } else {
        keys(data, {"schema", "id", "description", "supported", "outputs", "matrices"});
        const auto& outputs = data.at("outputs");
        require(outputs.is_array() && outputs.size() <= maxProfileOutputs, "Invalid output list");
        p.morphs.reserve(outputs.size());
        for (const auto& output : outputs) {
            keys(output, {"name", "minimum", "maximum"});
            MorphRule m;
            m.name = output.at("name").get<std::string>();
            m.minimum = number(output.at("minimum")); m.maximum = number(output.at("maximum"));
            p.morphs.push_back(std::move(m));
        }
        const auto& matrices = data.at("matrices");
        keys(matrices, {"athletic", "nutrition"});
        require(matrices.size() == 2, "Both authoring matrices are required");
        for (const bool nutrition : {false, true}) {
            const auto& layer = matrices.at(nutrition ? "nutrition" : "athletic");
            keys(layer, {"response", "rows"});
            auto& defaultResponse = nutrition ? p.nutritionResponse : p.athleticResponse;
            if (layer.contains("response")) defaultResponse = response(layer.at("response"));
            const auto& rows = layer.at("rows");
            require(rows.is_array() && rows.size() <= maxProfileOutputs, "Invalid matrix rows");
            std::bitset<maxProfileOutputs> seen;
            for (const auto& row : rows) {
                keys(row, {"output", "above", "below", "response"});
                const auto name = row.at("output").get<std::string>();
                const auto target = std::find_if(p.morphs.begin(), p.morphs.end(), [&](const auto& m) {
                    return sameMorphIdentity(name, m.name);
                });
                require(target != p.morphs.end(), "Undeclared matrix output: " + name);
                const auto index = static_cast<std::size_t>(target - p.morphs.begin());
                require(!seen.test(index), "Duplicate output row in one matrix: " + name);
                seen.set(index);
                auto& overrideResponse = nutrition ? target->nutritionResponse : target->athleticResponse;
                if (row.contains("response")) overrideResponse = response(row.at("response"));
                for (const bool above : {false, true}) {
                    const auto coefficients = row.value(above ? "above" : "below", Json::object());
                    if (nutrition) {
                        keys(coefficients, {"reserve"});
                        auto& value = above ? target->nutritionAbove : target->nutritionBelow;
                        if (coefficients.contains("reserve")) value = number(coefficients.at("reserve"));
                    } else {
                        (above ? target->above : target->below) = regions(coefficients);
                    }
                }
            }
        }
    }
    require(!p.supported || !p.morphs.empty(), "Supported profile needs morphs: " + p.id);
    compileProfile(p);  // Validates the complete profile before constructing the projection.
    return p;
}
Settings settings(const Json& data) {
    schema(data);
    Settings s;
    s.enabled = data.at("enabled").get<bool>();
    if (data.contains("actors")) {
        const auto& actors = data.at("actors");
        require(actors.is_object(), "actors must be an object");
        for (const auto& [key, value] : actors.items()) {
            if (key == "player") s.actors.player = value.get<bool>();
            else if (key == "companions") s.actors.companions = value.get<bool>();
            else if (key == "otherNPCs") s.actors.otherNPCs = value.get<bool>();
            else if (key == "allNPCs") (void)value.get<bool>();
            else require(false, "Unknown actor switch: " + key);
        }
        // Old allNPCs was inclusive. An explicit independent switch opts into
        // the new categories; still validate an unused legacy value above.
        if (!actors.contains("otherNPCs") && actors.value("allNPCs", false)) {
            s.actors.companions = true;
            s.actors.otherNPCs = true;
        }
    }
    if (data.contains("scheduling")) {
        const auto& scheduling = data.at("scheduling");
        require(scheduling.is_object(), "scheduling must be an object");
        for (const auto& [key, value] : scheduling.items()) {
            if (key == "computeDelaySeconds") s.scheduling.computeDelaySeconds = number(value);
            else if (key == "npcIntervalSeconds") s.scheduling.npcIntervalSeconds = number(value);
            else if (key == "applyBudgetMilliseconds") s.scheduling.applyBudgetMilliseconds = number(value);
            else if (key == "captureBudgetMilliseconds") s.scheduling.captureBudgetMilliseconds = number(value);
            else if (key == "maxApplyPerTick" || key == "captureActorsPerTick") {
                require(value.is_number_integer(), "Scheduling counts must be integers");
                const auto count = value.get<std::int64_t>();
                require(count >= 1 && count <= 256, "Scheduling counts must be 1..256");
                if (key == "maxApplyPerTick") s.scheduling.maxApplyPerTick = static_cast<std::size_t>(count);
                else s.scheduling.captureActorsPerTick = static_cast<std::size_t>(count);
            } else require(false, "Unknown scheduling setting: " + key);
        }
    }
    require(s.scheduling.computeDelaySeconds >= 0.2 && s.scheduling.computeDelaySeconds <= 60,
        "computeDelaySeconds must be 0.2..60");
    require(s.scheduling.npcIntervalSeconds >= 1 && s.scheduling.npcIntervalSeconds <= 3600,
        "npcIntervalSeconds must be 1..3600");
    require(s.scheduling.applyBudgetMilliseconds >= 0.05 && s.scheduling.applyBudgetMilliseconds <= 10,
        "applyBudgetMilliseconds must be 0.05..10");
    require(s.scheduling.captureBudgetMilliseconds >= 0.05 && s.scheduling.captureBudgetMilliseconds <= 10,
        "captureBudgetMilliseconds must be 0.05..10");
    s.maleProfile = data.at("maleProfile").get<std::string>();
    s.femaleProfile = data.at("femaleProfile").get<std::string>();
    s.tickSeconds = number(data.at("tickSeconds"));
    s.morphIntervalSeconds = number(data.at("morphIntervalSeconds"));
    s.morphEpsilon = number(data.at("morphEpsilon"));
    require(s.tickSeconds >= 0.2 && s.tickSeconds <= 10, "tickSeconds must be 0.2..10");
    require(s.morphIntervalSeconds >= s.tickSeconds && s.morphIntervalSeconds <= 60,
            "morphIntervalSeconds must be tickSeconds..60");
    require(s.morphEpsilon > 0 && s.morphEpsilon <= 0.1, "morphEpsilon must be >0..0.1");
    const auto& rules = data.at("rules");
    s.rules.gain = regions(rules.at("gain"), s.rules.gain);
    s.rules.decay = regions(rules.at("decay"), s.rules.decay);
    s.rules.graceDays = number(rules.at("graceDays"));
    s.rules.dailyLimit = number(rules.at("dailyLimit"));
    require(valid(s.rules), "Invalid simulation rules");
    if (data.contains("nutrition")) {
        const auto& nutrition = data.at("nutrition");
        require(nutrition.is_object(), "nutrition must be an object");
        for (const auto& [key, value] : nutrition.items()) {
            if (key == "mode") {
                const auto mode = value.get<std::string>();
                if (mode == "off") s.nutrition.mode = NutritionMode::off;
                else if (mode == "standalone") s.nutrition.mode = NutritionMode::standalone;
                else if (mode == "survival") s.nutrition.mode = NutritionMode::survival;
                else if (mode == "auto") s.nutrition.mode = NutritionMode::automatic;
                else require(false, "Unknown nutrition mode: " + mode);
            } else if (key == "basalPerDay") s.nutrition.basalPerDay = number(value);
            else if (key == "reserveDays") s.nutrition.reserveDays = number(value);
            else if (key == "foodPortion") s.nutrition.foodPortion = number(value);
            else if (key == "maxMeal") s.nutrition.maxMeal = number(value);
            else require(false, "Unknown nutrition setting: " + key);
        }
    }
    require(valid(s.nutrition), "Invalid nutrition rules");
    const auto& activities = data.at("activities");
    require(activities.is_object() && activities.size() <= 128, "Invalid activity catalogue");
    for (const auto& [name, entry] : activities.items()) {
        require(!name.empty() && name.size() <= 128 && name.find('\0') == std::string::npos,
                "Invalid activity name");
        Activity a;
        a.weights = regions(entry.at("regions"));
        a.scale = number(entry.at("scale"));
        if (entry.contains("energyPerUnit")) a.energyPerUnit = number(entry.at("energyPerUnit"));
        require(a.energyPerUnit >= 0 && a.energyPerUnit <= 1000, "Activity energyPerUnit must be 0..1000");
        require(a.scale > 0 && a.scale <= 100, "Activity scale must be >0..100");
        for (double w : a.weights) require(w >= 0 && w <= 1, "Activity weights must be 0..1");
        require(std::any_of(a.weights.begin(), a.weights.end(), [](double w) { return w > 0; }),
                "Activity requires a positive region weight");
        s.activities.emplace(name, a);
    }
    return s;
}
Configuration configuration(const Json& settingsData, const Json& profiles) {
    Configuration result;
    result.settings = settings(settingsData);
    require(profiles.is_array() && profiles.size() <= 128, "Invalid body profile catalogue");
    for (const auto& data : profiles) {
        auto p = profile(data);
        const auto id = p.id;
        require(result.profiles.emplace(id, std::move(p)).second, "Duplicate profile: " + id);
    }
    for (const auto& id : {result.settings.maleProfile, result.settings.femaleProfile}) {
        const auto it = result.profiles.find(id);
        require(it != result.profiles.end(), "Selected profile is missing: " + id);
        require(it->second.supported, "Selected profile has no verified morphs: " + id);
    }
    return result;
}
} // namespace

State trainActivity(const State& state, double day, double units,
                    const Activity& activity, const Rules& rules) {
    return train(state, day, units * activity.scale, activity.weights, rules);
}

Regions activityCoefficients(const Activity& activity) noexcept {
    Regions result{};
    for (std::size_t i = 0; i < regionCount; ++i)
        result[i] = activity.scale * activity.weights[i];
    return result;
}

Configuration parseConfiguration(std::string_view json) {
    require(json.size() <= 1024 * 1024, "Configuration exceeds 1 MiB");
    const auto data = Json::parse(json);
    require(data.is_object(), "Configuration envelope must be an object");
    return configuration(data.at("settings"), data.at("profiles"));
}

Configuration loadConfiguration(const std::filesystem::path& directory) {
    const auto settingsData = read(directory / "settings.json");
    std::vector<std::filesystem::path> paths;
    for (const auto& entry : std::filesystem::directory_iterator(directory / "profiles"))
        if (entry.is_regular_file() && entry.path().extension() == ".json") paths.push_back(entry.path());
    require(paths.size() <= 128, "Too many body profiles");
    std::sort(paths.begin(), paths.end());
    auto profiles = Json::array();
    for (const auto& path : paths) profiles.push_back(read(path));
    return configuration(settingsData, profiles);
}
} // namespace lp
