#pragma once
#include "Deferred.hpp"
#include <algorithm>
#include <list>
#include <new>
#include <type_traits>
#include <unordered_map>
#include <utility>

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
    // Allocation refusal leaves the caller's payload available for a later
    // handoff. In particular, do not move-construct a map-bearing result first.
    bool put(DeferredResult& result) { return put(result.id, &result); }
    bool put(ApplyRequest&& request) {
        return put(request.id, request.result ? &*request.result : nullptr);
    }
    void clear() { pending_.clear(); order_.clear(); }
    void remove(ActorId id) { pending_.erase(id); order_.remove(id); }
    std::size_t size() const noexcept { return pending_.size(); }
    template<class Clock, class Apply>
    ApplyDrain drain(std::size_t maximum, std::size_t checks, double milliseconds,
        Clock&& now, Apply&& apply) {
        ApplyDrain result;
        const auto start = now();
        checks = std::min(checks, order_.size());
        while (!order_.empty() && result.checked < checks && result.applied < maximum &&
            now() - start < milliseconds) {
            const auto current = order_.begin();
            const auto id = *current;
            ++result.checked;
            // Keep the request in place until the provider returns. A throwing
            // callback retains this payload and its original queue position.
            switch (apply(std::as_const(pending_.at(id)))) {
            case ApplyDisposition::applied:
                ++result.applied;
                [[fallthrough]];
            case ApplyDisposition::discard:
                pending_.erase(id); order_.erase(current); break;
            case ApplyDisposition::defer:
                // An unloaded actor or an unexpired cadence needs no new nodes.
                order_.splice(order_.end(), order_, current); break;
            }
        }
        return result;
    }
private:
    bool put(ActorId id, DeferredResult* result) {
        static_assert(std::is_nothrow_move_assignable_v<DeferredResult>);
        auto found = pending_.find(id);
        bool inserted{}, ordered{};
        try {
            if (found == pending_.end()) {
                if (pending_.size() >= limit_) return false;
                // Allocate an empty map entry, its order node and (for a result)
                // its default morph map before consuming any caller data.
                found = pending_.try_emplace(id).first; inserted = true;
                order_.push_back(id); ordered = true;
            }
            if (result && !found->second.result) found->second.result.emplace();
        } catch (const std::bad_alloc&) {
            if (ordered) order_.pop_back();
            if (inserted) pending_.erase(found);
            return false;
        } catch (...) {
            if (ordered) order_.pop_back();
            if (inserted) pending_.erase(found);
            throw;
        }
        // Existing clear -> result is also safe: failed optional construction
        // leaves the original clear disengaged, and the caller untouched.
        found->second.id = id;
        if (result) *found->second.result = std::move(*result);
        else found->second.result.reset();
        return true;
    }
    std::size_t limit_;
    std::list<ActorId> order_;
    std::unordered_map<ActorId, ApplyRequest> pending_;
};
} // namespace lp
