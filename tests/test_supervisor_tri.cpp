#include "maxxen/config.hpp"
#include "maxxen/engine_supervisor.hpp"

#include <atomic>
#include <chrono>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <string>
#include <vector>

#ifdef _WIN32
#include <process.h>
#define MAXXEN_GETPID _getpid
#else
#include <unistd.h>
#define MAXXEN_GETPID ::getpid
#endif

using namespace maxxen;

namespace {

void require(bool cond, const std::string& msg) {
    if (!cond) {
        std::cerr << "FAIL: " << msg << std::endl;
        std::exit(1);
    }
}

int runMockEngine(const std::string& role) {
    std::string line;
    while (std::getline(std::cin, line)) {
        if (!line.empty() && line.back() == '\r') line.pop_back();
        if (line == "uci") {
            if (role == "tri" || role == "tri_crash") {
                std::cout << "info string Hash: 512 MB" << std::endl;
                std::cout << "info string NNUE weights: shared (mock)" << std::endl;
            }
            std::cout << "id name Mock" << role << std::endl;
            std::cout << "id author Test" << std::endl;
            std::cout << "option name Threads type spin default 1 min 1 max 128" << std::endl;
            std::cout << "option name Hash type spin default 64 min 64 max 65536" << std::endl;
            std::cout << "option name MultiPV type spin default 1 min 1 max 500" << std::endl;
            std::cout << "option name Move Overhead type spin default 10 min 0 max 5000" << std::endl;
            std::cout << "option name UCI_ShowWDL type check default false" << std::endl;
            std::cout << "option name EvalFile type string default " << std::endl;
            std::cout << "option name SyzygyPath type string default " << std::endl;
            std::cout << "option name SyzygyProbeLimit type spin default 7 min 0 max 7" << std::endl;
            std::cout << "option name SyzygyProbeDepth type spin default 1 min 0 max 100" << std::endl;
            std::cout << "option name Syzygy50MoveRule type check default true" << std::endl;
            std::cout << "uciok" << std::endl;
        } else if (line.rfind("setoption ", 0) == 0) {
            continue;
        } else if (line == "isready") {
            if (role == "tri" || role == "tri_crash") {
                std::cout << "info string NNUE weights: shared (mock)" << std::endl;
            }
            std::cout << "readyok" << std::endl;
        } else if (line == "ucinewgame") {
            continue;
        } else if (line.rfind("position ", 0) == 0) {
            continue;
        } else if (line.rfind("go", 0) == 0) {
            if (role == "tri_crash") {
                std::_Exit(3);
            }
            if (role == "sf") {
                std::cout << "info depth 12 multipv 1 score cp 30 wdl 600 350 50 pv e2e4 e7e5" << std::endl;
                std::cout << "info depth 12 multipv 2 score cp 20 wdl 520 420 60 pv d2d4 d7d5" << std::endl;
                std::cout << "bestmove e2e4 ponder e7e5" << std::endl;
            } else if (role == "tri" || role == "tri_crash") {
                std::cout << "info depth 12 multipv 1 score cp 40 wdl 650 320 30 pv d2d4 d7d5" << std::endl;
                std::cout << "info depth 12 multipv 2 score cp 25 wdl 550 380 70 pv g1f3 g8f6" << std::endl;
                std::cout << "bestmove d2d4 ponder d7d5" << std::endl;
            } else {
                std::cout << "info depth 10 multipv 1 score cp 25 wdl 500 450 50 pv d2d4 d7d5" << std::endl;
                std::cout << "bestmove d2d4 ponder d7d5" << std::endl;
            }
        } else if (line == "stop") {
            continue;
        } else if (line == "quit") {
            break;
        }
    }
    return 0;
}

void writeTriToml(const std::filesystem::path& cfgPath, const std::filesystem::path& stageDir,
                  const std::string& selfExe, const std::string& triRole) {
    std::ofstream out(cfgPath);
    out << "[engine]\nprimary = \"stockfish\"\nmove_overhead_ms = 30\nlog_level = \"error\"\n\n";
    out << "[engines.stockfish]\nenabled = true\npath = \"" << selfExe << "\"\n"
        << "args = [\"--mock-engine\", \"sf\"]\nthreads = 2\nhash_mb = 512\nmultipv = 2\n"
        << "move_overhead_ms = 30\nready_timeout_ms = 5000\nsearch_grace_ms = 500\n\n";
    out << "[engines.triumviratus]\nenabled = true\npath = \"" << selfExe << "\"\n"
        << "args = [\"--mock-engine\", \"" << triRole << "\"]\nthreads = 2\nhash_mb = 512\nmultipv = 2\n"
        << "move_overhead_ms = 30\nready_timeout_ms = 5000\nsearch_grace_ms = 500\n\n";
    out << "[engines.lc0]\nenabled = false\npath = \"" << selfExe << "\"\n"
        << "args = [\"--mock-engine\", \"lc0\"]\nthreads = 1\nmultipv = 1\nminibatch_size = 1\n\n";
    out << "[fusion]\nmode = \"triumvirate\"\nmissing_penalty = 0.08\ntri_missing_penalty = -1.0\n"
        << "tri_agreement_bonus = 0.01\nw_sf_opening = 0.50\nw_tri_opening = 0.50\n"
        << "w_sf_middlegame = 0.55\nw_tri_middlegame = 0.45\n"
        << "w_sf_tactical = 0.70\nw_tri_tactical = 0.30\n"
        << "w_sf_endgame = 0.60\nw_tri_endgame = 0.40\n"
        << "syzygy_dir = \"\"\n\n";
    out << "[ranker]\nenabled = false\nweight_ranker = 0.0\nconfidence_fallback_threshold = 0.25\n\n";
    out << "[data]\nstage_dir = \"" << stageDir.generic_string() << "\"\n"
        << "log_disagreements = true\nlog_all = false\ngame_id_prefix = \"maxxen_test\"\n";
}

}  // namespace

int main(int argc, char** argv) {
    if (argc >= 3 && std::string(argv[1]) == "--mock-engine") {
        return runMockEngine(argv[2]);
    }
    const std::filesystem::path exe = std::filesystem::weakly_canonical(argv[0]);
    const std::filesystem::path selfExe = exe.generic_string();
    const std::filesystem::path tmpDir =
        std::filesystem::temp_directory_path() /
        ("maxxen_sup_tri_" + std::to_string(MAXXEN_GETPID()));
    std::error_code ec;
    std::filesystem::remove_all(tmpDir, ec);
    std::filesystem::create_directories(tmpDir / "stage");

    // 1) Triumvirate mode with mock SF + mock Tri (no Lc0): parallel search,
    //    fusion picks d2d4, telemetry has w_sf/w_tri/tri/ranker/syz/chosen/merged,
    //    and additive Tri JSONL fields are written.
    {
        const auto cfgPath = tmpDir / "tri.toml";
        const auto stageDir = tmpDir / "stage";
        writeTriToml(cfgPath, stageDir, selfExe.string(), "tri");
        bool found = false;
        std::string err;
        Config cfg = loadConfig(cfgPath.string(), tmpDir.string(), found, err);
        require(found && err.empty(), "load mock tri config: " + err);
        EngineSupervisor sup(cfg, 4242);
        require(sup.initialize(err), "supervisor initialize failed: " + err);
        require(sup.fusionMode() == "triumvirate", "fusion mode should be triumvirate");
        require(sup.isready(err), "isready failed: " + err);
        require(sup.ucinewgame(err), "ucinewgame failed: " + err);
        require(sup.setFusionMode("triumvirate", err), "setFusionMode triumvirate failed: " + err);

        GoParams params;
        params.movetime = 200;
        params.white_to_move = true;
        params.move_overhead_ms = 30;
        std::atomic<bool> stop{false};
        SearchResult res = sup.search(params, "position startpos", "testgame", 1, stop);
        require(res.ok, "tri supervisor search failed: " + res.error);
        require(res.bestmove == "d2d4", "tri search expected d2d4, got " + res.bestmove);
        require(res.engineName == "fusion-triumvirate", "tri engineName wrong: " + res.engineName);
        require(res.telemetry.find("w_sf=0.50") != std::string::npos &&
                    res.telemetry.find("w_tri=0.50") != std::string::npos &&
                    res.telemetry.find("tri=1") != std::string::npos &&
                    res.telemetry.find("ranker=0") != std::string::npos &&
                    res.telemetry.find("syz=0") != std::string::npos &&
                    res.telemetry.find("chosen=d2d4") != std::string::npos &&
                    res.telemetry.find("merged=") != std::string::npos,
                "tri telemetry wrong: " + res.telemetry);

        require(sup.loggedRecords() >= 1, "expected disagreement log record");
        auto logFiles = std::filesystem::path(sup.loggerPath());
        std::ifstream in(logFiles);
        std::string firstLine;
        std::getline(in, firstLine);
        require(firstLine.find("\"tri_rank\":1") != std::string::npos &&
                    firstLine.find("\"tri_cp\":40") != std::string::npos &&
                    firstLine.find("\"in_tri\":true") != std::string::npos &&
                    firstLine.find("\"weight_tri\":0.5") != std::string::npos &&
                    firstLine.find("\"tri_available\":true") != std::string::npos &&
                    firstLine.find("\"chosen_move\":\"d2d4\"") != std::string::npos,
                "tri JSONL fields missing: " + firstLine.substr(0, 400));

        // Mode switch back to hybrid (SF only since lc0 disabled): no tri fields.
        require(sup.setFusionMode("hybrid", err), "setFusionMode hybrid failed");
        SearchResult resH = sup.search(params, "position startpos", "testgame", 2, stop);
        require(resH.ok && resH.bestmove == "e2e4", "hybrid search failed after mode switch");
        require(resH.telemetry.find("w_tri=") == std::string::npos &&
                    resH.telemetry.find("w_sf=1.00") != std::string::npos &&
                    resH.telemetry.find("w_lc0=0.00") != std::string::npos,
                "hybrid telemetry changed: " + resH.telemetry);
        require(!sup.setFusionMode("bogus_mode", err), "bogus fusion mode should fail");
        sup.shutdown();
    }

    // 2) Fallback: Triumviratus crashes on go; SF result still succeeds with
    //    Tri weights zeroed and tri=0 in telemetry.
    {
        const auto cfgPath = tmpDir / "tri_crash.toml";
        const auto stageDir = tmpDir / "stage_crash";
        std::filesystem::create_directories(stageDir);
        writeTriToml(cfgPath, stageDir, selfExe.string(), "tri_crash");
        bool found = false;
        std::string err;
        Config cfg = loadConfig(cfgPath.string(), tmpDir.string(), found, err);
        require(found && err.empty(), "load mock tri crash config: " + err);
        EngineSupervisor sup(cfg, 4243);
        require(sup.initialize(err), "crash supervisor initialize failed: " + err);
        GoParams params;
        params.movetime = 200;
        params.white_to_move = true;
        params.move_overhead_ms = 30;
        std::atomic<bool> stop{false};
        SearchResult res = sup.search(params, "position startpos", "crashgame", 1, stop);
        require(res.ok, "crash search should fall back to SF: " + res.error);
        require(res.bestmove == "e2e4", "crash search expected SF move e2e4, got " + res.bestmove);
        require(res.telemetry.find("w_sf=1.00") != std::string::npos &&
                    res.telemetry.find("w_tri=0.00") != std::string::npos &&
                    res.telemetry.find("tri=0") != std::string::npos &&
                    res.telemetry.find("src=stockfish") != std::string::npos,
                "tri crash fallback telemetry wrong: " + res.telemetry);
        sup.shutdown();
    }

    std::filesystem::remove_all(tmpDir, ec);
    std::cout << "SUPERVISOR_TRI_TESTS_PASS" << std::endl;
    return 0;
}
