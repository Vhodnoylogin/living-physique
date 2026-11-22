#pragma once
#include <array>
#include <cstddef>
#include <iterator>
#include <list>
#include <optional>

namespace lp {
enum class ServiceClass : unsigned char { player, companion, ordinary };
constexpr bool validServiceClass(ServiceClass value) noexcept {
    return static_cast<std::size_t>(value) < 3;
}
// Output service only: three FIFO lanes with a cursor retained across bounded
// passes. Each nonempty lane gets a turn, even with continuous foreground work.
template<class Id>
class ServiceOrder final {
public:
    using Position = typename std::list<Id>::iterator;
    struct Front { Id id; ServiceClass service; Position position; };
    Position push(Id id, ServiceClass service) {
        auto& lane = lanes_[index(service)];
        lane.push_back(id); ++size_;
        return std::prev(lane.end());
    }
    void erase(Position position, ServiceClass service) noexcept {
        lanes_[index(service)].erase(position); --size_;
    }
    void rotate(Position position, ServiceClass service) noexcept {
        auto& lane = lanes_[index(service)]; lane.splice(lane.end(), lane, position);
    }
    void reclassify(Position position, ServiceClass from, ServiceClass to) noexcept {
        if (from != to) lanes_[index(to)].splice(lanes_[index(to)].end(), lanes_[index(from)], position);
    }
    std::array<std::size_t, 3> counts() const noexcept {
        return {lanes_[0].size(), lanes_[1].size(), lanes_[2].size()};
    }
    std::optional<Front> front() { return front(counts()); }
    std::optional<Front> front(const std::array<std::size_t, 3>& remaining) {
        for (std::size_t offset = 0; offset < lanes_.size(); ++offset) {
            const auto lane = (cursor_ + offset) % lanes_.size();
            if (remaining[lane] && !lanes_[lane].empty())
                return Front{lanes_[lane].front(), static_cast<ServiceClass>(lane), lanes_[lane].begin()};
        }
        return {};
    }
    // Commit a service turn only after a successful handoff/callback. Refusals
    // and exceptions retain both the payload position and its next turn.
    void serviced(ServiceClass service) noexcept { cursor_ = (index(service) + 1) % lanes_.size(); }
    void clear() noexcept {
        for (auto& lane : lanes_) lane.clear();
        size_ = cursor_ = 0;
    }
    std::size_t size() const noexcept { return size_; }
    bool empty() const noexcept { return !size_; }
private:
    static std::size_t index(ServiceClass value) noexcept { return static_cast<std::size_t>(value); }
    std::array<std::list<Id>, 3> lanes_;
    std::size_t size_{}, cursor_{};
};
} // namespace lp
