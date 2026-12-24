#pragma once

#include <algorithm>
#include <cmath>
#include <optional>

namespace lp {
// Skyrim can reset GameDaysPassed during new-game initialization. Keep actor
// histories monotonic while measuring forward calendar time from the new origin.
class SessionClock {
public:
    static bool validDay(double value) noexcept {
        return std::isfinite(value) && value >= 0 && value < 0x1p63;
    }
    bool restoreOffset(double offset) noexcept {
        if (!validDay(offset)) return false;
        offset_ = offset;
        day_ = 0;
        return true;
    }
    bool restoreCheckpointDay(double day) noexcept {
        if (!validDay(day) || day > day_ + jitterDays) return false;
        day_ = std::max(day_, day);
        return true;
    }
    std::optional<double> observe(double calendar) noexcept {
        if (!validDay(calendar) || !validDay(calendar + offset_)) return {};
        const double next = calendar + offset_;
        if (next + jitterDays < day_) offset_ = day_ - calendar;
        day_ = std::max(day_, next);
        return day_;
    }
    double offset() const noexcept { return offset_; }
    double day() const noexcept { return day_; }
private:
    static constexpr double jitterDays = 0.0001;
    double offset_{};
    double day_{};
};
} // namespace lp
