#include "living_physique/Workbench.hpp"
#include "living_physique/Activity.hpp"
#include "living_physique/Config.hpp"
#include <nlohmann/json.hpp>
#include <cmath>
#include <stdexcept>

namespace lp {
namespace {
using Json = nlohmann::json;
constexpr std::size_t maximumRequest = 1024 * 1024;
void require(bool value, const char* message) {
    if (!value) throw std::invalid_argument(message);
}
double number(const Json& value) {
    require(value.is_number(), "Expected a finite number");
    const auto result = value.get<double>();
    require(std::isfinite(result), "Expected a finite number");
    return result;
}
State readState(const Json& value) {
    require(value.is_array() && value.size() == 176, "State must contain exactly 176 LPST bytes");
    std::vector<std::uint8_t> bytes;
    bytes.reserve(value.size());
    for (const auto& byte : value) {
        require(byte.is_number_integer(), "State bytes must be integers 0..255");
        require(byte >= 0 && byte <= 255, "State bytes must be integers 0..255");
        bytes.push_back(byte.get<std::uint8_t>());
    }
    State state;
    require(decode(bytes, state), "Invalid or corrupt LPST state");
    return state;
}
Json detector(const Json& request, const std::string& operation) {
    std::string_view activity;
    if (operation == "movement") {
        const auto& s = request.at("sample");
        MovementSample sample{
            number(s.at("seconds")), number(s.at("distance")),
            s.at("sameSpace").get<bool>(), s.at("paused").get<bool>(),
            s.at("mounted").get<bool>(), s.at("swimming").get<bool>(),
            s.at("sprinting").get<bool>(), s.at("sneaking").get<bool>(),
            s.at("running").get<bool>(), s.at("locomoting").get<bool>()};
        activity = movementActivity(sample, number(request.at("tickSeconds")));
    } else {
        activity = combatActivity(request.at("ranged").get<bool>(), request.at("melee").get<bool>(),
            request.at("unarmed").get<bool>(), request.at("power").get<bool>(), request.at("bash").get<bool>());
    }
    return {{"schema", 1}, {"ok", true}, {"activity", activity}};
}
Json dispatch(const Json& request) {
    require(request.is_object() && request.at("schema").is_number_integer() && request.at("schema") == 1,
            "Expected request schema 1");
    const auto operation = request.at("op").get<std::string>();
    if (operation == "movement" || operation == "combat") return detector(request, operation);
    require(operation == "initial" || operation == "advance" || operation == "activity" ||
        operation == "evaluate" || operation == "encode" || operation == "decode", "Unknown workbench operation");
    const auto config = parseConfiguration(request.at("config").dump());
    require(config.settings.enabled, "Simulation configuration is disabled");
    const auto id = request.at("profile").get<std::string>();
    const auto selected = config.profiles.find(id);
    require(selected != config.profiles.end(), "Selected workbench profile is missing");
    require(selected->second.supported, "Selected workbench profile has no verified morphs");
    auto state = operation == "initial" ? initialState(number(request.at("day"))) : readState(request.at("state"));
    if (operation == "advance") {
        state = advance(state, number(request.at("day")), config.settings.rules);
    } else if (operation == "activity") {
        const auto name = request.at("activity").get<std::string>();
        const auto activity = config.settings.activities.find(name);
        require(activity != config.settings.activities.end(), "Unknown activity");
        const auto units = number(request.at("units"));
        require(units > 0 && units <= 10000, "Activity units must be >0..10000");
        state = train(state, number(request.at("day")), units * activity->second.scale,
            activity->second.weights, config.settings.rules);
    }
    Json regions = Json::object();
    for (std::size_t i = 0; i < regionCount; ++i) {
        const auto& r = state.regions[i];
        regions[regionNames[i]] = {{"condition", r.condition}, {"lastActiveDay", r.lastActiveDay}, {"dailyLoad", r.dailyLoad}};
    }
    return {{"schema", 1}, {"ok", true}, {"state", encode(state)}, {"day", state.day},
        {"regions", std::move(regions)}, {"morphs", evaluate(state, selected->second)}, {"profile", id}};
}
} // namespace

std::string workbenchRequest(std::string_view request) noexcept {
    try {
        require(request.size() <= maximumRequest, "Request exceeds 1 MiB");
        const auto output = dispatch(Json::parse(request)).dump();
        require(output.size() <= 2 * maximumRequest, "Response exceeds 2 MiB");
        return output;
    } catch (const std::exception& error) {
        try {
            return Json{{"schema", 1}, {"ok", false}, {"error", std::string(error.what()).substr(0, 512)}}.dump();
        } catch (...) {
            return R"({"schema":1,"ok":false,"error":"Workbench allocation failure"})";
        }
    } catch (...) {
        return R"({"schema":1,"ok":false,"error":"Unknown workbench failure"})";
    }
}
} // namespace lp

namespace {
std::string response;
constexpr char emergency[] = R"({"schema":1,"ok":false,"error":"Workbench transport failure"})";
bool transportFailed{};
}
extern "C" const char* lp_request(const char* request, std::size_t size) noexcept {
    try {
        transportFailed = false;
        if (!request) response = lp::workbenchRequest({});
        else response = lp::workbenchRequest({request, size});
        return response.c_str();
    } catch (...) {
        transportFailed = true;
        return emergency;
    }
}
extern "C" std::size_t lp_response_size() noexcept {
    return transportFailed ? sizeof(emergency) - 1 : response.size();
}
