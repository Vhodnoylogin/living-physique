#include "living_physique/Runtime.hpp"
#include "living_physique/ModeSelection.hpp"
#include "living_physique/Activity.hpp"
#include "living_physique/ActorEligibility.hpp"
#include "living_physique/MorphQueue.hpp"
#include "living_physique/MovementAdmission.hpp"
#include "living_physique/Observation.hpp"
#include "living_physique/PapyrusActivity.hpp"
#include "living_physique/Readback.hpp"
#include "living_physique/SessionClock.hpp"
#include "living_physique/Skee.hpp"
#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstring>
#include <mutex>
#include <new>
#include <limits>
#include <set>
#include <stdexcept>
#include <thread>
#include <unordered_set>

namespace lp {
namespace {
using Clock = std::chrono::steady_clock;
constexpr std::uint32_t legacyRecord = 0x5453504C; // LPST
constexpr std::uint32_t actorRecord = 0x5341504C; // LPAS
constexpr std::uint32_t inboxRecord = 0x4E49504C; // LPIN
constexpr std::uint32_t clockRecord = 0x4B43504C; // LPCK
constexpr std::uint32_t invalidRecord = 0x5252504C; // LPRR
constexpr ActorId playerID = playerActorId;
constexpr std::size_t maximumRecord = 32 * 1024 * 1024;
static_assert(static_cast<unsigned>(NutritionMode::off) == 0 &&
    static_cast<unsigned>(NutritionMode::standalone) == 1 &&
    static_cast<unsigned>(NutritionMode::survival) == 2 && static_cast<unsigned>(NutritionMode::automatic) == 3);
static_assert(static_cast<unsigned>(NutritionSource::off) == 0 &&
    static_cast<unsigned>(NutritionSource::standalone) == 1 &&
    static_cast<unsigned>(NutritionSource::survival) == 2 && static_cast<unsigned>(NutritionSource::unavailable) == 3);
const std::filesystem::path configPath = "Data/SKSE/Plugins/LivingPhysique";
bool paused() {
    auto* ui = RE::UI::GetSingleton();
    return !ui || ui->GameIsPaused() || ui->IsMenuOpen(RE::MainMenu::MENU_NAME) ||
        ui->IsMenuOpen(RE::LoadingMenu::MENU_NAME) || ui->IsMenuOpen(RE::RaceSexMenu::MENU_NAME);
}
bool biological(RE::Actor* actor) {
    return actor && !actor->IsDeleted() && !actor->IsDead() &&
        actor->GetActorBase() && actor->GetRace() && actor->GetRace()->HasKeywordString("ActorTypeNPC");
}
bool usable(RE::Actor* actor) { return biological(actor) && actor->Is3DLoaded(); }
ActorEligibility eligibility(RE::Actor* actor, bool trackedHuman, const Configuration& config) {
    if (!actor || !actor->GetActorBase()) return ActorEligibility::excluded;
    const auto& profileName = actor->GetActorBase()->GetSex() == RE::SEX::kFemale ?
        config.settings.femaleProfile : config.settings.maleProfile;
    const auto profile = config.profiles.find(profileName);
    return actorEligibility({
        config.settings.enabled && selected(config.settings.actors,
            actor->GetFormID() == playerID, actor->IsPlayerTeammate()),
        !actor->IsDeleted() && !actor->IsDead(),
        actor->GetRace() && actor->GetRace()->HasKeywordString("ActorTypeNPC"),
        profile != config.profiles.end() && profile->second.supported,
        trackedHuman});
}
ActorEligibility unresolvedEligibility(const Settings& settings, ActorId id,
    std::optional<bool> lastObservedCompanion, bool admissionActive) {
    if (!settings.enabled || id == playerID)
        return unresolvedActorEligibility(settings.enabled && settings.actors.player, admissionActive);
    return unresolvedNPCEligibility(settings.actors.companions, settings.actors.otherNPCs,
        lastObservedCompanion, admissionActive);
}
ServiceClass appearanceService(ActorId id, std::optional<bool> companion) noexcept {
    if (id == playerID) return ServiceClass::player;
    return companion.value_or(false) ? ServiceClass::companion : ServiceClass::ordinary;
}
double gameDay() {
    const auto* calendar = RE::Calendar::GetSingleton();
    return calendar && calendar->gameDaysPassed ? calendar->gameDaysPassed->value : -1;
}
double milliseconds() { return std::chrono::duration<double, std::milli>(Clock::now().time_since_epoch()).count(); }
SurvivalSample survivalSample() {
    SurvivalSample sample;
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
    const auto* mode = global(0x826, "Survival_ModeEnabled");
    if (!mode || (mode->value != 0 && mode->value != 1)) { sample.modeKnown = false; return sample; }
    sample.enabled = mode->value != 0;
    const auto* hunger = global(0x81A, "Survival_HungerNeedValue");
    const auto* maximum = global(0x80C, "Survival_HungerNeedMaxValue");
    const auto* stage1 = global(0x806, "Survival_HungerStage1Value");
    if (!hunger || !maximum || !stage1 || maximum->value <= 0 || hunger->value < 0 ||
        hunger->value > maximum->value || stage1->value < 0 || stage1->value >= maximum->value) return sample;
    sample.available = true;
    sample.hunger = hunger->value / maximum->value;
    sample.wellFedThreshold = stage1->value / maximum->value;
    return sample;
}
} // namespace

struct Runtime::Impl {
    struct View {
        std::uint32_t handle{}, baseId{};
        std::optional<bool> companion;
        bool desired{}, force{true};
        MovementCapture movement;
        const RE::NiAVObject* root{}; // comparison token only, game thread
        const RE::NiAVObject* clearedRoot{};
        std::string profile;
        std::uint64_t appliedRevision{};
        std::uint64_t projectionToken{};
        std::uint64_t resultToken{};
        bool projectedNutrition{};
        ObservationOrigin receiptOrigin{}; // Safe game-task witness; callback threads only copy/invalidate it.
        Clock::time_point observed{}, applied{};
    };
    struct OpaqueRecord { std::uint32_t type{}, version{}; std::vector<std::uint8_t> bytes; };
    struct PlayerMealReadback {
        std::uint64_t count{};
        RE::FormID source{};
        double day{};
        SurvivalSample sample;
    };
    mutable std::mutex mutex;
    std::shared_ptr<const Configuration> fileConfig;
    std::shared_ptr<const Configuration> config;
    NutritionSelection nutritionSelection;
    Deferred calculation{DeferredOptions{.reservePlayer = true, .reserveMovement = true}};
    Skee skee;
    MorphQueue applications{maxOrdinaryActors + 1};
    std::vector<DeferredResult> pendingPublication;
    std::size_t publicationCursor{};
    ObservationInbox inbox;
    std::unordered_map<ActorId, View> views;
    std::vector<ActorId> tracked; // bounded fair reconciliation; includes unloaded actors
    std::size_t trackedCursor{}, highCursor{};
    std::set<ActorId> companions;
    ActorId companionCursor{};
    std::optional<DeferredCheckpoint> loaded;
    std::vector<OpaqueRecord> loadedRecords;
    std::atomic<bool> ready{}, starting{}, pending{}, timerStarted{};
    std::atomic<std::uint64_t> generation{};
    std::jthread timer;
    bool corrupt{}, runtimeFault{};
    std::uint64_t configToken{1};
    std::uint64_t nextProjectionToken{};
    std::uint64_t motionEpoch{};
    bool wasPaused{};
    SurvivalSample playerSurvival;
    PlayerMealReadback lastPlayerMeal;
    bool refreshPlayerSurvivalAfterReceipts{};
    std::uint64_t backpressure{};
    std::uint64_t refusedMovement{};
    std::uint64_t unknownOriginRejections{}, staleOriginRejections{};
    Clock::time_point lastOriginWarning{};
    std::set<std::string_view> reportedActivityOutcomes;
    SessionClock sessionClock;
    Clock::time_point lastCapture{}, lastApplication{}, lastWarning{};

    std::chrono::milliseconds delay() const {
        return std::chrono::milliseconds{static_cast<std::int64_t>(config->settings.scheduling.computeDelaySeconds * 1000)};
    }
    DeferredCommand boundary(double day, ActorId id, std::optional<SurvivalSample> observation = std::nullopt) {
        DeferredCommand command;
        command.day = day;
        command.rules = config->settings.rules;
        command.nutrition = config->settings.nutrition;
        if (observation) command.sample = *observation;
        else {
            if (id == playerID) playerSurvival = survivalSample();
            command.sample = id == playerID ? playerSurvival : SurvivalSample{};
        }
        return command;
    }
    bool selectedActor(RE::Actor* actor) const {
        return config->settings.enabled && selected(config->settings.actors,
            actor->GetFormID() == playerID, actor->IsPlayerTeammate());
    }
    void rejectOrigin(const ObservationOrigin& origin) {
        if (origin.state == OriginState::unknown) ++unknownOriginRejections; else ++staleOriginRejections;
        const auto now = Clock::now();
        if (now - lastOriginWarning < std::chrono::seconds(10)) return;
        lastOriginWarning = now;
        SKSE::log::warn("Event participant not admitted: unknown form origin={}, ineligible/stale origin={}; no retrospective classification",
            unknownOriginRejections, staleOriginRejections);
    }
    void invalidateOrigins(ActorId id) {
        inbox.invalidateOrigins(id);
        if (const auto it = views.find(id); it != views.end()) lp::invalidate(it->second.receiptOrigin);
    }
    ObservationOrigin cachedOrigin(ActorId id) const {
        const auto it = views.find(id);
        return it == views.end() ? ObservationOrigin{} : it->second.receiptOrigin;
    }
    bool stampOrigins(Observation& receipt) {
        receipt.actorOrigin = cachedOrigin(receipt.actor);
        receipt.targetOrigin = receipt.target ? cachedOrigin(receipt.target) : ObservationOrigin{};
        const bool defender = receipt.kind == ObservationKind::hit && receipt.blocked && receipt.target != receipt.actor &&
            eligible(receipt.targetOrigin);
        if (eligible(receipt.actorOrigin) || defender) return true;
        rejectOrigin(receipt.actor ? receipt.actorOrigin : receipt.targetOrigin);
        return false;
    }
    // Existing SKSE game-task collection only. No actor/race/selection queries
    // are added to an engine event or Papyrus callback.
    ObservationOrigin observeOrigin(RE::Actor* actor) {
        if (!actor) return {};
        const auto id = actor->GetFormID();
        const auto it = views.find(id);
        if (it == views.end()) return {};
        auto& view = it->second;
        const auto* base = actor->GetActorBase(); const auto* race = actor->GetRace();
        if (!base || !race) { invalidateOrigins(id); return view.receiptOrigin; }
        const bool identity = (!view.baseId || view.baseId == base->GetFormID()) &&
            (!view.handle || view.handle == actor->GetHandle().native_handle());
        const bool wanted = identity && view.desired && usable(actor) &&
            eligibility(actor, true, *config) == ActorEligibility::active;
        const ObservationOrigin current{wanted ? OriginState::eligible : OriginState::ineligible,
            base->GetFormID(), race->GetFormID()};
        if (view.receiptOrigin.state != OriginState::unknown && view.receiptOrigin != current)
            invalidateOrigins(id);
        view.receiptOrigin = current;
        return current;
    }
    bool acceptOrigin(const ObservationOrigin& captured, RE::Actor* actor) {
        const auto current = observeOrigin(actor);
        if (sameEligibleOrigin(captured, current)) return true;
        rejectOrigin(captured); return false;
    }
    void warnBackpressure() {
        ++backpressure;
        if (Clock::now() - lastWarning < std::chrono::seconds(10)) return;
        lastWarning = Clock::now();
        SKSE::log::warn("Deferred backpressure ({} refusals, {} movement intervals not admitted); accepted events retained",
            backpressure, refusedMovement);
    }
    void observeRole(ActorId id, View& view, bool companion) {
        if (view.companion == companion) return;
        if (id != playerID) {
            if (companion) companions.insert(id); else companions.erase(id);
        }
        view.companion = companion;
        const auto service = appearanceService(id, view.companion);
        calculation.setServiceClass(id, service);
        applications.setServiceClass(id, service);
    }
    void requestClear(ActorId id) {
        const auto view = views.find(id);
        const auto companion = view == views.end() ? std::nullopt : view->second.companion;
        if (!applications.put({id, std::nullopt}, appearanceService(id, companion))) warnBackpressure();
    }
    void publishResults(std::size_t maximum) {
        if (publicationCursor == pendingPublication.size()) {
            pendingPublication = calculation.takeResults(maximum);
            publicationCursor = 0;
        }
        for (std::size_t checked = 0; checked < maximum && publicationCursor < pendingPublication.size(); ++checked) {
            auto& result = pendingPublication[publicationCursor];
            const auto view = views.find(result.id);
            if (view != views.end() && result.token == view->second.resultToken && view->second.desired &&
                !applications.put(result, appearanceService(result.id, view->second.companion))) {
                // The queue has not taken this result. Retry after draining
                // older requests, with eligibility and token checks repeated.
                warnBackpressure();
                break;
            }
            ++publicationCursor;
        }
    }
    void invalidate(bool discard) {
        ready = false;
        starting = false;
        ++generation;
        reportedActivityOutcomes.clear();
        applications.clear();
        pendingPublication.clear();
        publicationCursor = 0;
        playerSurvival = {};
        lastPlayerMeal = {};
        refreshPlayerSurvivalAfterReceipts = false;
        views.clear(); tracked.clear(); trackedCursor = highCursor = 0;
        companions.clear(); companionCursor = 0;
        if (discard) {
            calculation.clear(); inbox.clear(); loaded.reset(); loadedRecords.clear();
            sessionClock = {}; nutritionSelection = {}; corrupt = runtimeFault = false;
        }
    }
    void transition(ActorId id, View& view, ActorEligibility policy, double day) {
        const bool active = policy == ActorEligibility::active;
        const auto state = calculation.state(id);
        if (!state || state->active == active) { view.desired = active; return; }
        auto command = boundary(std::max(day, state->tailDay), id);
        command.kind = active ? CommandKind::resume : CommandKind::pause;
        bool admitted = calculation.setActive(id, active, command, delay());
        if (!admitted && !active) admitted = calculation.deferPause(id, command, delay());
        if (!admitted) {
            warnBackpressure();
            view.desired = state->active;
            return; // a refused resume has not changed eligibility or its clock
        }
        view.desired = active;
        view.movement.reset();
        view.force = true;
        // Invalidate results already taken from Deferred or queued for RaceMenu.
        view.resultToken = 0;
        if (policy == ActorEligibility::excluded) requestClear(id);
    }
    void pauseIneligiblePendingActor(ActorId id, View& view, RE::Actor* actor, double day) {
        // A raw receipt can prevent observation for an entire capture pass.
        // Do not infer movement across an interval whose endpoints were skipped.
        view.movement.reset();
        if (actor) observeRole(id, view, actor->IsPlayerTeammate());
        (void)observeOrigin(actor);
        const auto state = calculation.state(id);
        const auto policy = actor ? eligibility(actor, state.has_value(), *config) :
            unresolvedEligibility(config->settings, id, view.companion, state && state->active);
        if (policy == ActorEligibility::active) return;
        if (!actor) invalidateOrigins(id);
        // Earlier raw receipts keep their FIFO positions and timestamps. This
        // actor's now-ineligible origins cannot receive credit, so its durable
        // OFF cutoff need not wait for an unrelated actor's numerical pressure.
        // Resume and ordinary time advancement still wait behind the receipts.
        transition(id, view, policy, day);
    }
    bool canTrackNewActor(ActorId id) const {
        const auto count = views.size();
        return count < maxOrdinaryActors ||
            (count == maxOrdinaryActors && (id == playerID || views.contains(playerID)));
    }
    View* observeIdentity(RE::Actor* actor, double day) {
        if (!actor || !actor->GetActorBase()) return nullptr;
        const auto id = actor->GetFormID();
        const auto baseId = actor->GetActorBase()->GetFormID();
        const auto handle = actor->GetHandle().native_handle();
        const bool companion = actor->IsPlayerTeammate();
        auto state = calculation.state(id);
        auto found = views.find(id);
        if (state && state->baseId && state->baseId != baseId) {
            invalidateOrigins(id);
            // A different reference base cannot inherit the previous body state.
            calculation.removeActor(id);
            applications.remove(id);
            if (found != views.end()) {
                found->second = View{};
                found->second.baseId = baseId;
                found->second.handle = handle;
                requestClear(id);
            }
            state.reset();
            SKSE::log::warn("Retired changed actor incarnation {:08X}", id);
        } else if (state && found != views.end() && found->second.handle && found->second.handle != handle) {
            invalidateOrigins(id);
            // Engine weak handles are transient. Rebinding a stable saved reference
            // preserves physiology/events while invalidating old numerical jobs.
            if (!calculation.renewActor(id)) { warnBackpressure(); return nullptr; }
            found->second = View{};
        }
        if (!state) {
            if (!actor->Is3DLoaded() || eligibility(actor, false, *config) != ActorEligibility::active) return nullptr;
            if (found == views.end() && !canTrackNewActor(id)) { warnBackpressure(); return nullptr; }
            if (!calculation.addActor(id, initialState(day), true, baseId)) { warnBackpressure(); return nullptr; }
            calculation.setServiceClass(id, appearanceService(id, companion));
        }
        auto [it, inserted] = views.try_emplace(id);
        auto& view = it->second;
        if (inserted) tracked.push_back(id);
        view.handle = handle;
        view.baseId = baseId;
        observeRole(id, view, companion);
        const auto policy = eligibility(actor, true, *config);
        transition(id, view, policy, day);
        if (policy == ActorEligibility::excluded && actor->Is3DLoaded() && view.clearedRoot != actor->Get3D())
            requestClear(id);
        (void)observeOrigin(actor);
        return &view;
    }
    void clearExcluded(RE::Actor* actor) {
        if (!actor || !actor->GetActorBase() || !actor->Is3DLoaded() || !skee.available()) return;
        const auto id = actor->GetFormID();
        if (eligibility(actor, calculation.state(id).has_value(), *config) != ActorEligibility::excluded) return;
        auto found = views.find(id);
        if (found == views.end()) {
            if (!canTrackNewActor(id) || !skee.hasOwned(actor)) return;
            found = views.try_emplace(id).first;
            tracked.push_back(id);
        }
        auto& view = found->second;
        view.baseId = actor->GetActorBase()->GetFormID();
        view.handle = actor->GetHandle().native_handle();
        observeRole(id, view, actor->IsPlayerTeammate());
        if (view.clearedRoot != actor->Get3D()) requestClear(id);
    }
    void project(ActorId id, View& view, RE::Actor* actor, SurvivalSample sample) {
        const bool female = actor->GetActorBase()->GetSex() == RE::SEX::kFemale;
        const auto& name = female ? config->settings.femaleProfile : config->settings.maleProfile;
        const auto* root = actor->Get3D();
        const bool changedProfile = view.profile != name;
        if (changedProfile || view.root != root) view.force = true;
        view.root = root;
        const auto source = nutritionSource(config->settings.nutrition, sample);
        const bool nutrition = source == NutritionSource::standalone || source == NutritionSource::survival;
        if (!view.resultToken || changedProfile || view.projectionToken != configToken || view.projectedNutrition != nutrition) {
            // Aliasing shared_ptr keeps the immutable configuration alive; repeat
            // captures do not revalidate the same profile on the game thread.
            auto profile = std::shared_ptr<const Profile>(config, &config->profiles.at(name));
            // Prepare the name before admission so committing it cannot allocate.
            // A refusal leaves the old name and token available for the next capture.
            auto admittedName = name;
            const auto token = ++nextProjectionToken;
            if (calculation.requestProjection(id, std::move(profile), nutrition, token, delay())) {
                view.profile = std::move(admittedName);
                view.projectionToken = configToken; view.projectedNutrition = nutrition;
                view.resultToken = token;
            } else warnBackpressure();
        }
    }
    void observeMovementAvailability(ActorId id, RE::Actor* actor) {
        if (actor && actor->Is3DLoaded()) return;
        // Keep selected actors' physiological clocks, but never bridge a known
        // offscreen interval with their last loaded locomotion sample.
        if (const auto view = views.find(id); view != views.end()) view->second.movement.reset();
    }
    void capture(RE::Actor* actor, double day, Clock::time_point now, bool forced = false) {
        if (actor) observeMovementAvailability(actor->GetFormID(), actor);
        clearExcluded(actor);
        // Do not advance beyond receipts still waiting for this actor. They keep
        // their original scalar clock sample even across a save or a midnight.
        if (actor && inbox.pendingFor(actor->GetFormID())) {
            if (const auto view = views.find(actor->GetFormID()); view != views.end())
                pauseIneligiblePendingActor(view->first, view->second, actor, day);
            return;
        }
        (void)observeOrigin(actor);
        auto* view = observeIdentity(actor, day);
        if (!view || !view->desired || !usable(actor)) return;
        const auto id = actor->GetFormID();
        const double interval = id == playerID || view->companion.value_or(false) ? config->settings.tickSeconds :
            std::max(config->settings.tickSeconds, config->settings.scheduling.npcIntervalSeconds);
        const auto seconds = std::chrono::duration<double>(now - view->observed).count();
        if (!forced && view->observed != Clock::time_point{} && seconds < interval) return;
        auto command = boundary(day, id);
        const auto position = actor->GetPosition();
        const auto* cell = actor->GetParentCell();
        // ActorState sits at different offsets across supported runtimes.
        const auto* actorState = actor->AsActorState();
        const auto cellId = cell ? cell->GetFormID() : 0;
        const MovementFrame frame{{position.x, position.y, position.z}, cellId, motionEpoch,
            actor->IsOnMount(), actorState->IsSwimming(), actorState->IsSprinting(),
            actor->IsSneaking(), actor->IsRunning(),
            actor->IsMoving(), actor->IsInMidair() || actor->IsInKillMove()};
        view->observed = now;
        const auto admitted = captureMovement(calculation, view->movement, id, frame, seconds, interval,
            config->settings, command, delay());
        if (admitted != MovementAdmission::retained) {
            if (admitted == MovementAdmission::movementRefused) ++refusedMovement;
            warnBackpressure();
            return;
        }
        project(id, *view, actor, command.sample);
    }
    struct ProjectionRequest { ActorId id{}; RE::Actor* actor{}; SurvivalSample sample; };
    bool prepareActivity(RE::Actor* actor, std::string_view name, double units, double day,
        std::array<ActorCommand, 2>& commands, std::array<ProjectionRequest, 2>& projections, std::size_t& count) {
        if (!usable(actor) || eligibility(actor, false, *config) != ActorEligibility::active) return true;
        const auto it = config->settings.activities.find(name);
        if (it == config->settings.activities.end()) return true;
        auto* view = observeIdentity(actor, day);
        if (!view || !view->desired) return false; // bounded registration/resume backpressure
        const auto id = actor->GetFormID();
        auto command = boundary(day, id);
        command.kind = CommandKind::activity; command.units = units; command.activity = it->second;
        projections[count] = {id, actor, command.sample};
        commands[count++] = {id, std::move(command)};
        return true;
    }
    void refreshPlayerSurvival(double day) {
        if (!refreshPlayerSurvivalAfterReceipts || inbox.pendingFor(playerID)) return;
        const auto state = calculation.state(playerID);
        if (!state || !state->active) {
            refreshPlayerSurvivalAfterReceipts = false;
            return;
        }
        const auto sample = survivalSample();
        if (!calculation.enqueue(playerID, boundary(day, playerID, sample), delay())) {
            warnBackpressure();
            return;
        }
        playerSurvival = sample;
        refreshPlayerSurvivalAfterReceipts = false;
    }
    void drainObservations(std::size_t maximum, double budget, double day) {
        refreshPlayerSurvival(day);
        const auto started = milliseconds();
        for (std::size_t i = 0; i < maximum && !inbox.empty() && milliseconds()-started < budget; ++i) {
            // One receipt can address at most two participants. Fixed stack
            // storage avoids two temporary heap buffers in the game-task pump.
            std::array<ProjectionRequest, 2> projections;
            std::size_t count{};
            const bool consumed = inbox.consumeFront([&](const Observation& receipt) {
                const auto capturedDay = receipt.day < 0 ? day : std::min(day, receipt.day);
                std::array<ActorCommand, 2> commands;
                std::optional<DeferredCommand> currentSurvival;
                if (receipt.kind == ObservationKind::hit) {
                    if (receipt.target && receipt.target != receipt.actor && receipt.blocked &&
                        acceptOrigin(receipt.targetOrigin, RE::TESForm::LookupByID<RE::Actor>(receipt.target)) &&
                        !prepareActivity(RE::TESForm::LookupByID<RE::Actor>(receipt.target), "block", 1, capturedDay,
                            commands, projections, count)) return false;
                    if (receipt.actor && receipt.target != receipt.actor &&
                        acceptOrigin(receipt.actorOrigin, RE::TESForm::LookupByID<RE::Actor>(receipt.actor))) {
                        const auto* weapon = RE::TESForm::LookupByID<RE::TESObjectWEAP>(receipt.source);
                        const auto name = combatActivity(weapon && weapon->IsRanged(), weapon && weapon->IsMelee(),
                            receipt.source == 0, receipt.power, receipt.bash);
                        if (!name.empty() && !prepareActivity(RE::TESForm::LookupByID<RE::Actor>(receipt.actor), name,
                            1, capturedDay, commands, projections, count)) return false;
                    }
                } else if (receipt.kind == ObservationKind::activity) {
                    // Explicit integrations report completed actions, including a
                    // craft in a paused menu. They never synthesize movement time.
                    if (acceptOrigin(receipt.actorOrigin, RE::TESForm::LookupByID<RE::Actor>(receipt.actor)) &&
                        !prepareActivity(RE::TESForm::LookupByID<RE::Actor>(receipt.actor), receipt.activity,
                        receipt.units, capturedDay, commands, projections, count)) return false;
                } else {
                    auto* actor = RE::TESForm::LookupByID<RE::Actor>(receipt.actor);
                    const auto* food = RE::TESForm::LookupByID<RE::AlchemyItem>(receipt.source);
                    if (!acceptOrigin(receipt.actorOrigin, actor) || !usable(actor) || eligibility(actor, false, *config) != ActorEligibility::active ||
                        !food || !food->IsFood()) return true;
                    auto* view = observeIdentity(actor, capturedDay);
                    if (!view || !view->desired) return false;
                    if (receipt.actor == playerID)
                        currentSurvival = boundary(day, playerID, survivalSample());
                    auto command = currentSurvival ? *currentSurvival : boundary(capturedDay, receipt.actor, SurvivalSample{});
                    command.day = capturedDay;
                    if (!inbox.prepareFood(command))
                        throw std::logic_error("Invalid food observation");
                    projections[count] = {receipt.actor, actor, command.sample};
                    commands[count++] = {receipt.actor, std::move(command)};
                }
                const bool refreshInBatch = currentSurvival &&
                    inbox.canRefreshFoodSurvival(commands.front().command, *currentSurvival);
                auto commandCount = count;
                if (refreshInBatch) commands[commandCount++] = {playerID, *currentSurvival};
                // Keep the two sides of a hit, or a meal and its provider
                // refresh, together when the numerical queue is full.
                if (!calculation.enqueueBatch(std::span{commands}.first(commandCount), delay())) {
                    warnBackpressure();
                    return false;
                }
                if (currentSurvival) {
                    const auto& admitted = commands.front().command;
                    lastPlayerMeal = {lastPlayerMeal.count + 1, receipt.source, admitted.day, admitted.sample};
                    playerSurvival = currentSurvival->sample;
                    projections.front().sample = playerSurvival;
                    if (refreshInBatch) refreshPlayerSurvivalAfterReceipts = false;
                    else if (admitted.sample != playerSurvival) refreshPlayerSurvivalAfterReceipts = true;
                }
                return true;
            });
            if (!consumed) break; // retain original FIFO head, timestamp and participants
            // Numerical admission has committed and the receipt is acknowledged.
            // Projection allocation failure must not replay physiological actions.
            for (const auto& request : std::span{projections}.first(count))
                project(request.id, views.at(request.id), request.actor, request.sample);
        }
        refreshPlayerSurvival(day);
    }
    ApplyDisposition apply(const ApplyRequest& request) {
        auto* actor = RE::TESForm::LookupByID<RE::Actor>(request.id);
        if (!actor || !actor->Is3DLoaded()) return ApplyDisposition::defer;
        const auto it = views.find(request.id);
        if (it == views.end()) return ApplyDisposition::discard;
        auto& view = it->second;
        if (!actor->GetActorBase() || (view.baseId && actor->GetActorBase()->GetFormID() != view.baseId) ||
            (view.handle && actor->GetHandle().native_handle() != view.handle)) return ApplyDisposition::discard;
        if (!view.handle) { view.handle = actor->GetHandle().native_handle(); view.baseId = actor->GetActorBase()->GetFormID(); }
        const auto state = calculation.state(request.id);
        const auto policy = eligibility(actor, state.has_value(), *config);
        const bool wanted = policy == ActorEligibility::active;
        if (!request.result) {
            if (policy != ActorEligibility::excluded) return ApplyDisposition::discard;
            skee.clear(actor);
            view.clearedRoot = actor->Get3D();
            view.force = true;
            return ApplyDisposition::applied;
        }
        const auto& result = *request.result;
        if (!wanted || !state || !state->active || result.token != view.resultToken ||
            state->incarnation != result.incarnation || !result.profile) return ApplyDisposition::discard;
        const auto& currentProfile = actor->GetActorBase()->GetSex() == RE::SEX::kFemale ?
            config->settings.femaleProfile : config->settings.maleProfile;
        if (result.profile->id != currentProfile) return ApplyDisposition::discard;
        if (Clock::now() - view.applied < std::chrono::duration<double>(config->settings.morphIntervalSeconds))
            return ApplyDisposition::defer;
        const bool reset = view.force || view.root != actor->Get3D() || view.profile != currentProfile;
        skee.apply(actor, result.morphs, config->settings.morphEpsilon, reset);
        view.applied = Clock::now(); view.appliedRevision = result.revision;
        view.force = false; view.root = actor->Get3D(); view.profile = currentProfile;
        view.clearedRoot = nullptr;
        return ApplyDisposition::applied;
    }
    void startSession() {
        if (const auto mode = nutritionSelection.overrideMode(); mode && *mode != config->settings.nutrition.mode) {
            try {
                auto resolved = std::make_shared<Configuration>(*config);
                resolved->settings.nutrition.mode = *mode;
                config = std::move(resolved);
            } catch (const std::bad_alloc&) {
                return; // Retry startup before accepting observations under any mode.
            }
        }
        starting = false;
        auto checkpointDay = sessionClock.day();
        if (loaded) {
            for (const auto& actor : loaded->actors) {
                const auto tailDay = actor.pending.empty() ? actor.state.day : actor.pending.back().day;
                checkpointDay = std::max(checkpointDay, tailDay);
                if (actor.pendingPause) checkpointDay = std::max(checkpointDay, actor.pendingPause->day);
            }
            auto restored = sessionClock;
            if (!restored.restoreCheckpointDay(checkpointDay)) {
                corrupt = true;
                SKSE::log::error("Co-save is newer than game save; session disabled"); return;
            }
        }
        for (const auto& receipt : inbox.snapshot()) checkpointDay = std::max(checkpointDay, receipt.day);
        // Align against the original loaded calendar once. A tolerated actor
        // tail must not extend the allowable skew for a later raw receipt.
        if (!sessionClock.restoreCheckpointDay(checkpointDay)) {
            corrupt = runtimeFault = true;
            SKSE::log::error("Pending observation is newer than game save; session disabled"); return;
        }
        if (loaded) {
            if (!calculation.restore(*loaded)) { corrupt = true; return; }
            for (const auto& actor : loaded->actors) {
                auto& view = views[actor.id];
                view.baseId = actor.baseId; view.desired = actor.admissionActive;
                if (actor.id == playerID) calculation.setServiceClass(actor.id, ServiceClass::player);
                tracked.push_back(actor.id);
            }
            loaded.reset();
            const auto mode = config->settings.nutrition.mode;
            refreshPlayerSurvivalAfterReceipts = inbox.pendingFor(playerID) != 0 &&
                (mode == NutritionMode::survival || mode == NutritionMode::automatic);
        }
        wasPaused = false;
        lastCapture = Clock::time_point{};
        lastApplication = Clock::now();
        ready = true;
        SKSE::log::info("Deferred simulation ready: {} saved actors; player={}, companions={}, otherNPCs={}",
            tracked.size(), config->settings.actors.player,
            config->settings.actors.companions, config->settings.actors.otherNPCs);
    }
    // Called with mutex held by the existing configuration owner.
    bool replaceConfiguration(std::shared_ptr<const Configuration> candidate) {
        const auto day = ready ? sessionClock.observe(gameDay()).value_or(-1) : -1;
        if (ready && day < 0) return false;
        if (config && ready && day >= 0) {
            drainObservations(ObservationInbox::capacity, std::numeric_limits<double>::infinity(), day);
            if (!inbox.empty()) {
                SKSE::log::warn("Configuration reload deferred: earlier receipts still await numerical admission");
                return false;
            }
            // Ordered old-config barriers: accepted actions retain their own rules.
            for (const auto id : tracked) {
                const auto state = calculation.state(id);
                if (state && state->active && !calculation.enqueue(id, boundary(day, id), delay())) {
                    warnBackpressure();
                    SKSE::log::warn("Configuration reload deferred: admission queue full"); return false;
                }
            }
            std::vector<SelectionChange> changes;
            for (const auto id : tracked) {
                const auto state = calculation.state(id);
                if (!state) continue;
                auto* actor = RE::TESForm::LookupByID<RE::Actor>(id);
                auto& view = views.at(id);
                if (actor) observeRole(id, view, actor->IsPlayerTeammate());
                const auto policy = actor ? eligibility(actor, true, *candidate) :
                    unresolvedEligibility(candidate->settings, id, view.companion, state->active);
                changes.push_back({id, policy == ActorEligibility::active, boundary(day, id)});
            }
            if (!calculation.setActiveBatch(changes, delay())) {
                warnBackpressure();
                SKSE::log::warn("Configuration selection barrier refused; old settings retained"); return false;
            }
        }
        config = std::move(candidate);
        ++configToken;
        for (auto& [id, view] : views) {
            view.receiptOrigin = {}; // New configuration needs a safe collection witness.
            view.force = true; view.movement.reset(); view.resultToken = 0;
            if (const auto state = calculation.state(id)) view.desired = state->active;
            if (!view.desired) requestClear(id);
        }
        return true;
    }
    void tick(std::uint64_t epoch, Clock::time_point queued) {
        std::scoped_lock lock(mutex);
        if (generation != epoch || (!ready && !starting) || !config) return;
        const auto now = Clock::now();
        if (starting && (paused() || !RE::PlayerCharacter::GetSingleton() ||
            !RE::PlayerCharacter::GetSingleton()->Is3DLoaded())) return;
        const auto raw = gameDay();
        const auto previousOffset = sessionClock.offset();
        const auto sample = sessionClock.observe(raw);
        if (!sample) return;
        if (previousOffset != sessionClock.offset()) {
            ++motionEpoch;
            SKSE::log::info("Rebased game calendar at {} on simulation day {}", raw, *sample);
        }
        if (starting) startSession();
        if (!ready) return;
        const auto day = sessionClock.day();
        const auto& scheduling = config->settings.scheduling;
        const bool isPaused = paused();
        drainObservations(scheduling.captureActorsPerTick, scheduling.captureBudgetMilliseconds, day);
        if (isPaused) { if (!wasPaused) ++motionEpoch; wasPaused = true; return; }
        wasPaused = false;
        if (now - lastCapture >= std::chrono::duration<double>(config->settings.tickSeconds)) {
            lastCapture = now;
            auto* player = RE::PlayerCharacter::GetSingleton();
            if (!player) observeMovementAvailability(playerID, nullptr);
            capture(player, day, now);
            double started = milliseconds();
            const auto passBudget = scheduling.captureBudgetMilliseconds / 3.0;
            const auto companionChecks = std::min(scheduling.captureActorsPerTick, companions.size());
            for (std::size_t i = 0; i < companionChecks && !companions.empty() && milliseconds()-started < passBudget; ++i) {
                auto next = companions.upper_bound(companionCursor);
                if (next == companions.end()) next = companions.begin();
                const auto id = *next; companionCursor = id;
                auto* actor = RE::TESForm::LookupByID<RE::Actor>(id);
                observeMovementAvailability(id, actor);
                if (actor) {
                    observeRole(id, views.at(id), actor->IsPlayerTeammate());
                    if (actor->Is3DLoaded()) capture(actor, day, now);
                }
            }
            started = milliseconds();
            // Reconcile known actors too: dismissed companions and unloaded clears
            // must not depend on remaining in the engine's high-process list.
            const auto checks = std::min(scheduling.captureActorsPerTick, tracked.size());
            for (std::size_t i = 0; i < checks && !tracked.empty() &&
                milliseconds()-started < passBudget; ++i) {
                const auto index = trackedCursor++ % tracked.size();
                const auto id = tracked[index];
                if (id == playerID) continue;
                auto* actor = RE::TESForm::LookupByID<RE::Actor>(id);
                auto& view = views.at(id);
                observeMovementAvailability(id, actor);
                if (inbox.pendingFor(id)) {
                    pauseIneligiblePendingActor(id, view, actor, day);
                    continue;
                }
                if (actor && actor->IsDeleted()) {
                    calculation.removeActor(id); applications.remove(id); views.erase(id); companions.erase(id);
                    tracked[index] = tracked.back(); tracked.pop_back(); continue;
                }
                const auto state = calculation.state(id);
                if (actor && !state && !selectedActor(actor) &&
                    view.clearedRoot && view.clearedRoot == actor->Get3D()) {
                    applications.remove(id); views.erase(id); companions.erase(id);
                    tracked[index] = tracked.back(); tracked.pop_back(); continue;
                }
                if (actor) observeRole(id, view, actor->IsPlayerTeammate());
                const auto policy = actor ? eligibility(actor, state.has_value(), *config) :
                    unresolvedEligibility(config->settings, id, view.companion, state && state->active);
                transition(id, view, policy, day);
                if (actor && actor->Is3DLoaded()) capture(actor, day, now);
            }
            {
                // Independent discovery budget: a large known registry cannot
                // consume every slot and permanently starve new high actors.
                started = milliseconds();
                if (auto* lists = RE::ProcessLists::GetSingleton()) {
                    const auto count = lists->highActorHandles.size();
                    for (std::size_t i = 0; i < scheduling.captureActorsPerTick && i < count &&
                        milliseconds()-started < passBudget; ++i) {
                        highCursor %= count;
                        const auto actor = lists->highActorHandles[static_cast<std::uint32_t>(highCursor++)].get();
                        if (actor && actor->GetFormID() != playerID) capture(actor.get(), day, now);
                    }
                }
            }
        }
        publishResults(scheduling.captureActorsPerTick);
        if (!skee.available()) return;
        // Dispatch latency is only a load hint. Postpone optional model refreshes
        // after a delayed game task, but allow progress after at most 10 seconds.
        if (now - queued > std::chrono::milliseconds(50) && now - lastApplication < std::chrono::seconds(10)) return;
        const auto drained = applications.drain(scheduling.maxApplyPerTick, scheduling.captureActorsPerTick,
            scheduling.applyBudgetMilliseconds, milliseconds, [this](const auto& r) { return apply(r); });
        if (drained.applied) lastApplication = Clock::now();
    }
};

Runtime::Runtime() : impl_(std::make_unique<Impl>()) {}
Runtime::~Runtime() = default;
Runtime& Runtime::get() { static auto* runtime = new Runtime; return *runtime; }
bool Runtime::configure() {
    try {
        auto candidate = std::make_shared<const Configuration>(loadConfiguration(configPath));
        std::scoped_lock lock(impl_->mutex);
        if (!impl_->replaceConfiguration(candidate)) return false;
        impl_->fileConfig = std::move(candidate);
        impl_->nutritionSelection.useFile();
        return true;
    } catch (const std::exception& e) {
        SKSE::log::error("Configuration rejected; previous retained: {}", e.what()); return false;
    }
}
void Runtime::connect() {
    std::scoped_lock lock(impl_->mutex);
    SKSE::log::info("RaceMenu BodyMorph v4/v5 {}", impl_->skee.connect() ? "connected" : "unavailable");
}
void Runtime::startTimer() {
    if (impl_->timerStarted.exchange(true)) return;
    RE::ScriptEventSourceHolder::GetSingleton()->AddEventSink<RE::TESHitEvent>(this);
    RE::ScriptEventSourceHolder::GetSingleton()->AddEventSink<RE::TESEquipEvent>(this);
    RE::ScriptEventSourceHolder::GetSingleton()->AddEventSink<RE::TESSwitchRaceCompleteEvent>(this);
    impl_->timer = std::jthread([this](std::stop_token stop) {
        while (!stop.stop_requested()) {
            std::this_thread::sleep_for(std::chrono::milliseconds(200));
            if ((!impl_->ready && !impl_->starting) || impl_->pending.exchange(true)) continue;
            const auto epoch = impl_->generation.load();
            const auto queued = Clock::now();
            SKSE::GetTaskInterface()->AddTask([this, epoch, queued] {
                impl_->pending = false;
                if (epoch == impl_->generation) impl_->tick(epoch, queued);
            });
        }
    });
}
void Runtime::suspend() { std::scoped_lock lock(impl_->mutex); impl_->invalidate(true); }
void Runtime::revert() { suspend(); }
void Runtime::beginSession(bool fresh) {
    std::scoped_lock lock(impl_->mutex);
    impl_->invalidate(fresh);
    if (fresh) impl_->nutritionSelection.useFile();
    // The first safe startup applies the staged override before the queue runs.
    impl_->config = impl_->fileConfig;
    impl_->starting = !impl_->corrupt;
}
void Runtime::save(SKSE::SerializationInterface* serial) {
    std::scoped_lock lock(impl_->mutex);
    try {
        if (impl_->corrupt && !impl_->runtimeFault) {
            for (const auto& record : impl_->loadedRecords)
                if (serial->OpenRecord(record.type, record.version) && !record.bytes.empty())
                    serial->WriteRecordData(record.bytes.data(), static_cast<std::uint32_t>(record.bytes.size()));
            serial->OpenRecord(invalidRecord, 1); return;
        }
        if (impl_->ready) impl_->sessionClock.observe(gameDay());
        const auto bytes = encodeDeferred(impl_->loaded ? *impl_->loaded : impl_->calculation.snapshot());
        bool failed = !serial->OpenRecord(actorRecord, 1) ||
            !serial->WriteRecordData(bytes.data(), static_cast<std::uint32_t>(bytes.size()));
        if (failed)
            SKSE::log::error("Could not write deferred actor co-save");
        if (!impl_->inbox.stampUnassigned(impl_->sessionClock.day())) throw std::runtime_error("Invalid observation clock at save");
        const auto receipts = impl_->inbox.snapshot();
        const auto inboxBytes = encodeObservations(receipts);
        if (!serial->OpenRecord(inboxRecord, observationSchemaVersion) ||
            !serial->WriteRecordData(inboxBytes.data(), static_cast<std::uint32_t>(inboxBytes.size()))) {
            failed = true;
            SKSE::log::error("Could not write pending observations");
        }
        const auto offset = impl_->sessionClock.offset();
        if (offset > 0 && (!serial->OpenRecord(clockRecord, 1) || !serial->WriteRecordData(&offset, sizeof(offset))))
            failed = true;
        if (const auto value = impl_->nutritionSelection.recordValue(); value &&
            (!serial->OpenRecord(nutritionModeRecordId, nutritionModeRecordVersion) ||
             !serial->WriteRecordData(&*value, sizeof(*value)))) failed = true;
        if (impl_->runtimeFault || failed) serial->OpenRecord(invalidRecord, 1);
    } catch (const std::exception& e) {
        serial->OpenRecord(invalidRecord, 1);
        SKSE::log::error("Co-save rejected: {}", e.what());
    }
}
void Runtime::load(SKSE::SerializationInterface* serial) {
    std::scoped_lock lock(impl_->mutex);
    impl_->invalidate(true);
    std::uint32_t type{}, version{}, length{};
    bool seen = false, seenInbox = false, seenClock = false, requiresInbox = false;
    std::size_t retained{};
    DeferredCheckpoint candidate;
    NutritionSelection nutritionSelection;
    std::vector<Observation> receipts;
    while (serial->GetNextRecordInfo(type, version, length)) {
        if (type == invalidRecord) { impl_->corrupt = true; continue; }
        if (type != actorRecord && type != legacyRecord && type != inboxRecord && type != clockRecord &&
            type != nutritionModeRecordId) continue;
        if (length > maximumRecord || retained + length > maximumRecord + 1024*1024) { impl_->corrupt = true; continue; }
        std::vector<std::uint8_t> bytes(length);
        const bool read = serial->ReadRecordData(bytes.data(), length) == length;
        if (read) { impl_->loadedRecords.push_back({type, version, bytes}); retained += length; }
        if (type == nutritionModeRecordId) {
            if (!nutritionSelection.needsLegacyRestore() || !read || !nutritionSelection.restore(version, bytes))
                impl_->corrupt = true;
            continue;
        }
        if (type == clockRecord) {
            double offset{};
            if (seenClock || !read || version != 1 || bytes.size() != sizeof(offset)) impl_->corrupt = true;
            else {
                std::memcpy(&offset, bytes.data(), sizeof(offset));
                if (!impl_->sessionClock.restoreOffset(offset)) impl_->corrupt = true;
            }
            seenClock = true; continue;
        }
        if (type == inboxRecord) {
            if (seenInbox || !read || version == 0 || !decodeObservations(bytes, receipts, version)) impl_->corrupt = true;
            seenInbox = true; continue;
        }
        if (seen || !read) { impl_->corrupt = true; continue; }
        seen = true;
        if (type == actorRecord) {
            if (version != 1 || !decodeDeferred(bytes, candidate)) impl_->corrupt = true;
            else requiresInbox = bytes.size() > 8 && bytes[4] == 2;
        } else {
            State state;
            if ((version != 1 && version != 2) || (version == 1 && length != 176) ||
                (version == 2 && length != 192) || !decode(bytes, state)) impl_->corrupt = true;
            else { ActorCheckpoint actor; actor.id = playerID; actor.state = state; candidate.actors.push_back(actor); }
        }
    }
    if (((seenInbox || seenClock || !nutritionSelection.needsLegacyRestore()) && !seen) ||
        (requiresInbox && !seenInbox)) impl_->corrupt = true;
    if (impl_->corrupt) { SKSE::log::error("Invalid/duplicate/incomplete/unsupported co-save; simulation disabled"); return; }
    DeferredCheckpoint remapped;
    std::unordered_set<ActorId> identities;
    for (auto actor : candidate.actors) {
        RE::FormID id{}, baseId{};
        if (!serial->ResolveFormID(actor.id, id) ||
            (actor.baseId && !serial->ResolveFormID(actor.baseId, baseId))) continue;
        if (!id || !identities.insert(id).second) { impl_->corrupt = true; return; }
        actor.id = id; actor.baseId = baseId;
        remapped.actors.push_back(std::move(actor));
    }
    impl_->loaded = std::move(remapped);
    std::vector<Observation> remappedReceipts;
    for (auto receipt : receipts) {
        auto remap = [serial](std::uint32_t& id) { RE::FormID next{}; if (!id) return true;
            if (!serial->ResolveFormID(id, next)) return false; id = next; return id != 0; };
        if (remap(receipt.actor) && remap(receipt.target) && remap(receipt.source)) {
            remapOrigin(receipt.actorOrigin, remap); remapOrigin(receipt.targetOrigin, remap);
            remappedReceipts.push_back(std::move(receipt));
        }
    }
    const auto unknown = std::count_if(remappedReceipts.begin(), remappedReceipts.end(), [](const auto& receipt) {
        return receipt.actorOrigin.state == OriginState::unknown && receipt.targetOrigin.state == OriginState::unknown;
    });
    if (unknown) SKSE::log::warn("Restored {} raw receipts without observed form provenance; unknown participants cannot receive credit", unknown);
    if (!impl_->inbox.restore(remappedReceipts)) impl_->corrupt = true;
    else impl_->nutritionSelection = nutritionSelection;
}
bool Runtime::submit(std::string name, double units, RE::FormID actor) {
    const auto epoch = impl_->generation.load();
    std::scoped_lock lock(impl_->mutex);
    const auto report = [&](std::string_view outcome, bool accepted, std::string_view configured = {}) {
        if (impl_->reportedActivityOutcomes.insert(outcome).second)
            SKSE::log::info("Papyrus activity {}: actor={:08X}, name='{}', units={}, configured='{}'",
                outcome, actor, std::string_view(name).substr(0, 128), units, configured);
        return accepted;
    };
    if (!impl_->ready || !impl_->config || epoch != impl_->generation) return report("session unavailable", false);
    if (!actor) return report("missing actor", false);
    if (!std::isfinite(units) || units <= 0 || units > 10000) return report("invalid units", false);
    const auto& settings = impl_->config->settings;
    if (!settings.enabled || (actor == playerID ? !settings.actors.player : !settings.actors.companions && !settings.actors.otherNPCs))
        return report("disabled scope", false);
    const auto configured = papyrusActivityName(settings, name);
    if (configured.empty()) return report("unknown or ambiguous name", false);
    Observation receipt;
    receipt.kind = ObservationKind::activity; receipt.actor = actor;
    receipt.activity = configured; receipt.units = units; receipt.day = impl_->sessionClock.day();
    if (!impl_->stampOrigins(receipt)) return report("unavailable observed human origin", false, configured);
    if (impl_->inbox.push(std::move(receipt)))
        return report(name == configured ? "accepted" : "accepted after case folding", true, configured);
    if (impl_->inbox.size() < ObservationInbox::capacity) return report("invalid receipt", false, configured);
    impl_->warnBackpressure();
    return report("inbox full", false, configured);
}
float Runtime::condition(std::int32_t index, RE::FormID actor) {
    const auto state = impl_->calculation.state(actor);
    return state && index >= 0 && static_cast<std::size_t>(index) < regionCount ?
        static_cast<float>(state->state.regions[static_cast<std::size_t>(index)].condition) : 0;
}
float Runtime::nutritionReserve(RE::FormID actor) {
    const auto state = impl_->calculation.state(actor);
    return state ? static_cast<float>(state->state.nutrition.reserve) : 0;
}
std::string Runtime::nutritionStatus(RE::FormID actor) {
    std::scoped_lock lock(impl_->mutex);
    if (!actor || !impl_->config || !impl_->config->settings.enabled) return "off";
    if (actor != playerID) {
        const auto state = impl_->calculation.state(actor);
        if (!state || !state->active) return "off";
    }
    const auto found = impl_->views.find(actor);
    const auto companion = found == impl_->views.end() ? std::nullopt : found->second.companion;
    if (unresolvedEligibility(impl_->config->settings, actor, companion, true) != ActorEligibility::active) return "off";
    return std::string(nutritionSourceName(nutritionSource(impl_->config->settings.nutrition,
        actor == playerID ? impl_->playerSurvival : SurvivalSample{})));
}
std::int32_t Runtime::nutritionMode() const {
    std::scoped_lock lock(impl_->mutex);
    return impl_->config ? static_cast<std::int32_t>(impl_->config->settings.nutrition.mode) : -1;
}
bool Runtime::queueNutritionMode(std::int32_t choice, bool legacyRestore) {
    const auto selected = selectedNutritionMode(choice);
    auto* tasks = SKSE::GetTaskInterface();
    if (!selected || !tasks) return false;
    const auto epoch = impl_->generation.load();
    try {
        tasks->AddTask([this, epoch, mode = *selected, legacyRestore] {
            std::scoped_lock lock(impl_->mutex);
            if (epoch != impl_->generation || !impl_->config) return;
            if (legacyRestore && (!impl_->nutritionSelection.needsLegacyRestore() ||
                (!impl_->ready && !impl_->starting))) return;
            if (impl_->config->settings.nutrition.mode == mode) {
                impl_->nutritionSelection.choose(mode);
                return;
            }
            try {
                auto candidate = std::make_shared<Configuration>(*impl_->config);
                candidate->settings.nutrition.mode = mode;
                if (impl_->replaceConfiguration(std::move(candidate)))
                    impl_->nutritionSelection.choose(mode);
                else
                    SKSE::log::warn("Nutrition mode request was not applied; current configuration retained");
            } catch (const std::exception& e) {
                SKSE::log::error("Nutrition mode rejected; current configuration retained: {}", e.what());
            }
        });
        return true;
    } catch (...) { return false; }
}
bool Runtime::hasState(RE::FormID actor) const { return actor && impl_->calculation.state(actor).has_value(); }
bool Runtime::isReady() const { std::scoped_lock lock(impl_->mutex); return impl_->ready && impl_->skee.available(); }
bool Runtime::copyReadback(RE::FormID actor, ReadbackV1& output) const {
    const std::unique_lock lock(impl_->mutex, std::try_to_lock);
    if (!lock.owns_lock() || !actor || !impl_->ready || !impl_->config) return false;

    ReadbackV1 result{};
    result.actor = actor;
    result.session = impl_->generation.load();
    result.nutritionMode = static_cast<std::uint32_t>(impl_->config->settings.nutrition.mode);
    if (impl_->skee.available()) result.flags |= ReadbackV1::ready;
    result.pendingReceipts = static_cast<std::uint32_t>(impl_->inbox.pendingFor(actor));
    if (const auto cached = impl_->calculation.state(actor)) {
        result.flags |= ReadbackV1::hasState;
        result.base = cached->baseId;
        result.incarnation = cached->incarnation;
        result.revision = cached->revision;
        result.pendingCommands = static_cast<std::uint32_t>(cached->pending);
        result.day = cached->state.day;
        result.reserve = cached->state.nutrition.reserve;
        result.nutritionDay = cached->state.nutrition.day;
        static_assert(regionCount == std::size(result.conditions));
        for (std::size_t i = 0; i < regionCount; ++i) result.conditions[i] = cached->state.regions[i].condition;
        if (cached->active) {
            result.flags |= ReadbackV1::admissionActive;
            result.nutritionSource = static_cast<std::uint32_t>(nutritionSource(impl_->config->settings.nutrition,
                actor == playerID ? impl_->playerSurvival : SurvivalSample{}));
        }
    }
    if (actor == playerID && impl_->lastPlayerMeal.count) {
        const auto& meal = impl_->lastPlayerMeal;
        result.admittedPlayerMeals = meal.count;
        result.foodForm = meal.source;
        result.foodDay = meal.day;
        result.foodHunger = meal.sample.hunger;
        result.foodThreshold = meal.sample.wellFedThreshold;
        if (meal.sample.available) result.foodFlags |= ReadbackV1::foodAvailable;
        if (meal.sample.enabled) result.foodFlags |= ReadbackV1::foodEnabled;
        if (meal.sample.modeKnown) result.foodFlags |= ReadbackV1::foodModeKnown;
    }
    output = result;
    return true;
}
void Runtime::queueReload() {
    const auto epoch = impl_->generation.load();
    SKSE::GetTaskInterface()->AddTask([this, epoch] { if (epoch == impl_->generation) configure(); });
}
RE::BSEventNotifyControl Runtime::ProcessEvent(const RE::TESHitEvent* event, RE::BSTEventSource<RE::TESHitEvent>*) {
    const auto epoch = impl_->generation.load();
    if (!event || !impl_->ready) return RE::BSEventNotifyControl::kContinue;
    // Event sources provide no game timestamp. Copy scalar receipts only; use
    // the last safe clock/pause sample. A later paused pump cannot erase a hit
    // already waiting on numerical backpressure.
    Observation receipt;
    receipt.actor = event->cause ? event->cause->GetFormID() : 0;
    receipt.target = event->target ? event->target->GetFormID() : 0;
    receipt.source = event->source;
    receipt.blocked = event->flags.all(RE::TESHitEvent::Flag::kHitBlocked);
    receipt.power = event->flags.all(RE::TESHitEvent::Flag::kPowerAttack);
    receipt.bash = event->flags.all(RE::TESHitEvent::Flag::kBashAttack);
    std::scoped_lock lock(impl_->mutex);
    if (!impl_->ready || epoch != impl_->generation || !impl_->config || !impl_->config->settings.enabled || impl_->wasPaused)
        return RE::BSEventNotifyControl::kContinue;
    const auto& scope = impl_->config->settings.actors;
    if (!scope.otherNPCs && !scope.companions &&
        (!scope.player || (receipt.actor != playerID && receipt.target != playerID))) return RE::BSEventNotifyControl::kContinue;
    receipt.day = impl_->sessionClock.day();
    if (!impl_->stampOrigins(receipt)) return RE::BSEventNotifyControl::kContinue;
    if (!impl_->inbox.push(std::move(receipt))) impl_->warnBackpressure();
    return RE::BSEventNotifyControl::kContinue;
}
RE::BSEventNotifyControl Runtime::ProcessEvent(const RE::TESEquipEvent* event, RE::BSTEventSource<RE::TESEquipEvent>*) {
    const auto epoch = impl_->generation.load();
    if (!event || !event->equipped || !event->actor || !impl_->ready) return RE::BSEventNotifyControl::kContinue;
    Observation receipt;
    receipt.kind = ObservationKind::food; receipt.actor = event->actor->GetFormID(); receipt.source = event->baseObject;
    std::scoped_lock lock(impl_->mutex);
    if (!impl_->ready || epoch != impl_->generation || !impl_->config || !impl_->config->settings.enabled ||
        impl_->config->settings.nutrition.mode == NutritionMode::off) return RE::BSEventNotifyControl::kContinue;
    const auto& scope = impl_->config->settings.actors;
    if (receipt.actor == playerID ? !scope.player : !scope.otherNPCs && !scope.companions) return RE::BSEventNotifyControl::kContinue;
    receipt.day = impl_->sessionClock.day();
    receipt.foodRules = impl_->config->settings.nutrition;
    if (!impl_->stampOrigins(receipt)) return RE::BSEventNotifyControl::kContinue;
    if (!impl_->inbox.push(std::move(receipt))) impl_->warnBackpressure();
    return RE::BSEventNotifyControl::kContinue;
}
RE::BSEventNotifyControl Runtime::ProcessEvent(const RE::TESSwitchRaceCompleteEvent* event,
    RE::BSTEventSource<RE::TESSwitchRaceCompleteEvent>*) {
    const auto epoch = impl_->generation.load();
    if (!event || !event->subject) return RE::BSEventNotifyControl::kContinue;
    // Owned event reference; GetFormID is an inline scalar field read in the pinned SDK.
    // Never query current race, actor state, selection or engine services here.
    const auto id = event->subject->GetFormID();
    std::scoped_lock lock(impl_->mutex);
    if (mayInvalidateNotifiedOrigins(impl_->ready, impl_->starting, epoch, impl_->generation))
        impl_->invalidateOrigins(id);
    return RE::BSEventNotifyControl::kContinue;
}
} // namespace lp
