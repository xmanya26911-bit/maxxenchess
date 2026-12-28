#include <iostream>
#include <string>

// MAXXEN 1.0.0 - M0 UCI skeleton.
// Full Level 1-3 hybrid orchestrator is implemented in milestones M1-M4.

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);

    std::string line;
    while (std::getline(std::cin, line)) {
        if (!line.empty() && line.back() == '\r') {
            line.pop_back();
        }

        if (line == "uci") {
            std::cout << "id name MAXXEN 1.0.0 (M0 skeleton)\n"
                      << "id author MAXXEN\n"
                      << "uciok\n"
                      << std::flush;
        } else if (line == "isready") {
            std::cout << "readyok\n" << std::flush;
        } else if (line == "ucinewgame") {
            // No game state held yet in M0 skeleton.
        } else if (line == "quit") {
            break;
        } else if (line.rfind("go", 0) == 0) {
            std::cout << "bestmove 0000\n" << std::flush;
        }
    }
    return 0;
}
