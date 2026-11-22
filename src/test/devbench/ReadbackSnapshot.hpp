#pragma once

#include "Readback.hpp"

#include <RE/T/TESDataHandler.h>
#include <RE/T/TESFile.h>
#include <RE/T/TESGlobal.h>
#include <RE/U/UI.h>
#include <Windows.h>
#include <nlohmann/json.hpp>

#include <charconv>
#include <cmath>
#include <cstdint>
#include <format>
#include <stdexcept>
#include <string>
#include <string_view>

namespace lp::testreadback {
using Json = nlohmann::json;

struct Request {
    std::uint32_t actor;
    bool survival;
};

struct UIUnavailable : std::runtime_error {
    using std::runtime_error::runtime_error;
};

inline std::string formatForm(std::uint32_t id) { return std::format("0x{:08X}", id); }

inline Json officialSurvival() {
    constexpr std::string_view plugin = "ccQDRSSE001-SurvivalMode.esl";
    auto* handler = RE::TESDataHandler::GetSingleton();
    if (!handler) return {{"providerLoaded", nullptr}};
    const auto* loaded = handler->LookupModByName(plugin);
    if (!loaded || loaded->GetCompileIndex() == 0xFF) return {{"providerLoaded", false}};
    const auto field = [&](RE::FormID id, std::string_view editorId) -> Json {
        const auto* global = handler->LookupForm<RE::TESGlobal>(id, plugin);
        const auto* actual = global ? global->GetFormEditorID() : nullptr;
        if (!actual || editorId != actual || !std::isfinite(global->value)) return nullptr;
        return global->value;
    };
    return {{"providerLoaded", true},
        {"enabled", field(0x826, "Survival_ModeEnabled")},
        {"hunger", field(0x81A, "Survival_HungerNeedValue")},
        {"maximum", field(0x80C, "Survival_HungerNeedMaxValue")},
        {"stage1", field(0x806, "Survival_HungerStage1Value")}};
}

inline Request parse(const Json& args, std::string_view expectedKind) {
    if (!args.is_object() || !args.contains("kind") || !args.at("kind").is_string() ||
        args.at("kind").get_ref<const std::string&>() != expectedKind ||
        !args.contains("actorFormId") || !args.at("actorFormId").is_string() ||
        (args.contains("readSurvivalGlobals") && !args.at("readSurvivalGlobals").is_boolean()) ||
        args.size() > (args.contains("readSurvivalGlobals") ? 3 : 2))
        throw std::invalid_argument("Expected exact actorFormId and optional readSurvivalGlobals");
    const auto text = args.at("actorFormId").get<std::string>();
    std::uint32_t id{};
    if (text.size() != 10 || !text.starts_with("0x")) throw std::invalid_argument("Expected actorFormId as 0xXXXXXXXX");
    const auto parsed = std::from_chars(text.data() + 2, text.data() + text.size(), id, 16);
    if (parsed.ec != std::errc{} || parsed.ptr != text.data() + text.size() || !id)
        throw std::invalid_argument("Expected a nonzero actorFormId as 0xXXXXXXXX");
    const bool globals = args.value("readSurvivalGlobals", false);
    if (globals && id != 0x14) throw std::invalid_argument("Survival globals apply to the player readback only");
    return {id, globals};
}

inline Json snapshot(const Request& request) {
    const auto id = request.actor;
    auto* ui = RE::UI::GetSingleton();
    if (!ui) throw UIUnavailable("Native UI state is unavailable");
    Json out{{"contract", "living_physique.actor_readback"}, {"schemaVersion", 1},
        {"actorFormId", formatForm(id)}, {"inventoryOpen", ui->IsMenuOpen("InventoryMenu")},
        {"worldPaused", ui->GameIsPaused()}, {"available", false}};
    const auto lpModule = GetModuleHandleW(L"LivingPhysique.dll");
    const auto copy = lpModule ? reinterpret_cast<lp::CopyActorReadbackV1>(
        GetProcAddress(lpModule, "LP_CopyActorReadbackV1")) : nullptr;
    lp::ReadbackV1 state{};
    if (!copy || !copy(id, &state, sizeof(state))) return out;

    out["available"] = true;
    out["ready"] = bool(state.flags & lp::ReadbackV1::ready);
    out["hasState"] = bool(state.flags & lp::ReadbackV1::hasState);
    out["admissionActive"] = bool(state.flags & lp::ReadbackV1::admissionActive);
    out["session"] = state.session;
    out["nutritionMode"] = state.nutritionMode;
    out["pendingReceipts"] = state.pendingReceipts;
    if (out["hasState"] == true) {
        out["cached"] = {{"baseFormId", formatForm(state.base)}, {"incarnation", state.incarnation},
            {"revision", state.revision}, {"day", state.day}, {"nutritionDay", state.nutritionDay},
            {"nutritionSource", state.nutritionSource}, {"reserve", state.reserve},
            {"pendingCommands", state.pendingCommands}, {"conditions", state.conditions}};
    }
    if (id == 0x14) {
        out["admittedMeals"] = state.admittedPlayerMeals;
        if (state.admittedPlayerMeals) {
            out["lastAdmittedMeal"] = {{"foodFormId", formatForm(state.foodForm)}, {"day", state.foodDay},
                {"survival", {{"available", bool(state.foodFlags & lp::ReadbackV1::foodAvailable)},
                    {"enabled", bool(state.foodFlags & lp::ReadbackV1::foodEnabled)},
                    {"modeKnown", bool(state.foodFlags & lp::ReadbackV1::foodModeKnown)},
                    {"hunger", state.foodHunger}, {"wellFedThreshold", state.foodThreshold}}}};
        }
        if (request.survival) out["officialSurvivalGlobals"] = officialSurvival();
    }
    return out;
}

inline Json schema(std::string_view expectedKind) {
    return {{"type", "object"}, {"required", {"kind", "actorFormId"}},
        {"additionalProperties", false}, {"properties", {{"actorFormId", {{"type", "string"}}},
            {"kind", {{"const", std::string(expectedKind)}}},
            {"readSurvivalGlobals", {{"type", "boolean"}}}}}};
}
}
