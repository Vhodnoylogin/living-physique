#pragma once
#include "Deferred.hpp"
#include <algorithm>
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
    bool put(DeferredResult& result, ServiceClass service = ServiceClass::ordinary) { return put(result.id, &result, service); }
    bool put(ApplyRequest&& request, ServiceClass service = ServiceClass::ordinary) {
        return put(request.id, request.result ? &*request.result : nullptr, service);
    }
    void clear() { pending_.clear(); order_.clear(); }
    void remove(ActorId id) {
        const auto found = pending_.find(id); if (found == pending_.end()) return;
        order_.erase(found->second.position, found->second.service); pending_.erase(found);
    }
    bool setServiceClass(ActorId id, ServiceClass service) {
        if (!validServiceClass(service)) return false;
        const auto found = pending_.find(id); if (found == pending_.end()) return false;
        auto& entry = found->second;
        order_.reclassify(entry.position, entry.service, service); entry.service = service;
        return true;
    }
    std::size_t size() const noexcept { return pending_.size(); }
    template<class Clock, class Apply>
    ApplyDrain drain(std::size_t maximum, std::size_t checks, double milliseconds,
        Clock&& now, Apply&& apply) {
        ApplyDrain result;
        const auto start = now();
        checks = std::min(checks, order_.size());
        auto remaining = order_.counts(); // At most one callback per queued actor in this pass.
        while (!order_.empty() && result.checked < checks && result.applied < maximum &&
            now() - start < milliseconds) {
            const auto next = order_.front(remaining); if (!next) break;
            const auto id = next->id;
            ++result.checked;
            // Keep the request in place until the provider returns. A throwing
            // callback retains this payload and its original queue position.
            const auto disposition = apply(std::as_const(pending_.at(id).request));
            --remaining[static_cast<std::size_t>(next->service)];
            order_.serviced(next->service);
            switch (disposition) {
            case ApplyDisposition::applied:
                ++result.applied;
                [[fallthrough]];
            case ApplyDisposition::discard:
                pending_.erase(id); order_.erase(next->position, next->service); break;
            case ApplyDisposition::defer:
                // An unloaded actor or an unexpired cadence needs no new nodes.
                order_.rotate(next->position, next->service); break;
            }
        }
        return result;
    }
private:
    struct Entry {
        ApplyRequest request;
        ServiceClass service{ServiceClass::ordinary};
        ServiceOrder<ActorId>::Position position;
    };
    bool put(ActorId id, DeferredResult* result, ServiceClass service) {
        if (!validServiceClass(service)) return false;
        static_assert(std::is_nothrow_move_assignable_v<DeferredResult>);
        auto found = pending_.find(id);
        bool inserted{}, ordered{};
        try {
            if (found == pending_.end()) {
                if (pending_.size() >= limit_) return false;
                // Allocate an empty map entry, its order node and (for a result)
                // its default morph map before consuming any caller data.
                found = pending_.try_emplace(id).first; inserted = true;
                found->second.service = service;
                found->second.position = order_.push(id, service); ordered = true;
            }
            if (result && !found->second.request.result) found->second.request.result.emplace();
        } catch (const std::bad_alloc&) {
            if (ordered) order_.erase(found->second.position, found->second.service);
            if (inserted) pending_.erase(found);
            return false;
        } catch (...) {
            if (ordered) order_.erase(found->second.position, found->second.service);
            if (inserted) pending_.erase(found);
            throw;
        }
        // Existing clear -> result is also safe: failed optional construction
        // leaves the original clear disengaged, and the caller untouched.
        auto& entry = found->second;
        order_.reclassify(entry.position, entry.service, service); entry.service = service;
        entry.request.id = id;
        if (result) *entry.request.result = std::move(*result);
        else entry.request.result.reset();
        return true;
    }
    std::size_t limit_;
    ServiceOrder<ActorId> order_;
    std::unordered_map<ActorId, Entry> pending_;
};
} // namespace lp
