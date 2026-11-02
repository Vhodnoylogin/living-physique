#include "living_physique/Workbench.hpp"
#include "living_physique/Config.hpp"
#include <nlohmann/json.hpp>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <stdexcept>

namespace {
using Json = nlohmann::json;
void check(bool condition, const char* message) {
    if (!condition) throw std::runtime_error(message);
}
Json read(const std::filesystem::path& path) {
    std::ifstream file(path);
    Json data;
    file >> data;
    return data;
}
Json call(const Json& request) {
    return Json::parse(lp::workbenchRequest(request.dump()));
}
}
int main() {
    try {
        const auto resources = std::filesystem::path(__FILE__).parent_path().parent_path().parent_path().parent_path() /
            "src/main/resources";
        Json catalog{{"settings", read(resources / "settings.json")}, {"profiles", Json::array()}};
        for (const auto& path : std::filesystem::directory_iterator(resources / "profiles"))
            if (path.path().extension() == ".json") catalog["profiles"].push_back(read(path.path()));
        const auto disk = lp::loadConfiguration(resources);
        const auto memory = lp::parseConfiguration(catalog.dump());
        check(disk.profiles.size() == memory.profiles.size(), "Memory parser preserves complete catalogue");
        for (const auto& [id, profile] : disk.profiles) {
            const auto sample = lp::train(lp::initialState(1), 1, 0.5, {1, 1, 1, 1, 1, 1}, disk.settings.rules);
            check(lp::evaluate(sample, profile) == lp::evaluate(sample, memory.profiles.at(id)),
                "Filesystem and memory adapters have identical profile results");
        }
        Json request{{"schema", 1}, {"op", "initial"}, {"day", 2.5}, {"profile", "himbo"}, {"config", catalog}};
        const auto initial = call(request);
        check(initial.at("ok") && initial.at("state").size() == 176, "Initial operation returns actual LPST encoding");
        request["op"] = "activity";
        request["activity"] = "run";
        request["units"] = 100;
        request["state"] = initial.at("state");
        const auto trained = call(request);
        check(trained.at("ok") && trained.at("regions").at("legs").at("condition") > 0,
            "Activity trains using distributed load scale");
        const auto direct = lp::train(lp::initialState(2.5), 2.5, 100 * disk.settings.activities.at("run").scale,
            disk.settings.activities.at("run").weights, disk.settings.rules);
        check(trained.at("state").get<std::vector<std::uint8_t>>() == lp::encode(direct),
            "Workbench activity uses exact native training state");
        request["state"] = trained.at("state");
        request["op"] = "advance";
        request["day"] = 60;
        const auto decayed = call(request);
        check(decayed.at("ok") && decayed.at("regions").at("legs").at("condition") < 0,
            "Inactivity crosses initial condition");
        request["state"] = decayed.at("state");
        for (const char* op : {"evaluate", "encode", "decode"}) {
            request["op"] = op;
            check(call(request) == decayed, "Inspection round-trip does not mutate simulation state");
        }
        request["state"][40] = request["state"][40].get<unsigned>() ^ 1u;
        check(!call(request).at("ok"), "Corrupt stable state rejected");
        request["state"] = initial.at("state");
        request["state"][20] = 0.5;
        check(!call(request).at("ok"), "Fractional state bytes rejected");
        request["state"] = initial.at("state");
        request["op"] = "advance";
        request["day"] = 2;
        check(!call(request).at("ok"), "Clock rollback rejected through boundary");
        request["op"] = "activity";
        request["day"] = 2.5;
        for (double units : {-1.0, 0.0, 10001.0}) {
            request["units"] = units;
            check(!call(request).at("ok"), "Native API activity unit bounds preserved");
        }
        request["units"] = 1;
        request["activity"] = "missing";
        check(!call(request).at("ok"), "Unknown activity rejected");
        request["op"] = "evaluate";
        request["profile"] = "unp";
        check(!call(request).at("ok"), "Unsupported plain UNP rejected explicitly");
        request["profile"] = "himbo";
        request["config"]["settings"]["enabled"] = false;
        check(!call(request).at("ok"), "Disabled configuration is not silently simulated");
        request["config"] = catalog;
        request["config"]["profiles"].push_back(catalog.at("profiles")[0]);
        check(!call(request).at("ok"), "Duplicate profile IDs rejected through pure parser");
        check(!Json::parse(lp::workbenchRequest("{" )).at("ok"), "Malformed JSON rejected");
        check(!Json::parse(lp::workbenchRequest(std::string(1024 * 1024 + 1, ' '))).at("ok"),
            "Oversized input rejected");
        Json movement{{"schema", 1}, {"op", "movement"}, {"tickSeconds", 1},
            {"sample", {{"seconds", 1}, {"distance", 100}, {"sameSpace", true}, {"paused", false},
                {"mounted", false}, {"swimming", false}, {"sprinting", false}, {"sneaking", false},
                {"running", true}, {"locomoting", true}}}};
        check(call(movement).at("activity") == "run", "Movement detector shares native header");
        movement["sample"]["locomoting"] = false;
        check(call(movement).at("activity") == "", "Forced movement remains excluded");
        Json combat{{"schema", 1}, {"op", "combat"}, {"ranged", true}, {"melee", false},
            {"unarmed", false}, {"power", false}, {"bash", true}};
        check(call(combat).at("activity") == "melee", "Bow bash shares native precedence");
        const auto wire = combat.dump();
        const auto* response = lp_request(wire.data(), wire.size());
        check(std::string_view(response, lp_response_size()) == lp::workbenchRequest(wire),
            "C ABI returns bounded exact response bytes");
        check(!Json::parse(lp_request(nullptr, 10)).at("ok"), "Null transport input rejected");
        check(Json::parse(lp_request(wire.data(), wire.size())).at("ok"), "Failure does not poison next request");
        std::cout << "Workbench protocol, native/config parity, transport and failure checks passed\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "Workbench test failure: " << error.what() << '\n';
        return 1;
    }
}
