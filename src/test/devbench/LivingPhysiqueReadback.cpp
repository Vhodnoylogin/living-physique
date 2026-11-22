#include "LivingPhysiqueReadback.h"
#include "MainThread.h"
#include "Readback.hpp"  // The LP subject ABI header, copied by the staging recipe.
#include "ToolExtensions.h"

#include <RE/T/TESDataHandler.h>
#include <RE/T/TESFile.h>
#include <RE/T/TESGlobal.h>
#include <RE/U/UI.h>
#include <Windows.h>

#include <charconv>
#include <chrono>
#include <cmath>
#include <format>
#include <string_view>
#include <utility>

namespace dvb::LivingPhysiqueReadback {
namespace {
std::string formatForm(std::uint32_t id) { return std::format("0x{:08X}", id); }

json officialSurvival() {
    constexpr std::string_view plugin = "ccQDRSSE001-SurvivalMode.esl";
    auto* handler = RE::TESDataHandler::GetSingleton();
    if (!handler) return {{"providerLoaded", nullptr}};
    const auto* loaded = handler->LookupModByName(plugin);
    if (!loaded || loaded->GetCompileIndex() == 0xFF) return {{"providerLoaded", false}};
    const auto field = [&](RE::FormID id, std::string_view editorId) -> json {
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

json ReadActor(const json& args, const ToolContext&) {
    if (!args.is_object() || !args.contains("kind") || args.at("kind") != "living_physique_actor" ||
        !args.contains("actorFormId") || !args.at("actorFormId").is_string() ||
        (args.contains("readSurvivalGlobals") && !args.at("readSurvivalGlobals").is_boolean()) ||
        args.size() > (args.contains("readSurvivalGlobals") ? 3 : 2))
        throw ToolError(400, "Expected exact actorFormId and optional readSurvivalGlobals");
    const auto text = args.at("actorFormId").get<std::string>();
    std::uint32_t id{};
    if (text.size() != 10 || !text.starts_with("0x")) throw ToolError(400, "Expected actorFormId as 0xXXXXXXXX");
    const auto parsed = std::from_chars(text.data() + 2, text.data() + text.size(), id, 16);
    if (parsed.ec != std::errc{} || parsed.ptr != text.data() + text.size() || !id)
        throw ToolError(400, "Expected a nonzero actorFormId as 0xXXXXXXXX");
    const bool globals = args.value("readSurvivalGlobals", false);
    if (globals && id != 0x14) throw ToolError(400, "Survival globals apply to the player readback only");
    return MainThread::RunAndWait([id, globals]() -> json {
        auto* ui = RE::UI::GetSingleton();
        if (!ui) throw ToolError(503, "Native UI state is unavailable");
        json out{{"contract", "living_physique.actor_readback"}, {"schemaVersion", 1},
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
            if (globals) out["officialSurvivalGlobals"] = officialSurvival();
        }
        return out;
    }, std::chrono::milliseconds(1500), nullptr, MainThread::Queue::kUi);
}
}

void Register() {
    json descriptor{{"description", "Read cached LP actor state and the last admitted player meal in an SKSE UI task."}};
    descriptor["inputSchema"] = {{"type", "object"}, {"required", {"kind", "actorFormId"}},
        {"additionalProperties", false}, {"properties", {{"actorFormId", {{"type", "string"}}},
            {"kind", {{"const", "living_physique_actor"}}},
            {"readSurvivalGlobals", {{"type", "boolean"}}}}}};
    ToolExtensions::Register("inspect", "living_physique_actor", std::move(descriptor), &ReadActor);
}
}
