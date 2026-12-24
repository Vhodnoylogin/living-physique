#include "living_physique/Workbench.hpp"
#include "living_physique/Config.hpp"
#include <nlohmann/json.hpp>
#include <filesystem>
#include <cmath>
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
        auto descriptionRequest = request;
        descriptionRequest["op"] = "describe";
        descriptionRequest.erase("day");
        const auto description = call(descriptionRequest);
        check(description.at("ok") && description.at("regionOrder").size() == 6 &&
              !description.contains("state"), "Matrix description requires no fabricated state or time");
        check(description.at("activityMatrix").at("rows").size() == disk.settings.activities.size(),
              "Description includes configured integration activities");
        check(description.at("profileDefinition").at("schema") == 2 &&
              description.at("profileDefinition").at("matrices").size() == 2,
              "Layered profile has a lossless authoring export alongside legacy merged rows");
        auto exportedCatalog = catalog;
        for (auto& entry : exportedCatalog["profiles"])
            if (entry.at("id") == "himbo") entry = description.at("profileDefinition");
        const auto exported = lp::parseConfiguration(exportedCatalog.dump());
        auto exportProbe = lp::initialState(0);
        exportProbe.regions[0].condition = .25; exportProbe.nutrition.reserve = -.4;
        check(lp::evaluate(exportProbe, exported.profiles.at("himbo"), true) ==
              lp::evaluate(exportProbe, disk.profiles.at("himbo"), true),
              "Export preserves responses and both layer contributions");
        auto overrideRequest = descriptionRequest;
        auto overrideCatalog = catalog;
        auto overrideProfile = description.at("profileDefinition");
        overrideProfile["matrices"]["athletic"]["rows"][0]["response"] = "linear";
        overrideProfile["matrices"]["nutrition"]["rows"][0]["response"] = "linear";
        overrideProfile["outputs"].push_back({{"name", "ZeroOnly"}, {"minimum", 0}, {"maximum", 0}});
        overrideProfile["matrices"]["athletic"]["rows"].push_back(
            {{"output", "ZeroOnly"}, {"above", {{"arms", 0}}}, {"response", "linear"}});
        overrideProfile["matrices"]["nutrition"]["rows"].push_back(
            {{"output", "ZeroOnly"}, {"below", {{"reserve", 0}}}, {"response", "linear"}});
        for (auto& entry : overrideCatalog["profiles"])
            if (entry.at("id") == "himbo") entry = overrideProfile;
        overrideRequest["config"] = overrideCatalog;
        const auto overrideExport = call(overrideRequest).at("profileDefinition");
        check(overrideExport.at("matrices").at("athletic").at("rows")[0].at("response") == "linear" &&
              overrideExport.at("matrices").at("nutrition").at("rows")[0].at("response") == "linear",
              "Export retains explicit row overrides independently in both layers");
        check(overrideExport.at("outputs").back().at("name") == "ZeroOnly",
              "Sparse export retains the complete common output definition");
        for (const auto& layer : overrideExport.at("matrices")) for (const auto& row : layer.at("rows")) {
            check(row.at("output") != "ZeroOnly", "No response-only all-zero exported row");
            bool any = false;
            for (const auto* side : {"above", "below"}) if (row.contains(side)) {
                check(!row.at(side).empty(), "Sparse export omits empty side maps");
                for (const auto& value : row.at(side)) { check(value.get<double>() != 0.0, "Sparse export omits zero links"); any = true; }
            }
            check(any, "Sparse export omits empty rows");
        }
        auto legacyRequest = descriptionRequest;
        const auto frozen = resources.parent_path().parent_path() / "test/resources/legacy-schema1-3cfc8c8";
        Json legacyCatalog{{"settings", read(frozen / "settings.json")}, {"profiles", Json::array()}};
        for (const auto& path : std::filesystem::directory_iterator(frozen / "profiles"))
            legacyCatalog["profiles"].push_back(read(path.path()));
        legacyRequest["config"] = legacyCatalog;
        const auto legacyDescription = call(legacyRequest);
        check(legacyDescription.at("ok") && !legacyDescription.contains("profileDefinition") &&
              legacyDescription.at("morphMatrix").at("rows").size() == disk.profiles.at("himbo").morphs.size(),
              "Frozen schema1 describe retains its legacy export shape");
        descriptionRequest["profile"] = "cbbe";
        const auto cbbeDescription = call(descriptionRequest);
        bool inverseArms = false;
        for (const auto& row : cbbeDescription.at("morphMatrix").at("rows"))
            if (row.at("name") == "Arms") inverseArms = row.at("above")[0] < 0 && row.at("below")[0] > 0;
        check(inverseArms, "Signed body matrix preserves inverse CBBE muscle polarity");
        const auto initial = call(request);
        check(initial.at("ok") && initial.at("state").size() == 192, "Initial operation returns actual LPST encoding");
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
        const auto& legEffect = trained.at("effects").at("regions").at("legs");
        check(trained.at("effects").at("elapsedDays") == 0 &&
              std::abs(legEffect.at("acceptedLoad").get<double>() - 0.3) < 1e-15 &&
              legEffect.at("decayDelta") == 0, "Activity seconds are workload, not an implicit clock advance");
        request["units"] = 10000;
        request["state"] = trained.at("state");
        const auto capped = call(request);
        check(std::abs(capped.at("effects").at("regions").at("legs").at("acceptedLoad").get<double>() - 0.7) < 1e-15,
              "Diagnostics report remaining accepted load, not uncapped matrix demand");
        request["state"] = capped.at("state");
        const auto exhausted = call(request);
        check(exhausted.at("effects").at("regions").at("legs").at("acceptedLoad") == 0 &&
              exhausted.at("effects").at("regions").at("legs").at("cappedLoad") > 0,
              "Exhausted daily quota remains visible without fabricated growth");
        request["day"] = 3;
        const auto midnight = call(request);
        check(midnight.at("effects").at("regions").at("legs").at("acceptedLoad") == 1,
              "Acceptance diagnostic correctly accounts for a midnight quota reset");
        request["state"] = trained.at("state");
        request["op"] = "advance";
        request["day"] = 60;
        const auto decayed = call(request);
        check(decayed.at("ok") && decayed.at("regions").at("legs").at("condition") < 0,
            "Inactivity crosses initial condition");
        check(decayed.at("effects").at("regions").at("legs").at("trainingDelta") == 0 &&
              decayed.at("effects").at("regions").at("legs").at("decayDelta") < 0,
              "Elapsed-time loss is distinguished from activity growth");
        request["state"] = decayed.at("state");
        for (const char* op : {"evaluate", "encode", "decode"}) {
            request["op"] = op;
            auto expected = decayed;
            expected["effects"] = nullptr;
            check(call(request) == expected, "Inspection round-trip does not mutate simulation state");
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
        request["profile"] = "himbo";
        request["op"] = "feed";
        request["day"] = 2.5;
        request["portions"] = 3;
        request["state"] = initial.at("state");
        auto nutritionCatalog = catalog;
        nutritionCatalog["settings"]["nutrition"]["mode"] = "standalone";
        request["config"] = nutritionCatalog;
        const auto fed = call(request);
        check(fed.at("ok") && fed.at("nutrition").at("source") == "standalone" &&
            fed.at("nutrition").at("reserve") > 0, "Workbench feeding uses native nutrition");
        check(fed.at("regions") == initial.at("regions"), "Same-day meal changes no muscle region");
        request["state"] = capped.at("state");
        request["op"] = "activity";
        request["activity"] = "run";
        request["units"] = 100;
        request["config"]["settings"]["activities"]["run"]["energyPerUnit"] = 0.01;
        const auto burn = call(request);
        check(burn.at("ok") && burn.at("effects").at("regions").at("legs").at("acceptedLoad") == 0 &&
            burn.at("nutrition").at("reserve") < 0 &&
            burn.at("effects").at("nutrition").at("energyPortions") == 1,
            "Exhausted muscle quota does not stop exercise expenditure");
        auto offRequest = request;
        offRequest["config"]["settings"]["nutrition"]["mode"] = "off";
        const auto noBurn = call(offRequest);
        check(noBurn.at("ok") && noBurn.at("nutrition").at("reserve") == 0,
            "Optional disabled nutrition never burns reserves");
        request["state"] = initial.at("state");
        request["op"] = "advance";
        request["day"] = 60;
        const auto starved = call(request);
        check(starved.at("ok") && starved.at("nutrition").at("reserve") == -1,
            "Workbench elapsed days supply basal nutrition demand");
        request["config"]["settings"]["nutrition"]["mode"] = "survival";
        const auto missingSurvival = call(request);
        check(missingSurvival.at("ok") && missingSurvival.at("nutrition").at("source") == "unavailable" &&
            missingSurvival.at("nutrition").at("reserve") == 0,
            "Explicit missing Survival does not simulate a false linkage");
        request["survival"] = {{"available", true}, {"enabled", true}, {"hunger", 1}};
        const auto survivalStarved = call(request);
        check(survivalStarved.at("ok") && survivalStarved.at("nutrition").at("source") == "survival" &&
            survivalStarved.at("nutrition").at("reserve") == -1, "Shared Survival sample feeds native deprivation");
        request["survival"]["hunger"] = 2;
        check(!call(request).at("ok"), "Malformed Survival evidence rejected");
        request["config"]["settings"]["nutrition"]["mode"] = "auto";
        request["survival"] = {{"available", false}, {"enabled", false}, {"hunger", 0}, {"modeKnown", false}};
        const auto unknownMode = call(request);
        check(unknownMode.at("ok") && unknownMode.at("nutrition").at("source") == "unavailable",
            "Unknown mode in a loaded Survival provider never silently simulates standalone");
        request.erase("survival");
        request["op"] = "evaluate";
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
