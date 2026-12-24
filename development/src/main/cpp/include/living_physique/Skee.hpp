#pragma once
#include "Core.hpp"
namespace RE { class Actor; }
class IBodyMorphInterface;

namespace lp {
class Skee final {
public:
    bool connect();
    bool available() const noexcept { return morphs_ != nullptr; }
    bool hasOwned(RE::Actor* actor) const;
    void apply(RE::Actor* actor, const MorphValues& values, double epsilon, bool resetOwned);
    void clear(RE::Actor* actor);
private:
    IBodyMorphInterface* morphs_{}; // provider-owned, process lifetime
};
} // namespace lp
