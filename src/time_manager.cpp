#include "maxxen/time_manager.hpp"

#include <algorithm>
#include <cmath>

namespace maxxen {

TimeBudget computeBudget(const GoParams& p) {
    TimeBudget b;
    const int overhead = std::max(0, p.move_overhead_ms);

    if (p.infinite || p.ponder) {
        b.go_args.push_back("infinite");
        b.hard_timeout_ms = 0;
        b.fallback_movetime_ms = 200;
        b.soft_budget_ms = 0;
        return b;
    }

    if (p.movetime >= 0) {
        int64_t mt = std::max<int64_t>(1, p.movetime);
        b.go_args = {"movetime", std::to_string(mt)};
        b.hard_timeout_ms = static_cast<int>(mt + std::max<int64_t>(300, mt / 2) + overhead * 2);
        b.fallback_movetime_ms = static_cast<int>(std::clamp<int64_t>(mt, 100, 1200));
        b.soft_budget_ms = static_cast<int>(mt);
        return b;
    }

    if (p.depth >= 0 || p.nodes >= 0) {
        if (p.depth >= 0) {
            b.go_args.push_back("depth");
            b.go_args.push_back(std::to_string(p.depth));
        }
        if (p.nodes >= 0) {
            b.go_args.push_back("nodes");
            b.go_args.push_back(std::to_string(p.nodes));
        }
        b.hard_timeout_ms = 180000;
        b.fallback_movetime_ms = 500;
        b.soft_budget_ms = 0;
        return b;
    }

    if (p.wtime >= 0 && p.btime >= 0) {
        b.go_args = {"wtime", std::to_string(p.wtime),
                     "btime", std::to_string(p.btime),
                     "winc", std::to_string(std::max<int64_t>(0, p.winc)),
                     "binc", std::to_string(std::max<int64_t>(0, p.binc))};
        if (p.movestogo > 0) {
            b.go_args.push_back("movestogo");
            b.go_args.push_back(std::to_string(p.movestogo));
        }
        int64_t myTime = std::max<int64_t>(1, p.white_to_move ? p.wtime : p.btime);
        int64_t myInc = std::max<int64_t>(0, p.white_to_move ? p.winc : p.binc);

        double base = static_cast<double>(myTime) / 30.0 + static_cast<double>(myInc) * 0.8;
        double cap = static_cast<double>(myTime) * 0.30;
        int64_t soft = static_cast<int64_t>(std::clamp(base, 10.0, std::max(10.0, cap)));
        if (p.movestogo > 0) {
            int64_t perMove = static_cast<int64_t>(static_cast<double>(myTime) / (p.movestogo + 2.0));
            soft = std::max<int64_t>(10, std::min(soft, perMove));
        }

        int64_t hard = std::max<int64_t>(100, soft * 3 + 300);
        int64_t safeCap = std::max<int64_t>(30, myTime - std::max(1, overhead / 2));
        hard = std::min(hard, safeCap);
        if (hard < 20) hard = std::min<int64_t>(20, std::max<int64_t>(5, myTime / 2));

        b.hard_timeout_ms = static_cast<int>(hard);
        b.fallback_movetime_ms = static_cast<int>(std::clamp<int64_t>(soft, 80, 1200));
        b.soft_budget_ms = static_cast<int>(std::clamp<int64_t>(soft, 10, 30000));
        return b;
    }

    b.hard_timeout_ms = 0;
    b.fallback_movetime_ms = 200;
    b.soft_budget_ms = 0;
    return b;
}

}  // namespace maxxen
