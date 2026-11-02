#include "living_physique/Activity.hpp"
#include "living_physique/Config.hpp"
#include "living_physique/Skee.hpp"
#include <spdlog/sinks/basic_file_sink.h>
#include <atomic>
#include <chrono>
#include <cmath>
#include <mutex>
#include <optional>
#include <thread>
#include <string_view>

#if !defined(HAS_SKYRIM_MULTI_TARGETING) || !defined(ENABLE_SKYRIM_VR) || !defined(ENABLE_SKYRIM_AE) || !defined(ENABLE_SKYRIM_SE)
#error Build Living Physique with all three CommonLib runtime families.
#endif

namespace {
using Clock = std::chrono::steady_clock;
constexpr std::uint32_t recordType = 0x5453504C; // LPST
constexpr std::uint32_t serializationID = 0x4859504C; // LPYH, project namespace
constexpr std::uint32_t invalidRecordType = 0x5252504C; // LPRR: durable disabled marker
const std::filesystem::path configPath = "Data/SKSE/Plugins/LivingPhysique";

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

class Runtime final : public RE::BSTEventSink<RE::TESHitEvent>, public RE::BSTEventSink<RE::TESEquipEvent> {
public:
    static Runtime& get() { static auto* instance = new Runtime; return *instance; }
    bool configure() {
        try {
            auto next = lp::loadConfiguration(configPath);
            std::scoped_lock lock(mutex_);
            config_ = std::move(next);
            if (state_) state_->nutrition.day = state_->day;
            survivalObservation_.reset();
            forceMorphs_ = true;
            position_.reset();
            return true;
        } catch (const std::exception& e) {
            SKSE::log::error("Configuration rejected; previous configuration retained: {}", e.what());
            return false;
        }
    }
    void connect() {
        std::scoped_lock lock(mutex_);
        SKSE::log::info("RaceMenu BodyMorph v4/v5 {}", skee_.connect() ? "connected" : "unavailable");
    }
    void startTimer() {
        if (timerStarted_.exchange(true)) return;
        RE::ScriptEventSourceHolder::GetSingleton()->AddEventSink<RE::TESHitEvent>(this);
        RE::ScriptEventSourceHolder::GetSingleton()->AddEventSink<RE::TESEquipEvent>(this);
        // The worker never reads engine objects or simulation data. At most one
        // main-thread task is queued. SKSE does not unload plugins mid-process.
        timer_ = std::jthread([this](std::stop_token stop) {
            while (!stop.stop_requested()) {
                std::this_thread::sleep_for(std::chrono::milliseconds(200));
                if (!ready_.load() || pending_.exchange(true)) continue;
                const auto generation = generation_.load();
                SKSE::GetTaskInterface()->AddTask([this, generation] {
                    pending_ = false;
                    if (!ready_ || generation != generation_) return;
                    tick(generation);
                });
            }
        });
    }
    void suspend() {
        std::scoped_lock lock(mutex_);
        invalidateLocked();
    }
    void beginSession() {
        std::uint64_t generation;
        {
            std::scoped_lock lock(mutex_);
            invalidateLocked();
            generation = generation_.load();
        }
        SKSE::GetTaskInterface()->AddTask([this, generation] {
            if (generation != generation_) return;
            std::scoped_lock lock(mutex_);
            if (generation != generation_) return;
            auto* calendar = RE::Calendar::GetSingleton();
            if (!config_ || corruptLoad_ || !calendar) return;
            const double day = calendar->GetCurrentGameTime();
            if (!std::isfinite(day) || day < 0) return;
            if (!state_) state_ = lp::initialState(day);
            if (day + 0.0001 < state_->day) {
                SKSE::log::error("Co-save clock is newer than the game save; session disabled");
                return;
            }
            forceMorphs_ = true;
            survivalObservation_.reset();
            position_.reset();
            lastTick_ = Clock::now();
            lastMorph_ = Clock::time_point{};
            ready_ = true;
            SKSE::log::info("Player simulation ready at game day {}", day);
        });
    }
    void revert() {
        std::scoped_lock lock(mutex_);
        invalidateLocked();
        state_.reset();
        corruptLoad_ = false;
        forceMorphs_ = true;
        lastProfile_.clear();
        loadedRecords_.clear();
    }
    void save(SKSE::SerializationInterface* serial) {
        std::scoped_lock lock(mutex_);
        if (corruptLoad_) {
            // Keep bounded unsupported/newer records byte-for-byte for recovery
            // by a compatible plugin. The marker prevents a later save/load from
            // silently turning a corrupt record into a fresh baseline.
            for (const auto& record : loadedRecords_)
                if (serial->OpenRecord(record.type, record.version) && !record.bytes.empty())
                    serial->WriteRecordData(record.bytes.data(), static_cast<std::uint32_t>(record.bytes.size()));
            serial->OpenRecord(invalidRecordType, 1);
            return;
        }
        if (!state_) return;
        const auto bytes = lp::encode(*state_);
        if (!serial->OpenRecord(recordType, 2) ||
            !serial->WriteRecordData(bytes.data(), static_cast<std::uint32_t>(bytes.size())))
            SKSE::log::error("Failed to write Living Physique co-save record");
    }
    void load(SKSE::SerializationInterface* serial) {
        std::scoped_lock lock(mutex_);
        bool seen = false;
        std::size_t retainedBytes{};
        std::uint32_t type{}, version{}, length{};
        while (serial->GetNextRecordInfo(type, version, length)) {
            if (type == invalidRecordType) { corruptLoad_ = true; continue; }
            if (type != recordType) continue;
            if (length > 1024 * 1024 || retainedBytes + length > 1024 * 1024) {
                corruptLoad_ = true;
                continue;
            }
            std::vector<std::uint8_t> bytes(length);
            const bool read = serial->ReadRecordData(bytes.data(), length) == length;
            if (read) {
                retainedBytes += length;
                loadedRecords_.push_back({type, version, bytes});
            }
            if (seen || (version != 1 && version != 2) || !read ||
                (version == 1 && bytes.size() != 176) || (version == 2 && bytes.size() != 192)) {
                corruptLoad_ = true; continue;
            }
            seen = true;
            lp::State candidate;
            if (!lp::decode(bytes, candidate))
                corruptLoad_ = true;
            else state_ = candidate;
        }
        if (corruptLoad_) {
            state_.reset();
            SKSE::log::error("Invalid or duplicate Living Physique co-save; session disabled");
        }
    }
    bool submit(std::string name, double units) {
        const auto generation = generation_.load();
        if (!std::isfinite(units) || units <= 0 || units > 10000 || !ready_) return false;
        {
            std::scoped_lock lock(mutex_);
            if (!ready_ || generation != generation_ || !config_ || !config_->settings.activities.contains(name)) return false;
        }
        SKSE::GetTaskInterface()->AddTask([this, generation, name = std::move(name), units] {
            if (!ready_ || generation != generation_) return;
            std::scoped_lock lock(mutex_);
            if (!ready_ || generation != generation_) return;
            auto* player = eligiblePlayer();
            if (player && !paused()) trainLocked(name, units);
        });
        return true; // queued, not a promise of accepted uncapped training
    }
    float condition(std::int32_t index) {
        std::scoped_lock lock(mutex_);
        if (!state_ || index < 0 || static_cast<std::size_t>(index) >= lp::regionCount) return 0;
        return static_cast<float>(state_->regions[static_cast<std::size_t>(index)].condition);
    }
    float nutritionReserve() {
        std::scoped_lock lock(mutex_);
        return state_ ? static_cast<float>(state_->nutrition.reserve) : 0.0f;
    }
    std::string nutritionStatus() {
        std::scoped_lock lock(mutex_);
        return config_ && state_ && config_->settings.enabled ? std::string(lp::nutritionSourceName(lp::nutritionSource(config_->settings.nutrition,
            survivalObservation_.value_or(lp::SurvivalSample{})))) : "off";
    }
    bool isReady() const { return ready_ && skee_.available(); }
    void queueReload() {
        const auto generation = generation_.load();
        SKSE::GetTaskInterface()->AddTask([this, generation] {
            if (generation == generation_) configure();
        });
    }
    RE::BSEventNotifyControl ProcessEvent(const RE::TESHitEvent* event,
        RE::BSTEventSource<RE::TESHitEvent>*) override {
        const auto generation = generation_.load();
        if (!event || !ready_) return RE::BSEventNotifyControl::kContinue;
        // The event callback may be outside an SKSE task: copy stable scalar IDs
        // only, then resolve player and weapon on the task thread.
        const auto target = event->target ? event->target->GetFormID() : 0;
        const auto cause = event->cause ? event->cause->GetFormID() : 0;
        const auto source = event->source;
        const bool blocked = event->flags.all(RE::TESHitEvent::Flag::kHitBlocked);
        const bool power = event->flags.all(RE::TESHitEvent::Flag::kPowerAttack);
        const bool bash = event->flags.all(RE::TESHitEvent::Flag::kBashAttack);
        if (!ready_ || generation != generation_) return RE::BSEventNotifyControl::kContinue;
        if (target != 0x14 && cause != 0x14) return RE::BSEventNotifyControl::kContinue;
        SKSE::GetTaskInterface()->AddTask([this, target, cause, source, blocked, power, bash, generation] {
            if (!ready_ || generation != generation_) return;
            std::scoped_lock lock(mutex_);
            if (!ready_ || generation != generation_) return;
            if (!eligiblePlayer() || paused()) return;
            if (target == 0x14 && cause != 0x14 && blocked) trainLocked("block", 1.0);
            if (cause == 0x14 && target != 0x14) {
                const auto* form = RE::TESForm::LookupByID(source);
                const auto* weapon = form ? form->As<RE::TESObjectWEAP>() : nullptr;
                const auto activity = lp::combatActivity(weapon && weapon->IsRanged(),
                    weapon && weapon->IsMelee(), source == 0, power, bash);
                if (!activity.empty()) trainLocked(activity, 1.0);
            }
        });
        return RE::BSEventNotifyControl::kContinue;
    }
    RE::BSEventNotifyControl ProcessEvent(const RE::TESEquipEvent* event,
        RE::BSTEventSource<RE::TESEquipEvent>*) override {
        const auto generation = generation_.load();
        if (!event || !event->equipped || !ready_ || !event->actor ||
            event->actor->GetFormID() != 0x14) return RE::BSEventNotifyControl::kContinue;
        const auto foodID = event->baseObject;
        SKSE::GetTaskInterface()->AddTask([this, generation, foodID] {
            if (!ready_ || generation != generation_) return;
            std::scoped_lock lock(mutex_);
            if (!ready_ || generation != generation_ || !config_ || !state_ || !config_->settings.enabled) return;
            if (!eligiblePlayer()) return;
            const auto* food = RE::TESForm::LookupByID<RE::AlchemyItem>(foodID);
            if (!food || !food->IsFood()) return;
            // Eating through the inventory is commonly paused. The equip event
            // is the consumption signal; locomotion's menu filter must not drop it.
            const auto day = dayLocked();
            if (!std::isfinite(day) || day < state_->day) return;
            try {
                auto next = lp::advance(*state_, day, config_->settings.rules);
                const auto sample = advanceNutritionLocked(next, day);
                next.nutrition = lp::feedNutrition(next.nutrition, day, config_->settings.nutrition.foodPortion,
                    config_->settings.nutrition, sample);
                state_ = next;
            } catch (const std::exception& e) { SKSE::log::error("Food event rejected: {}", e.what()); }
        });
        return RE::BSEventNotifyControl::kContinue;
    }
private:
    void invalidateLocked() {
        ready_ = false;
        ++generation_;
        position_.reset();
        survivalObservation_.reset();
    }
    bool paused() const {
        auto* ui = RE::UI::GetSingleton();
        return !ui || ui->GameIsPaused() ||
            ui->IsMenuOpen(RE::MainMenu::MENU_NAME) || ui->IsMenuOpen(RE::LoadingMenu::MENU_NAME) ||
            ui->IsMenuOpen(RE::RaceSexMenu::MENU_NAME);
    }
    RE::PlayerCharacter* eligiblePlayer() const {
        auto* player = RE::PlayerCharacter::GetSingleton();
        if (!config_ || !state_ || !player || !player->Is3DLoaded() || player->IsDead() || !player->GetRace()) return nullptr;
        if (!player->GetRace()->HasKeywordString("ActorTypeNPC")) return nullptr;
        return player;
    }
    double dayLocked() const {
        auto* calendar = RE::Calendar::GetSingleton();
        return calendar ? static_cast<double>(calendar->GetCurrentGameTime()) : state_->day;
    }
    lp::SurvivalSample survivalSampleLocked() const {
        lp::SurvivalSample sample;
        auto* handler = RE::TESDataHandler::GetSingleton();
        if (!handler) return sample;
        static constexpr std::string_view file = "ccQDRSSE001-SurvivalMode.esl";
        const auto* provider = handler->LookupModByName(file);
        if (!provider || provider->GetCompileIndex() == 0xFF) return sample;
        const auto global = [handler](RE::FormID id, std::string_view editorID) -> const RE::TESGlobal* {
            const auto* result = handler->LookupForm<RE::TESGlobal>(id, file);
            const auto* actual = result ? result->GetFormEditorID() : nullptr;
            return result && actual && editorID == actual && std::isfinite(result->value) ? result : nullptr;
        };
        // Verified against installed official ESL; provenance in nutrition.md.
        const auto* mode = global(0x826, "Survival_ModeEnabled");
        if (!mode || (mode->value != 0 && mode->value != 1)) {
            sample.modeKnown = false;
            return sample;
        }
        sample.enabled = mode->value != 0;
        const auto* hunger = global(0x81A, "Survival_HungerNeedValue");
        const auto* maximum = global(0x80C, "Survival_HungerNeedMaxValue");
        const auto* stage1 = global(0x806, "Survival_HungerStage1Value");
        if (!hunger || !maximum || !stage1 || maximum->value <= 0 ||
            hunger->value < 0 || hunger->value > maximum->value || stage1->value < 0 || stage1->value >= maximum->value)
            return sample;
        sample.available = true;
        sample.hunger = hunger->value / maximum->value;
        sample.wellFedThreshold = stage1->value / maximum->value;
        return sample;
    }
    lp::SurvivalSample advanceNutritionLocked(lp::State& next, double day) {
        const auto current = survivalSampleLocked();
        const auto held = survivalObservation_.value_or(current);
        next.nutrition = lp::advanceNutrition(state_->nutrition, day, config_->settings.nutrition, held);
        survivalObservation_ = current;
        return current;
    }
    void trainLocked(std::string_view name, double units) {
        if (!config_ || !state_ || !config_->settings.enabled) return;
        const auto it = config_->settings.activities.find(name);
        if (it == config_->settings.activities.end()) return;
        const auto day = std::max(dayLocked(), state_->day);
        try {
            auto next = lp::trainActivity(*state_, day, units, it->second, config_->settings.rules);
            const auto sample = advanceNutritionLocked(next, day);
            next.nutrition = lp::expendNutrition(next.nutrition, day, units * it->second.energyPerUnit,
                config_->settings.nutrition, sample);
            state_ = next;
        } catch (const std::exception& e) { SKSE::log::error("Training rejected: {}", e.what()); }
    }
    void tick(std::uint64_t generation) {
        std::scoped_lock lock(mutex_);
        if (!ready_ || generation != generation_ || !config_ || !state_) return;
        const auto now = Clock::now();
        const double seconds = std::chrono::duration<double>(now - lastTick_).count();
        if (seconds < config_->settings.tickSeconds) return;
        lastTick_ = now;
        auto* player = eligiblePlayer();
        if (paused() || !player) { position_.reset(); return; }
        if (!config_->settings.enabled) {
            if (forceMorphs_ && skee_.available()) { skee_.clear(player); forceMorphs_ = false; }
            position_.reset();
            return;
        }
        const auto day = dayLocked();
        if (!std::isfinite(day) || day + 0.0001 < state_->day) {
            SKSE::log::error("Unexpected game-clock rollback; session suspended until reload");
            ready_ = false;
            return;
        }
        auto next = lp::advance(*state_, std::max(day, state_->day), config_->settings.rules);
        const auto survival = advanceNutritionLocked(next, next.day);
        state_ = next;
        const auto position = player->GetPosition();
        const auto* cell = player->GetParentCell();
        const auto cellID = cell ? cell->GetFormID() : 0;
        if (position_) {
            const double dx = position.x - position_->x;
            const double dy = position.y - position_->y;
            const double dz = position.z - position_->z;
            const lp::MovementSample sample{seconds, std::sqrt(dx*dx + dy*dy + dz*dz),
                cellID != 0 && cellID == cell_, false, player->IsOnMount(), player->IsSwimming(),
                player->IsSprinting(), player->IsSneaking(), player->IsRunning(),
                player->IsMoving() && !player->IsInMidair() && !player->IsInKillMove()};
            const auto activity = lp::movementActivity(sample, config_->settings.tickSeconds);
            if (!activity.empty()) trainLocked(activity, seconds);
        }
        position_ = position;
        cell_ = cellID;
        if (!skee_.available()) return;
        const bool female = player->GetActorBase()->GetSex() == RE::SEX::kFemale;
        const auto& id = female ? config_->settings.femaleProfile : config_->settings.maleProfile;
        const auto* root = player->Get3D();
        if (lastProfile_ != id || lastRoot_ != root) forceMorphs_ = true;
        const double sinceMorph = std::chrono::duration<double>(now - lastMorph_).count();
        if (forceMorphs_ || sinceMorph >= config_->settings.morphIntervalSeconds) {
            const auto source = lp::nutritionSource(config_->settings.nutrition, survival);
            skee_.apply(player, lp::evaluate(*state_, config_->profiles.at(id),
                source == lp::NutritionSource::standalone || source == lp::NutritionSource::survival),
                config_->settings.morphEpsilon, forceMorphs_);
            forceMorphs_ = false;
            lastMorph_ = now;
            lastProfile_ = id;
            lastRoot_ = root;
        }
    }
    std::mutex mutex_;
    std::optional<lp::Configuration> config_;
    std::optional<lp::State> state_;
    std::optional<lp::SurvivalSample> survivalObservation_;
    lp::Skee skee_;
    std::atomic<bool> ready_{}, pending_{}, timerStarted_{};
    std::atomic<std::uint64_t> generation_{};
    std::jthread timer_;
    bool forceMorphs_{true}, corruptLoad_{};
    struct OpaqueRecord { std::uint32_t type{}, version{}; std::vector<std::uint8_t> bytes; };
    std::vector<OpaqueRecord> loadedRecords_;
    std::optional<RE::NiPoint3> position_;
    RE::FormID cell_{};
    std::string lastProfile_;
    const RE::NiAVObject* lastRoot_{}; // comparison token, never dereferenced
    Clock::time_point lastTick_{}, lastMorph_{};
};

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
    case SKSE::MessagingInterface::kNewGame: runtime.beginSession(); break;
    case SKSE::MessagingInterface::kPostLoadGame:
        if (m->data) runtime.beginSession();
        break;
    default: break;
    }
}
} // namespace

extern "C" __declspec(dllexport) constinit SKSE::PluginVersionData SKSEPlugin_Version = [] {
    SKSE::PluginVersionData version;
    version.PluginVersion({0, 2, 0, 0});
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
    info->version = 2;
    return runtimeSupported(skse);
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
        SKSE::log::info("Living Physique 0.2.0: multi-runtime candidate {}; game qualification pending",
            skse->RuntimeVersion().string());
        return SKSE::GetPapyrusInterface()->Register(registerPapyrus) &&
            SKSE::GetMessagingInterface()->RegisterListener(message);
    } catch (const std::exception& e) {
        SKSE::log::error("Plugin initialization failed: {}", e.what());
        return false;
    }
}
