#pragma once
#include <cstddef>
#include <string>
#include <string_view>

namespace lp {
// Stateless JSON protocol shared by the native comparison CLI and WASM adapter.
// All failures produce {schema:1,ok:false,error:...}; no input state is mutated.
std::string workbenchRequest(std::string_view request) noexcept;
}

// Single-caller transport. Returned UTF-8 pointer remains valid until next call.
// Allocate the request in WASM memory; release it after lp_request returns.
extern "C" const char* lp_request(const char* request, std::size_t size) noexcept;
extern "C" std::size_t lp_response_size() noexcept;
