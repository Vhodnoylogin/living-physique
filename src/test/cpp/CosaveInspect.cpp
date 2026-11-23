#include "living_physique/Deferred.hpp"
#include "living_physique/ModeSelection.hpp"
#include "living_physique/Observation.hpp"
#include "living_physique/SessionClock.hpp"
#include <nlohmann/json.hpp>
#include <algorithm>
#include <bit>
#include <chrono>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <map>
#include <span>
#include <stdexcept>
#include <string_view>

namespace {
using Json = nlohmann::json;
using Bytes = std::span<const std::uint8_t>;

constexpr auto fourcc(char a, char b, char c, char d) {
    return std::uint32_t(a) | (std::uint32_t(b) << 8) | (std::uint32_t(c) << 16) | (std::uint32_t(d) << 24);
}
constexpr auto pluginId = fourcc('L', 'P', 'Y', 'H');
constexpr auto actorsId = fourcc('L', 'P', 'A', 'S');
constexpr auto inboxId = fourcc('L', 'P', 'I', 'N');
constexpr auto clockId = fourcc('L', 'P', 'C', 'K');
constexpr auto invalidId = fourcc('L', 'P', 'R', 'R');
constexpr auto legacyId = fourcc('L', 'P', 'S', 'T');

void require(bool value, const char* description) {
    if (!value) throw std::runtime_error(description);
}
Bytes take(Bytes& stream, std::size_t length) {
    require(length <= stream.size(), "Truncated SKSE envelope or chunk");
    const auto section = stream.first(length);
    stream = stream.subspan(length);
    return section;
}
std::uint32_t u32(Bytes& stream) {
    const auto data = take(stream, 4);
    return std::uint32_t(data[0]) | (std::uint32_t(data[1]) << 8) | (std::uint32_t(data[2]) << 16) |
        (std::uint32_t(data[3]) << 24);
}
struct Record { std::uint32_t version; Bytes bytes; };

std::map<std::uint32_t, Record> lpRecords(Bytes data, std::uint32_t count) {
    std::map<std::uint32_t, Record> records;
    for (std::uint32_t i = 0; i < count; ++i) {
        const auto id = u32(data), version = u32(data), size = u32(data);
        require(id != invalidId, "Living Physique marked the saved state invalid");
        require(id == actorsId || id == inboxId || id == clockId || id == legacyId || id == lp::nutritionModeRecordId,
            "Unsupported LP co-save record");
        require(records.emplace(id, Record{version, take(data, size)}).second, "Duplicate LP co-save record");
    }
    require(data.empty(), "Unexpected trailing bytes in LP plugin block");
    return records;
}

Json survivalSample(const std::optional<lp::SurvivalSample>& sample) {
    if (!sample) return nullptr;
    return {{"available", sample->available}, {"enabled", sample->enabled}, {"modeKnown", sample->modeKnown},
        {"hunger", sample->hunger}, {"wellFedThreshold", sample->wellFedThreshold}};
}

Json replayPassivePrefix(const lp::ActorCheckpoint& actor, lp::NutritionMode mode) {
    if (!actor.active || !actor.admissionActive || actor.pendingPause || actor.pending.empty() ||
        !std::ranges::all_of(actor.pending, [mode](const lp::DeferredCommand& command) {
            return command.kind == lp::CommandKind::advance && command.nutrition.mode == mode;
        })) return nullptr;

    // Use the same worker, rules and recorded queue as the DLL. Nothing is
    // submitted to Skyrim, and this replay uses a copy of just the player row.
    lp::Deferred replay;
    lp::DeferredCheckpoint input;
    input.actors.push_back(actor);
    require(replay.restore(input) && replay.waitIdle(std::chrono::seconds(5)), "Could not replay saved player advances");
    const auto result = replay.snapshot();
    const auto& last = result.actors.at(0);
    require(last.active && last.admissionActive && last.pending.empty() && !last.pendingPause &&
        last.committedSequence - actor.committedSequence == actor.pending.size(), "Passive replay left unresolved commands");

    auto commands = Json::array();
    for (const auto& command : actor.pending)
        commands.push_back({{"day", command.day}, {"survival", survivalSample(command.sample)}});
    return {{"commands", std::move(commands)}, {"state", lp::encode(last.state)},
        {"heldSurvival", survivalSample(last.observation)}};
}

Json inspect(Bytes data, bool playerReplay) {
    require(u32(data) == fourcc('S', 'K', 'S', 'E') && u32(data) == 1, "Expected SKSE co-save format 1");
    const auto skse = u32(data), runtime = u32(data), plugins = u32(data);
    std::optional<std::map<std::uint32_t, Record>> records;
    for (std::uint32_t i = 0; i < plugins; ++i) {
        const auto id = u32(data), count = u32(data), size = u32(data);
        const auto body = take(data, size);
        if (id != pluginId) continue;
        require(!records, "Duplicate Living Physique plugin block");
        records = lpRecords(body, count);
    }
    require(data.empty(), "Trailing bytes after declared SKSE plugin blocks");
    require(records.has_value(), "No Living Physique plugin block");

    const bool deferred = records->contains(actorsId);
    require(deferred != records->contains(legacyId), "Expected exactly one LP actor state record");
    const auto& saved = records->at(deferred ? actorsId : legacyId);
    lp::DeferredCheckpoint checkpoint;
    std::uint32_t codec{};
    if (deferred) {
        require(saved.version == 1 && lp::decodeDeferred(saved.bytes, checkpoint), "Invalid LPAS deferred checkpoint");
        auto header = saved.bytes.subspan(4);
        codec = u32(header);
        require(codec != 2 || records->contains(inboxId), "LPDF v2 requires the paired inbox record");
    } else {
        require((saved.version == 1 && saved.bytes.size() == 176) || (saved.version == 2 && saved.bytes.size() == 192),
            "Invalid legacy LPST version or size");
        lp::ActorCheckpoint player;
        player.id = 0x14;
        require(lp::decode(saved.bytes, player.state), "Invalid legacy LPST player state");
        checkpoint.actors.push_back(player);
        codec = saved.version;
    }

    std::vector<lp::Observation> receipts;
    unsigned inboxVersion{};
    if (records->contains(inboxId)) {
        const auto& inbox = records->at(inboxId);
        inboxVersion = inbox.version;
        require(inboxVersion >= 1 && lp::decodeObservations(inbox.bytes, receipts, inboxVersion),
            "Invalid LPIN inbox or mismatched co-save version");
    }
    lp::SessionClock clock;
    if (records->contains(clockId)) {
        const auto& record = records->at(clockId);
        require(record.version == 1 && record.bytes.size() == 8, "Invalid LPCK clock record");
        auto bytes = record.bytes;
        const std::uint64_t low = u32(bytes), high = u32(bytes);
        require(clock.restoreOffset(std::bit_cast<double>(low | (high << 32))), "Invalid LPCK clock offset");
    }
    Json nutritionSelection = nullptr;
    if (const auto entry = records->find(lp::nutritionModeRecordId); entry != records->end()) {
        lp::NutritionSelection selection;
        require(selection.restore(entry->second.version, entry->second.bytes), "Invalid LPNM nutrition selection");
        if (const auto mode = selection.overrideMode())
            nutritionSelection = {{"authority", "explicit"}, {"mode", static_cast<unsigned>(*mode)}};
        else nutritionSelection = {{"authority", "file"}};
    }

    auto rows = Json::array();
    for (const auto& actor : checkpoint.actors) {
        auto regions = Json::array();
        for (const auto& region : actor.state.regions)
            regions.push_back({{"condition", region.condition}, {"lastActiveDay", region.lastActiveDay}, {"dailyLoad", region.dailyLoad}});
        Json row{{"id", actor.id}, {"baseId", actor.baseId}, {"day", actor.state.day}, {"regions", std::move(regions)},
            {"reserve", actor.state.nutrition.reserve}, {"nutritionDay", actor.state.nutrition.day},
            {"active", actor.active}, {"admissionActive", actor.admissionActive}, {"committedSequence", actor.committedSequence},
            {"pendingCommands", actor.pending.size() + static_cast<std::size_t>(actor.pendingPause.has_value())}};
        if (playerReplay && actor.id == 0x14) {
            row["playerReplay"] = {{"state", lp::encode(actor.state)}, {"heldSurvival", survivalSample(actor.observation)},
                {"pendingAdvances", replayPassivePrefix(actor, lp::NutritionMode::survival)},
                {"pendingStandaloneAdvances", replayPassivePrefix(actor, lp::NutritionMode::standalone)}};
        }
        rows.push_back(std::move(row));
    }
    return {{"contract", "living_physique.cosave_inspection"}, {"schemaVersion", 1},
        {"skseVersion", skse}, {"runtimeVersion", runtime}, {"actorFormat", deferred ? "LPDF" : "LPST"},
        {"actorCodecVersion", codec}, {"inboxVersion", inboxVersion}, {"pendingReceipts", receipts.size()},
        {"clockOffset", clock.offset()}, {"nutritionSelection", std::move(nutritionSelection)}, {"actors", std::move(rows)}};
}
}

int main(int argc, char** argv) {
    try {
        const bool playerReplay = argc == 3 && std::string_view(argv[2]) == "--player-replay";
        require(argc == 2 || playerReplay, "Usage: living-physique-cosave-inspect <co-save.skse> [--player-replay]");
        const auto path = std::filesystem::path(argv[1]);
        require(std::filesystem::is_regular_file(path), "Expected a regular SKSE co-save file");
        std::ifstream stream(path, std::ios::binary | std::ios::ate);
        const auto size = stream.tellg();
        require(stream && size >= 20 && size <= 256 * 1024 * 1024, "Unsupported co-save size");
        std::vector<std::uint8_t> data(static_cast<std::size_t>(size));
        stream.seekg(0);
        require(bool(stream.read(reinterpret_cast<char*>(data.data()), static_cast<std::streamsize>(data.size()))) &&
            stream.peek() == std::ifstream::traits_type::eof(), "Could not read the complete co-save");
        std::cout << inspect(data, playerReplay).dump(2) << '\n';
        return 0;
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
