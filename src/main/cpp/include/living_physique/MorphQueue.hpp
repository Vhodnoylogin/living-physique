#pragma once
#include "Deferred.hpp"
#include <algorithm>
#include <deque>
#include <unordered_map>

namespace lp {
enum class ApplyDisposition { applied, discard, defer };
struct ApplyRequest {
    ActorId id{};
    std::optional<DeferredResult> result; // absent: clear only this mod's key
};
struct ApplyDrain { std::size_t checked{}, applied{}; };
// Game-thread owned. One newest result/clear per actor, fair bounded traversal.
// The caller resolves engine objects and supplies an explicit monotonic clock.
class MorphQueue final {
public:
    explicit MorphQueue(std::size_t limit = 4096) : limit_(limit) {}
    bool put(ApplyRequest request) {
        const auto id = request.id;
        if (auto it = pending_.find(id); it != pending_.end()) {
            it->second = std::move(request);
            return true;
        }
        if (pending_.size() >= limit_) return false;
        pending_.emplace(id, std::move(request));
        order_.push_back(id);
        return true;
    }
    void clear() { pending_.clear(); order_.clear(); }
    void remove(ActorId id) { pending_.erase(id); std::erase(order_, id); }
    std::size_t size() const noexcept { return pending_.size(); }
    template<class Clock, class Apply>
    ApplyDrain drain(std::size_t maximum, std::size_t checks, double milliseconds,
        Clock&& now, Apply&& apply) {
        ApplyDrain result;
        const auto start = now();
        checks = std::min(checks, order_.size());
        while (!order_.empty() && result.checked < checks && result.applied < maximum &&
            now() - start < milliseconds) {
            const auto id = order_.front();
            order_.pop_front();
            auto request = std::move(pending_.at(id));
            pending_.erase(id);
            ++result.checked;
            switch (apply(request)) {
            case ApplyDisposition::applied: ++result.applied; break;
            case ApplyDisposition::defer: put(std::move(request)); break;
            case ApplyDisposition::discard: break;
            }
        }
        return result;
    }
private:
    std::size_t limit_;
    std::deque<ActorId> order_;
    std::unordered_map<ActorId, ApplyRequest> pending_;
};
} // namespace lp
