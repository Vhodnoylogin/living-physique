#include "LivingPhysiqueReadback.h"
#include "MainThread.h"
#include "ReadbackSnapshot.hpp"
#include "ToolExtensions.h"

#include <chrono>
#include <utility>

namespace dvb::LivingPhysiqueReadback {
namespace {
constexpr auto kind = "living_physique_actor";

json ReadActor(const json& args, const ToolContext&) {
    lp::testreadback::Request request{};
    try {
        request = lp::testreadback::parse(args, kind);
    } catch (const std::invalid_argument& error) {
        throw ToolError(400, error.what());
    }
    return MainThread::RunAndWait([request] {
        try {
            return lp::testreadback::snapshot(request);
        } catch (const lp::testreadback::UIUnavailable& error) {
            throw ToolError(503, error.what());
        }
    }, std::chrono::milliseconds(1500), nullptr, MainThread::Queue::kUi);
}
}

void Register() {
    json descriptor{{"description", "Read cached LP actor state and the last admitted player meal in an SKSE UI task."},
        {"inputSchema", lp::testreadback::schema(kind)}};
    ToolExtensions::Register("inspect", kind, std::move(descriptor), &ReadActor);
}
}
