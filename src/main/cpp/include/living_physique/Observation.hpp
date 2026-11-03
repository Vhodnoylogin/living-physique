#pragma once

#include <cstddef>
#include <cstdint>
#include <deque>
#include <span>
#include <string>
#include <unordered_map>
#include <vector>

namespace lp {
enum class ObservationKind : std::uint8_t { hit, food, activity };

// An engine-free receipt, not an accepted physiological action. The adapter
// resolves IDs, eligibility and source, then stamps the game day before enqueue.
// Neither an engine pointer nor wall-clock time is persisted. An unstamped
// receipt has day == -1; save may assign the last safely observed game day.
struct Observation {
    ObservationKind kind{ObservationKind::hit};
    std::uint32_t actor{}, target{}, source{};
    bool blocked{}, power{}, bash{};
    std::string activity;
    double units{1.0};
    double day{-1.0};
    bool operator==(const Observation&) const = default;
};
bool valid(const Observation& observation) noexcept;

// External synchronization is required. One runtime mutex owns both this inbox
// and the matching domain checkpoint capture. Failure never evicts a receipt.
class ObservationInbox final {
public:
    static constexpr std::size_t capacity = 1024;
    bool push(Observation observation);
    // A deferred producer acknowledges the FIFO head only after all of its
    // numerical commands were accepted (or it deliberately rejects the source).
    // False or an exception retains the original receipt and participant counts.
    template<class Accept> bool consumeFront(Accept&& accept) {
        if (pending_.empty() || !accept(static_cast<const Observation&>(pending_.front()))) return false;
        acknowledgeFront();
        return true;
    }
    std::vector<Observation> pop(std::size_t maximum);
    std::vector<Observation> snapshot() const;
    bool restore(std::span<const Observation> observations);
    // Assign originals before checkpoint capture so continuing and reloading the
    // same save use identical receipt times. Assigned timestamps never change.
    bool stampUnassigned(double day) noexcept;
    // Expected O(1): prevent a later idle/movement observation from overtaking
    // older receipts for either participant of an undrained hit.
    std::size_t pendingFor(std::uint32_t actor) const noexcept;
    void clear() noexcept { pending_.clear(); counts_.clear(); }
    std::size_t size() const noexcept { return pending_.size(); }
    bool empty() const noexcept { return pending_.empty(); }
private:
    void acknowledgeFront() noexcept;
    std::deque<Observation> pending_;
    std::unordered_map<std::uint32_t, std::size_t> counts_;
};

// LPIN schema 1: magic, u32 schema, u32 JSON byte length (little endian),
// UTF-8 array payload, u32 FNV-1a checksum over all preceding bytes. <= 1 MiB.
// Corruption detection is not authentication. Decode commits only on success.
std::vector<std::uint8_t> encodeObservations(std::span<const Observation> observations);
bool decodeObservations(std::span<const std::uint8_t> bytes,
    std::vector<Observation>& observations) noexcept;
} // namespace lp
