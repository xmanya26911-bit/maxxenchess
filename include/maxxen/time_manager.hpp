#pragma once

#include <cstdint>
#include <string>
#include <vector>

namespace maxxen {

struct GoParams {
    int64_t wtime = -1;
    int64_t btime = -1;
    int64_t winc = 0;
    int64_t binc = 0;
    int64_t movestogo = 0;
    int64_t movetime = -1;
    int64_t depth = -1;
    int64_t nodes = -1;
    bool infinite = false;
    bool ponder = false;
    bool white_to_move = true;
    int move_overhead_ms = 30;
};

struct TimeBudget {
    std::vector<std::string> go_args;
    int hard_timeout_ms = 60000;     // <= 0 means wait until stop/infinite
    int fallback_movetime_ms = 500;  // budget for secondary engine if primary fails
    int soft_budget_ms = 0;          // hybrid shared movetime budget (0 = use go_args/movetime)
};

TimeBudget computeBudget(const GoParams& p);

}  // namespace maxxen
