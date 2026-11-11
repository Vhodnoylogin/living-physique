#include "living_physique/Skee.hpp"
#include <IPluginInterface.h>
#include <cmath>

namespace lp {
namespace {
constexpr const char* key = "LivingPhysique.Morphs";
constexpr const char* legacyKey = "LivingPhysique.esp";
TESObjectREFR* reference(RE::Actor* actor) { return reinterpret_cast<TESObjectREFR*>(actor); }
}
bool Skee::connect() {
    InterfaceExchangeMessage message;
    SKSE::GetMessagingInterface()->Dispatch(static_cast<std::uint32_t>(InterfaceExchangeMessage::kMessage_ExchangeInterface),
        &message, sizeof(message), "skee");
    if (!message.interfaceMap) return false;
    auto* api = message.interfaceMap->QueryInterface("BodyMorph");
    // Only shared v4/v5 slots. No cache-limit or ActorUpdateManager ABI calls.
    if (!api || api->GetVersion() < 4 || api->GetVersion() > 5) return false;
    morphs_ = static_cast<IBodyMorphInterface*>(api);
    return true;
}
void Skee::apply(RE::Actor* actor, const MorphValues& values, double epsilon, bool resetOwned) {
    if (!actor || !morphs_) return;
    bool changed = resetOwned;
    if (resetOwned) {
        morphs_->ClearBodyMorphKeys(reference(actor), legacyKey);
        morphs_->ClearBodyMorphKeys(reference(actor), key);
    }
    for (const auto& [name, value] : values) {
        if (!std::isfinite(value)) continue;
        const auto previous = morphs_->GetMorph(reference(actor), name.c_str(), key);
        if (!resetOwned && std::isfinite(previous) && std::abs(value - previous) < epsilon) continue;
        if (value == 0.0F) {
            if (previous != 0.0F) {
                morphs_->ClearMorph(reference(actor), name.c_str(), key);
                changed = true;
            }
        } else {
            morphs_->SetMorph(reference(actor), name.c_str(), key, value);
            changed = true;
        }
    }
    if (changed) morphs_->UpdateModelWeight(reference(actor), false);
}
void Skee::clear(RE::Actor* actor) {
    if (!hasOwned(actor)) return;
    morphs_->ClearBodyMorphKeys(reference(actor), legacyKey);
    morphs_->ClearBodyMorphKeys(reference(actor), key);
    morphs_->UpdateModelWeight(reference(actor), false);
}
bool Skee::hasOwned(RE::Actor* actor) const {
    return actor && morphs_ && (morphs_->HasBodyMorphKey(reference(actor), key) ||
        morphs_->HasBodyMorphKey(reference(actor), legacyKey));
}
} // namespace lp
