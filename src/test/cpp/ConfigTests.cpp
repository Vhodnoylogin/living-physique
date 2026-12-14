#include "living_physique/Activity.hpp"
#include "living_physique/ActorEligibility.hpp"
#include "living_physique/Config.hpp"
#include <nlohmann/json.hpp>
#include <chrono>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <limits>
#include <stdexcept>

namespace {
void check(bool value, const char* message) { if (!value) throw std::runtime_error(message); }
nlohmann::json legacyHimbo() {
    const auto root = std::filesystem::path(__FILE__).parent_path().parent_path().parent_path().parent_path();
    std::ifstream file(root / "src/test/resources/legacy-schema1-3cfc8c8/profiles/himbo.json");
    nlohmann::json data; file >> data; return data;
}
struct Fixture {
    std::filesystem::path path;
    Fixture() {
        path = std::filesystem::current_path() / ("lp-config-test-" +
            std::to_string(std::chrono::steady_clock::now().time_since_epoch().count()));
        check(std::filesystem::create_directory(path), "Fresh test directory");
        const auto source = std::filesystem::path(__FILE__).parent_path().parent_path().parent_path().parent_path() /
            "src/main/resources";
        std::filesystem::copy_file(source / "settings.json", path / "settings.json");
        std::filesystem::copy(source / "profiles", path / "profiles", std::filesystem::copy_options::recursive);
    }
    ~Fixture() {
        std::error_code error;
        if (path.parent_path() == std::filesystem::current_path() && path.filename().string().starts_with("lp-config-test-"))
            std::filesystem::remove_all(path, error);
    }
    void edit(const auto& change) {
        nlohmann::json data;
        { std::ifstream file(path / "settings.json"); file >> data; }
        change(data);
        std::ofstream file(path / "settings.json"); file << data;
    }
    void editProfile(const std::string& name, const auto& change) {
        const auto filePath = path / "profiles" / (name + ".json");
        nlohmann::json data;
        { std::ifstream file(filePath); file >> data; }
        change(data);
        std::ofstream file(filePath); file << data;
    }
};
void rejected(const auto& change) {
    Fixture f;
    f.edit(change);
    bool failed = false;
    try { (void)lp::loadConfiguration(f.path); } catch (const std::exception&) { failed = true; }
    check(failed, "Invalid config must be rejected");
}
void actorSwitchCompatibility() {
    using Json = nlohmann::json;
    struct Case { Json actors; bool player, companions, otherNPCs; };
    const Case cases[]{
        {Json::object(), true, false, false},
        {{{"allNPCs", true}}, true, true, true},
        {{{"allNPCs", true}, {"companions", false}}, true, true, true},
        {{{"allNPCs", false}, {"companions", true}}, true, true, false},
        {{{"allNPCs", false}}, true, false, false},
        {{{"player", false}, {"companions", false}, {"otherNPCs", true}}, false, false, true},
        {{{"player", false}, {"companions", true}, {"otherNPCs", false}}, false, true, false},
        {{{"allNPCs", true}, {"otherNPCs", false}}, true, false, false},
        {{{"allNPCs", true}, {"otherNPCs", false}, {"companions", true}}, true, true, false},
        {{{"allNPCs", true}, {"otherNPCs", true}, {"companions", false}}, true, false, true},
        {{{"allNPCs", false}, {"otherNPCs", true}, {"companions", true}}, true, true, true},
        {{{"allNPCs", false}, {"otherNPCs", false}, {"companions", true}}, true, true, false},
        {{{"player", true}, {"companions", false}, {"otherNPCs", false}}, true, false, false},
    };
    for (const auto& entry : cases) {
        Fixture f;
        f.edit([&](auto& j) { j["actors"] = entry.actors; });
        const auto scope = lp::loadConfiguration(f.path).settings.actors;
        check(scope.player == entry.player && scope.companions == entry.companions && scope.otherNPCs == entry.otherNPCs,
            "Independent actor switches or inclusive legacy import changed");
        check(lp::selected(scope, true, false) == entry.player && lp::selected(scope, true, true) == entry.player &&
            lp::selected(scope, false, true) == entry.companions && lp::selected(scope, false, false) == entry.otherNPCs,
            "Imported switches do not select exactly one actor category");
    }
    for (const auto* key : {"player", "companions", "otherNPCs", "allNPCs"}) {
        for (const auto& value : {Json(0), Json(1), Json("true"), Json(nullptr), Json::array(), Json::object()}) {
            rejected([&](auto& j) { j["actors"][key] = value; });
        }
    }
}
void unresolvedIndependentNPCSelection() {
    using Eligibility = lp::ActorEligibility;
    for (const bool admissionActive : {false, true}) {
        const auto eligible = admissionActive ? Eligibility::active : Eligibility::suspended;
        for (const bool companions : {false, true}) {
            for (const bool others : {false, true}) {
                check(lp::unresolvedNPCEligibility(companions, others, true, admissionActive) ==
                    (companions ? eligible : Eligibility::excluded), "Known unloaded companion uses only companion switch");
                check(lp::unresolvedNPCEligibility(companions, others, false, admissionActive) ==
                    (others ? eligible : Eligibility::excluded), "Known unloaded incidental NPC uses only other-NPC switch");
            }
        }
        check(lp::unresolvedNPCEligibility(false, false, std::nullopt, admissionActive) == Eligibility::excluded,
            "Unknown NPC is excluded when both categories are disabled");
        check(lp::unresolvedNPCEligibility(true, true, std::nullopt, admissionActive) == eligible,
            "Unknown NPC preserves existing admission only when both categories are enabled");
        check(lp::unresolvedNPCEligibility(true, false, std::nullopt, admissionActive) == Eligibility::suspended &&
            lp::unresolvedNPCEligibility(false, true, std::nullopt, admissionActive) == Eligibility::suspended,
            "Unknown NPC role cannot select a single enabled category or discard its history");
    }
}
void movementCaptureTransitions() {
    // The runtime shares this stateful capture path across the player,
    // companions and incidental NPCs; only their observation interval differs.
    for (const auto interval : {1.0, 15.0}) {
        lp::MovementCapture capture;
        lp::MovementFrame frame{{0, 0, 0}, 1, 0, true, false, false, false, true, true};
        const auto next = [&](float distance) {
            frame.position.x += distance;
            return lp::movementActivity(capture.observe(frame, interval), interval);
        };
        check(next(0).empty(), "First mounted frame establishes capture baseline");
        frame.mounted = false;
        check(next(300).empty(), "Mounted-to-foot interval is not running exercise");
        check(next(100) == "run", "Later on-foot running resumes after dismount baseline");

        capture.reset(); frame.position = {}; frame.running = false; frame.locomoting = false;
        check(next(0).empty(), "First stationary on-foot frame establishes baseline");
        frame.locomoting = true;
        check(next(100) == "walk", "Ordinary stationary-to-walking start remains admitted");
        frame.mounted = true;
        check(next(300).empty(), "Foot-to-mounted interval is not walking exercise");
        frame.mounted = false;
        check(next(300).empty(), "Foot-mounted-foot sequence does not credit mounted displacement");
        check(next(100) == "walk", "Walking resumes on next complete on-foot interval");

        frame.cell = 2;
        check(next(100).empty(), "Cell transition invalidates captured movement interval");
        check(next(100) == "walk", "Movement resumes after cell baseline");
        ++frame.epoch;
        check(next(100).empty(), "Pause or clock epoch invalidates captured movement interval");
        check(next(100) == "walk", "Movement resumes after epoch baseline");
        capture.reset();
        check(next(100).empty(), "Selection or configuration reset invalidates movement history");
        check(next(100) == "walk", "Movement resumes after explicit reset baseline");

        // An observed missing/unloaded actor keeps physiology but loses its
        // movement history. Even a gap inside the ordinary stall limit must
        // not become exercise when that same actor becomes loaded again.
        capture.reset();
        frame.position = {};
        check(next(0).empty(), "Loaded actor establishes availability baseline");
        capture.reset(); // Runtime's observed unavailable boundary.
        frame.position.x = 100;
        check(lp::movementActivity(capture.observe(frame, interval * 2), interval).empty(),
            "Reload inside stall limit does not credit the offscreen interval");
        check(next(100) == "walk", "Exercise resumes on the next complete loaded interval");

        capture.reset(); frame.position = {}; frame.running = true; frame.locomoting = true;
        check(next(0).empty(), "Safe frame establishes grounded movement baseline");
        frame.excludedMotion = true;
        check(next(100).empty(), "Entering airborne or kill-move motion grants no exercise");
        check(next(100).empty(), "Successive excluded motion frames grant no exercise");
        frame.excludedMotion = false;
        check(next(100).empty(), "Leaving airborne or kill-move motion does not credit its displacement as running");
        check(next(100) == "run", "Running resumes on the next complete safe interval");

        capture.reset(); frame.position = {}; frame.running = false; frame.swimming = true;
        frame.excludedMotion = true;
        check(next(0).empty(), "Excluded water-entry frame establishes movement baseline");
        frame.excludedMotion = false;
        check(next(100).empty(), "First swimming frame does not credit preceding excluded motion");
        check(next(100) == "swim", "Swimming resumes on the next complete safe interval");

        frame.swimming = false; frame.locomoting = false;
        check(next(0).empty(), "Safe stationary frame grants no exercise after swimming");
        frame.locomoting = true;
        check(next(100) == "walk", "Safe stationary-to-walking start remains admitted after excluded motion");
    }
}
}
int main() {
    try {
        {
            Fixture f;
            const auto config = lp::loadConfiguration(f.path);
            check(config.profiles.size() == 5, "All five profiles parsed");
            check(config.profiles.at("himbo").supported, "HIMBO available");
            check(!config.profiles.at("unp").supported, "Plain UNP not falsely advertised");
            for (const auto& [id, profile] : config.profiles) {
                check(lp::valid(profile), "Every distributed profile is valid");
                auto baseline = lp::initialState(1);
                for (const auto& [name, value] : lp::evaluate(baseline, profile))
                    check(value == 0, "Initial form has zero owned contribution");
            }
        }
        rejected([](auto& j) { j["femaleProfile"] = "unp"; });
        rejected([](auto& j) { j["maleProfile"] = "missing"; });
        rejected([](auto& j) { j["rules"]["gain"]["armz"] = 1; });
        rejected([](auto& j) {
            j["activities"][std::string("run\0extra", 9)] = j["activities"]["run"];
        });
        rejected([](auto& j) { j["activities"]["run"]["regions"]["legs"] = -1; });
        rejected([](auto& j) { j["activities"]["run"]["scale"] = 0; });
        rejected([](auto& j) { j["activities"]["run"]["energyPerUnit"] = -1; });
        rejected([](auto& j) { j["activities"]["run"]["energyPerUnit"] = 1001; });
        rejected([](auto& j) { j["tickSeconds"] = 0; });
        rejected([](auto& j) { j["morphIntervalSeconds"] = 0.1; });
        rejected([](auto& j) { j["schema"] = 2; });
        rejected([](auto& j) { j["rules"]["dailyLimit"] = -1; });
        rejected([](auto& j) { j["enabled"] = "true"; });
        rejected([](auto& j) { j["actors"]["player"] = 1; });
        rejected([](auto& j) { j["actors"]["followers"] = true; });
        rejected([](auto& j) { j["scheduling"]["maxApplyPerTick"] = 0; });
        rejected([](auto& j) { j["scheduling"]["maxApplyPerTick"] = 2.5; });
        rejected([](auto& j) { j["scheduling"]["computeDelaySeconds"] = -1; });
        rejected([](auto& j) { j["scheduling"]["applyBudgetMilliseconds"] = 100; });
        rejected([](auto& j) { j["scheduling"]["captureBudgetMilliseconds"] = 0; });
        rejected([](auto& j) { j["scheduling"]["npcIntervalSeconds"] = 0; });
        rejected([](auto& j) { j["nutrition"]["mode"] = "linked"; });
        rejected([](auto& j) { j["nutrition"]["reserveDays"] = 0; });
        rejected([](auto& j) { j["nutrition"]["basalPerDay"] = -1; });
        rejected([](auto& j) { j["nutrition"]["foodPortion"] = 1001; });
        rejected([](auto& j) { j["nutrition"]["calories"] = 1; });
        actorSwitchCompatibility();
        unresolvedIndependentNPCSelection();
        {
            Fixture f;
            f.edit([](auto& j) { j.erase("actors"); j.erase("scheduling"); });
            const auto settings = lp::loadConfiguration(f.path).settings;
            check(settings.actors.player && !settings.actors.companions && !settings.actors.otherNPCs,
                "Legacy config preserves player-only default");
        }
        {
            Fixture f;
            f.edit([](auto& j) { j.erase("nutrition"); });
            check(lp::loadConfiguration(f.path).settings.nutrition.mode == lp::NutritionMode::off,
                "legacy settings must keep nutrition disabled");
        }
        {
            Fixture f;
            std::filesystem::copy_file(f.path / "profiles/himbo.json", f.path / "profiles/duplicate.json");
            bool failed = false;
            try { (void)lp::loadConfiguration(f.path); } catch (const std::exception&) { failed = true; }
            check(failed, "Duplicate profile IDs rejected");
        }
        for (const bool zeroAlias : {false, true}) {
            Fixture f;
            f.editProfile("himbo", [&](auto& data) {
                data = legacyHimbo();
                auto first = data["morphs"][0]; first["name"] = "Muscle";
                auto alias = first; alias["name"] = "muscle";
                if (zeroAlias) {
                    alias["below"] = nlohmann::json::object();
                    alias["above"] = nlohmann::json::object();
                    alias["nutritionBelow"] = alias["nutritionAbove"] = 0.0;
                }
                data["morphs"] = nlohmann::json::array({first, alias});
            });
            bool failed = false;
            try { (void)lp::loadConfiguration(f.path); } catch (const std::exception&) { failed = true; }
            check(failed, "Case-only output aliases survived profile loading");
        }
        {
            Fixture f;
            f.editProfile("himbo", [](auto& data) {
                data = legacyHimbo();
                auto first = data["morphs"][0]; first["name"] = "Muscle";
                auto distinct = first; distinct["name"] = "mUsClE2";
                data["morphs"] = nlohmann::json::array({first, distinct});
            });
            const auto profile = lp::loadConfiguration(f.path).profiles.at("himbo");
            const auto values = lp::evaluate(lp::initialState(0), profile);
            check(values.size() == 2 && values.contains("Muscle") && values.contains("mUsClE2") &&
                !values.contains("muscle2"), "Profile loading changed distinct authored output names");
        }
        lp::MovementSample sample{1, 100, true, false, false, false, false, false, true, true};
        check(lp::movementActivity(sample, 1) == "run", "Running sample");
        sample.locomoting = false;
        check(lp::movementActivity(sample, 1).empty(), "Forced move without locomotion excluded");
        sample.locomoting = true;
        sample.sprinting = true;
        check(lp::movementActivity(sample, 1) == "sprint", "Sprint precedence");
        sample.swimming = true;
        check(lp::movementActivity(sample, 1) == "swim", "Swimming precedence");
        sample.mounted = true;
        check(lp::movementActivity(sample, 1).empty(), "Mounted travel excluded");
        sample.mounted = false; sample.paused = true;
        check(lp::movementActivity(sample, 1).empty(), "Paused motion excluded");
        sample.paused = false; sample.sameSpace = false;
        check(lp::movementActivity(sample, 1).empty(), "Cell transition excluded");
        sample.sameSpace = true; sample.distance = 10000;
        check(lp::movementActivity(sample, 1).empty(), "Teleport excluded");
        sample.distance = 100; sample.seconds = 10;
        check(lp::movementActivity(sample, 1).empty(), "Loading stall excluded");
        sample.seconds = 1; sample.distance = std::numeric_limits<double>::quiet_NaN();
        check(lp::movementActivity(sample, 1).empty(), "Nonfinite motion excluded");
        check(lp::combatActivity(true, false, false, false, true) == "melee", "Bow bash is melee");
        check(lp::combatActivity(true, false, false, false, false) == "archery", "Bow hit is archery");
        check(lp::combatActivity(false, true, false, true, false) == "powerAttack", "Power melee hit");
        check(lp::combatActivity(false, false, true, false, false) == "melee", "Unarmed hit");
        check(lp::combatActivity(false, false, false, false, false).empty(), "Spell hits excluded");
        movementCaptureTransitions();
        std::cout << "Configuration, distributed profiles and movement-admission checks passed\n";
        return 0;
    } catch (const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}
