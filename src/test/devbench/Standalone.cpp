// LP-owned test observer. Uses only the public MIT DevBench API consumer SDK.
#include "DevBenchAPI.h"
#include "OwnedSnapshotProvider.h"
#include "ReadbackSnapshot.hpp"
#include "SEDirectPump.h"
#include "TypedReadbackDescriptor.h"

#include <atomic>
#include <chrono>
#include <exception>
#include <future>
#include <memory>
#include <mutex>
#include <string>
#include <utility>

namespace {
using lp::testreadback::Json;
using Clock = std::chrono::steady_clock;
constexpr auto supportedRuntime = SKSE::RUNTIME_SSE_1_7_104;
constexpr auto kind = "living_physique_actor_v1";
constexpr auto legacyTimeout = std::chrono::milliseconds{1500};
constexpr std::uint64_t activeWorld = 1;

bool supportsRuntime(const SKSE::QueryInterface* skse) {
    return skse && !skse->IsEditor() && skse->RuntimeVersion() == supportedRuntime;
}

struct TypedPolicy {
    static constexpr auto kind = lpTypedReadbackKind;
    static constexpr auto version = lpTypedReadbackVersion;
    static constexpr auto descriptor = lpTypedReadbackDescriptor;
    static constexpr auto RunPump = &autotest::observation::SEDirectPump::Run;

    static std::uint32_t ParseTarget(const Json& form) {
        try {
            return lp::testreadback::parse({{"kind", kind}, {"actorFormId", form}}, kind).actor;
        } catch (const std::invalid_argument&) {
            return 0;
        }
    }

    static void Describe(Json&) {}

    static const char* Sample(Json& reply, std::uint32_t actor) {
        try {
            auto state = lp::testreadback::snapshot({actor, actor == 0x14});
            if (!state.value("available", false)) return "living_physique_readback_unavailable";
            reply["lp"] = std::move(state);
            return nullptr;
        } catch (const lp::testreadback::UIUnavailable&) {
            return "ui_readback_unavailable";
        }
    }
};

autotest::observation::Provider<TypedPolicy> typedReader;

class Reader final {
public:
    bool initialize() {
        tasks_ = SKSE::GetTaskInterface();
        return tasks_ != nullptr;
    }

    void message(SKSE::MessagingInterface::Message* event) {
        if (!event) return;
        switch (event->type) {
        case SKSE::MessagingInterface::kDataLoaded:
            uiThread_ = GetCurrentThreadId();
            registerTool();
            break;
        case SKSE::MessagingInterface::kPreLoadGame: transition(false); break;
        case SKSE::MessagingInterface::kPostLoadGame: transition(event->data != nullptr); break;
        case SKSE::MessagingInterface::kNewGame: transition(true); break;
        default: break;
        }
    }

    static void handle(void* context, const char* args, void* sink, DevBenchAPI::WriteFn write) {
        if (!write) return;
        std::string reply;
        try {
            reply = static_cast<Reader*>(context)->read(args).dump();
        } catch (...) {
            write(sink, R"({"contract":"living_physique.actor_readback","schemaVersion":1,"available":false,"error":"observer_exception"})");
            return;
        }
        write(sink, reply.c_str());
    }

private:
    struct Pending {
        lp::testreadback::Request input;
        std::uint64_t world;
        Clock::time_point deadline;
        std::promise<Json> response;
    };

    static Json failure(std::uint64_t world, const char* reason,
                        const lp::testreadback::Request* input = nullptr) {
        Json out{{"contract", "living_physique.actor_readback"}, {"schemaVersion", 1},
            {"available", false}, {"error", reason},
            {"transport", {{"provider", kind}, {"readOnly", true}, {"queue", "skse_ui_task"},
                {"lifecycleEpoch", world >> 1}, {"worldActive", bool(world & activeWorld)},
                {"timeoutMs", legacyTimeout.count()}}}};
        if (input) out["actorFormId"] = lp::testreadback::formatForm(input->actor);
        return out;
    }

    Json observe(const Pending& request) {
        const auto world = world_.load();
        if (GetCurrentThreadId() != uiThread_) return failure(world, "wrong_ui_task_thread", &request.input);
        if (world != request.world || !(world & activeWorld))
            return failure(world, "world_changed_before_read", &request.input);
        if (Clock::now() >= request.deadline) return failure(world, "ui_read_deadline_elapsed", &request.input);
        Json out;
        try {
            out = lp::testreadback::snapshot(request.input);
        } catch (const std::runtime_error&) {
            return failure(world_.load(), "ui_readback_unavailable", &request.input);
        }
        const auto latest = world_.load();
        if (latest != world) return failure(latest, "world_changed_during_read", &request.input);
        if (Clock::now() >= request.deadline) return failure(latest, "ui_read_deadline_elapsed", &request.input);
        // Preserve the legacy snapshot's exact JSON shape, including unavailable
        // LP copies. Transport diagnostics are added only for transport failures.
        return out;
    }

    Json read(const char* args) {
        const auto world = world_.load();
        std::size_t length{};
        if (args) while (length <= 4096 && args[length]) ++length;
        if (!args || length > 4096) return failure(world, "invalid_request");
        const auto json = Json::parse(args, args + length, nullptr, false);
        lp::testreadback::Request input{};
        try {
            input = lp::testreadback::parse(json, kind);
        } catch (const std::invalid_argument&) {
            return failure(world, "invalid_request");
        }
        if (!(world & activeWorld)) return failure(world, "world_unavailable", &input);
        if (!tasks_) return failure(world, "skse_ui_tasks_unavailable", &input);
        if (GetCurrentThreadId() == uiThread_) return failure(world, "listener_on_ui_thread", &input);
        auto request = std::make_shared<Pending>(Pending{input, world, Clock::now() + legacyTimeout, {}});
        auto future = request->response.get_future();
        {
            std::scoped_lock lock(pendingMutex_);
            // A timed-out queued task still owns its request. Keep the slot
            // occupied until it retires, so a stalled UI cannot grow the queue.
            if (!pending_.expired()) return failure(world_.load(), "ui_read_already_pending", &input);
            pending_ = request;
        }
        tasks_->AddUITask([this, request] {
            try {
                request->response.set_value(observe(*request));
            } catch (...) {
                try { request->response.set_exception(std::current_exception()); } catch (...) {}
            }
        });
        const auto status = future.wait_until(request->deadline);
        const auto latest = world_.load();
        if (latest != world) return failure(latest, "world_changed_after_request", &input);
        if (status != std::future_status::ready || Clock::now() >= request->deadline)
            return failure(latest, "ui_read_deadline_elapsed", &input);
        return future.get();
    }

    void transition(bool active) {
        auto previous = world_.load();
        while (!world_.compare_exchange_weak(previous,
            (((previous >> 1) + 1) << 1) | (active ? activeWorld : 0))) {}
    }

    void registerTool() {
        if (registered_) return;
        try {
            auto* host = DevBenchAPI::GetDevBenchInterface001();
            if (!host || host->GetBuildNumber() < 10500) {
                OutputDebugStringA("Living Physique readback: DevBench API 001/1.5 unavailable.\n");
                return;
            }
            const Json descriptor{{"description", "Read cached Living Physique V1 state and optional current official Survival globals in a bounded UI task."},
                {"readOnly", true}, {"inputSchema", lp::testreadback::schema(kind)}};
            const auto text = descriptor.dump();
            const bool fresh = host->RegisterToolExtension("inspect", kind, text.c_str(), handle, this);
            registered_ = true;
            if (!fresh) OutputDebugStringA("Living Physique readback: inspect key replaced an existing registration.\n");
        } catch (...) {
            OutputDebugStringA("Living Physique readback: DevBench registration failed.\n");
        }
    }

    const SKSE::TaskInterface* tasks_{};
    std::atomic<DWORD> uiThread_{};
    std::atomic<std::uint64_t> world_{};
    bool registered_{};
    std::mutex pendingMutex_;
    std::weak_ptr<Pending> pending_;
};

Reader legacyReader;
void message(SKSE::MessagingInterface::Message* event) {
    try { typedReader.OnMessage(event); }
    catch (...) { OutputDebugStringA("Living Physique typed readback: lifecycle handling failed.\n"); }
    try { legacyReader.message(event); }
    catch (...) { OutputDebugStringA("Living Physique readback: lifecycle handling failed.\n"); }
}
}

SKSE_EXPORT constinit SKSE::PluginDeclaration SKSEPlugin_Version({
    .Version = {1, 0, 0, 0},
    .Name = "LivingPhysiqueReadback",
    .Author = "Living Physique test tooling",
    .StructCompatibility = SKSE::StructCompatibility::Dependent,
    .RuntimeCompatibility = {supportedRuntime}
});

SKSEPluginQuery(const SKSE::QueryInterface* skse, SKSE::PluginInfo* info) {
    if (!supportsRuntime(skse) || !info) return false;
    info->infoVersion = SKSE::PluginInfo::kVersion;
    info->name = SKSEPlugin_Version.GetName().data();
    info->version = SKSEPlugin_Version.GetVersion().pack();
    return true;
}

SKSEPluginLoad(const SKSE::LoadInterface* load) {
    try {
        if (!supportsRuntime(load) || REL::Module::IsVR() || REL::Module::get().version() != supportedRuntime ||
            !typedReader.Initialize(load, true) || !legacyReader.initialize()) return false;
        const auto* messaging = SKSE::GetMessagingInterface();
        return messaging && messaging->RegisterListener(message);
    } catch (...) {
        return false;
    }
}
