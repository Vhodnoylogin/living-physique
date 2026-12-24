#pragma once
#include <cmath>

namespace lp {
enum class MorphWrite { keep, set, clear };

inline MorphWrite morphWrite(float previous, float value, double epsilon, bool resetOwned)
{
    if (!std::isfinite(value)) return MorphWrite::keep;
    // Removal is exact even when a remaining contribution is below the update threshold.
    if (value == 0.0F) return previous == 0.0F ? MorphWrite::keep : MorphWrite::clear;
    if (!resetOwned && std::isfinite(previous) && std::abs(value - previous) < epsilon)
        return MorphWrite::keep;
    return MorphWrite::set;
}
} // namespace lp
