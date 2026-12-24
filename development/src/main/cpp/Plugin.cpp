#include "living_physique/Runtime.hpp"
#include "living_physique/Readback.hpp"
#include <spdlog/sinks/basic_file_sink.h>
#include <atomic>

#if !defined(HAS_SKYRIM_MULTI_TARGETING) || !defined(ENABLE_SKYRIM_VR) || !defined(ENABLE_SKYRIM_AE) || !defined(ENABLE_SKYRIM_SE)
#error Build Living Physique with all three CommonLib runtime families.
#endif

namespace {
using lp::Runtime;
constexpr std::uint32_t serializationID = 0x4859504C; // LPYH, project namespace
std::atomic<Runtime*> readbackRuntime{};

bool runtimeSupported(const SKSE::QueryInterface* skse) {
    if (!skse || skse->IsEditor()) return false;
    const auto game = skse->RuntimeVersion();
    if (game == SKSE::RUNTIME_VR_1_4_15) return skse->SKSEVersion() >= REL::Version{2, 0, 12, 0}.pack();
    if (game == SKSE::RUNTIME_SSE_1_5_97) return skse->SKSEVersion() >= REL::Version{2, 0, 20, 0}.pack();
    if (game == SKSE::RUNTIME_SSE_1_6_640 || game == SKSE::RUNTIME_SSE_1_6_659)
        return skse->SKSEVersion() >= REL::Version{2, 2, 3, 0}.pack();
    if (game == SKSE::RUNTIME_SSE_1_6_1170 || game == SKSE::RUNTIME_SSE_1_6_1179)
        return skse->SKSEVersion() >= REL::Version{2, 2, 6, 0}.pack();
    return game == SKSE::RUNTIME_SSE_1_7_104 && skse->SKSEVersion() >= REL::Version{2, 3, 1, 0}.pack();
}

bool registerPapyrus(RE::BSScript::IVirtualMachine* vm) {
    vm->RegisterFunction("SubmitActivity", "LivingPhysique", +[](RE::StaticFunctionTag*, std::string name, float units) {
        return Runtime::get().submit(std::move(name), units);
    });
    vm->RegisterFunction("GetCondition", "LivingPhysique", +[](RE::StaticFunctionTag*, std::int32_t region) {
        return Runtime::get().condition(region);
    });
    vm->RegisterFunction("GetNutritionReserve", "LivingPhysique", +[](RE::StaticFunctionTag*) {
        return Runtime::get().nutritionReserve();
    });
    vm->RegisterFunction("GetNutritionSource", "LivingPhysique", +[](RE::StaticFunctionTag*) {
        return Runtime::get().nutritionStatus();
    });
    vm->RegisterFunction("GetNutritionMode", "LivingPhysique", +[](RE::StaticFunctionTag*) {
        return Runtime::get().nutritionMode();
    });
    vm->RegisterFunction("SetNutritionMode", "LivingPhysique", +[](RE::StaticFunctionTag*, std::int32_t choice) {
        return Runtime::get().queueNutritionMode(choice);
    });
    vm->RegisterFunction("RestoreLegacyNutritionMode", "LivingPhysique", +[](RE::StaticFunctionTag*, std::int32_t choice) {
        (void)Runtime::get().queueNutritionMode(choice, true);
    });
    vm->RegisterFunction("SubmitActivityFor", "LivingPhysique", +[](RE::StaticFunctionTag*, RE::Actor* actor, std::string name, float units) {
        return Runtime::get().submit(std::move(name), units, actor ? actor->GetFormID() : 0);
    });
    vm->RegisterFunction("GetConditionFor", "LivingPhysique", +[](RE::StaticFunctionTag*, RE::Actor* actor, std::int32_t region) {
        return actor ? Runtime::get().condition(region, actor->GetFormID()) : 0.0F;
    });
    vm->RegisterFunction("GetNutritionReserveFor", "LivingPhysique", +[](RE::StaticFunctionTag*, RE::Actor* actor) {
        return actor ? Runtime::get().nutritionReserve(actor->GetFormID()) : 0.0F;
    });
    vm->RegisterFunction("GetNutritionSourceFor", "LivingPhysique", +[](RE::StaticFunctionTag*, RE::Actor* actor) {
        return actor ? Runtime::get().nutritionStatus(actor->GetFormID()) : std::string("off");
    });
    vm->RegisterFunction("HasStateFor", "LivingPhysique", +[](RE::StaticFunctionTag*, RE::Actor* actor) {
        return actor && Runtime::get().hasState(actor->GetFormID());
    });
    vm->RegisterFunction("IsReady", "LivingPhysique", +[](RE::StaticFunctionTag*) { return Runtime::get().isReady(); });
    vm->RegisterFunction("ReloadConfiguration", "LivingPhysique", +[](RE::StaticFunctionTag*) { Runtime::get().queueReload(); });
    return true;
}
void message(SKSE::MessagingInterface::Message* m) {
    auto& runtime = Runtime::get();
    switch (m->type) {
    case SKSE::MessagingInterface::kPostPostLoad: runtime.connect(); break;
    case SKSE::MessagingInterface::kDataLoaded: runtime.startTimer(); break;
    case SKSE::MessagingInterface::kPreLoadGame: runtime.suspend(); break;
    case SKSE::MessagingInterface::kNewGame: runtime.beginSession(true); break;
    case SKSE::MessagingInterface::kPostLoadGame:
        if (m->data) runtime.beginSession();
        break;
    default: break;
    }
}
} // namespace

extern "C" __declspec(dllexport) constinit SKSE::PluginVersionData SKSEPlugin_Version = [] {
    SKSE::PluginVersionData version;
    version.PluginVersion({LP_VERSION_MAJOR, LP_VERSION_MINOR, LP_VERSION_PATCH, 0});
    version.PluginName("LivingPhysique");
    version.AuthorName("Living Physique contributors");
    version.versionIndependenceEx = SKSE::PluginVersionData::kVersionIndependentEx_AddressLibraryV5 |
        SKSE::PluginVersionData::kVersionIndependentEx_NoStructUse;
    version.compatibleVersions[0] = SKSE::RUNTIME_SSE_1_5_97.pack();
    version.compatibleVersions[1] = SKSE::RUNTIME_SSE_1_6_640.pack();
    version.compatibleVersions[2] = SKSE::RUNTIME_SSE_1_6_659.pack();
    version.compatibleVersions[3] = SKSE::RUNTIME_SSE_1_6_1170.pack();
    version.compatibleVersions[4] = SKSE::RUNTIME_SSE_1_6_1179.pack();
    version.compatibleVersions[5] = SKSE::RUNTIME_SSE_1_7_104.pack();
    version.compatibleVersions[6] = SKSE::RUNTIME_VR_1_4_15.pack();
    return version;
}();
extern "C" __declspec(dllexport) bool SKSEPlugin_Query(const SKSE::QueryInterface* skse, SKSE::PluginInfo* info) {
    if (!info) return false;
    info->infoVersion = SKSE::PluginInfo::kVersion;
    info->name = "LivingPhysique";
    info->version = REL::Version{LP_VERSION_MAJOR, LP_VERSION_MINOR, LP_VERSION_PATCH, 0}.pack();
    return runtimeSupported(skse);
}
extern "C" __declspec(dllexport) std::uint32_t LP_CopyActorReadbackV1(
    std::uint32_t actor, lp::ReadbackV1* output, std::uint32_t outputBytes) noexcept {
    if (!actor || !output || outputBytes != sizeof(lp::ReadbackV1)) return 0;
    const auto* runtime = readbackRuntime.load();
    try { return runtime && runtime->copyReadback(actor, *output) ? 1 : 0; }
    catch (...) { return 0; }
}
extern "C" __declspec(dllexport) bool SKSEPlugin_Load(const SKSE::LoadInterface* skse) {
    if (!runtimeSupported(skse)) return false;
    try {
        if (const auto directory = SKSE::log::log_directory()) {
            auto logger = std::make_shared<spdlog::logger>("LivingPhysique",
                std::make_shared<spdlog::sinks::basic_file_sink_mt>((*directory / "LivingPhysique.log").string(), true));
            spdlog::set_default_logger(std::move(logger));
            spdlog::set_level(spdlog::level::info);
            spdlog::flush_on(spdlog::level::warn);
        }
        SKSE::Init(skse, {.log = false});
        if (!SKSE::GetTaskInterface() || !SKSE::GetSerializationInterface() ||
            !SKSE::GetPapyrusInterface() || !SKSE::GetMessagingInterface()) return false;
        if (!Runtime::get().configure()) return false;
        const auto* serial = SKSE::GetSerializationInterface();
        serial->SetUniqueID(serializationID);
        serial->SetSaveCallback(+[](SKSE::SerializationInterface* s) { Runtime::get().save(s); });
        serial->SetLoadCallback(+[](SKSE::SerializationInterface* s) { Runtime::get().load(s); });
        serial->SetRevertCallback(+[](SKSE::SerializationInterface*) { Runtime::get().revert(); });
        SKSE::log::info("Living Physique {} loaded for runtime {}", LP_VERSION_TEXT, skse->RuntimeVersion().string());
        const bool registered = SKSE::GetPapyrusInterface()->Register(registerPapyrus) &&
            SKSE::GetMessagingInterface()->RegisterListener(message);
        if (registered) readbackRuntime.store(&Runtime::get());
        return registered;
    } catch (const std::exception& e) {
        SKSE::log::error("Plugin initialization failed: {}", e.what());
        return false;
    }
}
