#include "maxxen/fusion.hpp"
#include "maxxen/ranker.hpp"

#include <iostream>
#include <sstream>
#include <string>
#include <vector>

using namespace maxxen;

namespace {

std::vector<std::string> split(const std::string& s, char delim) {
    std::vector<std::string> out;
    std::string cur;
    for (char c : s) {
        if (c == delim) {
            out.push_back(cur);
            cur.clear();
        } else {
            cur.push_back(c);
        }
    }
    out.push_back(cur);
    return out;
}

int parseInt(const std::string& s, int def) {
    if (s.empty() || s == "NA" || s == "null") return def;
    try {
        return std::stoi(s);
    } catch (...) {
        return def;
    }
}

double parseDouble(const std::string& s, double def) {
    if (s.empty() || s == "NA" || s == "null") return def;
    try {
        return std::stod(s);
    } catch (...) {
        return def;
    }
}

int64_t parseInt64(const std::string& s, int64_t def) {
    if (s.empty() || s == "NA" || s == "null") return def;
    try {
        return std::stoll(s);
    } catch (...) {
        return def;
    }
}

}  // namespace

// Stdin lines: <model_path>\t<fen>\t<position_class>\t<cand>;<cand>...
// cand fields (comma-separated):
// move,in_sf,sf_rank,sf_cp,sf_mate,sf_depth,sf_wdl_w,sf_wdl_d,sf_wdl_l,sf_pv_len,
// in_lc0,lc0_rank,lc0_cp,lc0_mate,lc0_wdl_w,lc0_wdl_d,lc0_wdl_l,lc0_visits,
// syz_has,syz_wdl,syz_dtz,lc0_top
int main() {
    RankerModel model;
    std::string loadedPath;
    std::string line;
    while (std::getline(std::cin, line)) {
        if (line.empty()) continue;
        auto cols = split(line, '\t');
        if (cols.size() < 4) {
            std::cerr << "bad line\n";
            return 2;
        }
        const std::string& modelPath = cols[0];
        if (modelPath != loadedPath) {
            std::string err;
            if (!model.load(modelPath, err)) {
                std::cerr << "model load failed: " << err << "\n";
                return 2;
            }
            loadedPath = modelPath;
        }
        std::string err;
        PositionFeatures pos = extractPositionFeatures("position fen " + cols[1], err);
        if (!err.empty()) {
            std::cerr << "pos parse failed: " << err << "\n";
            return 2;
        }
        std::vector<FusedCandidate> cands;
        for (const auto& cs : split(cols[3], ';')) {
            if (cs.empty()) continue;
            auto f = split(cs, ',');
            if (f.size() < 22) {
                std::cerr << "bad cand field count " << f.size() << "\n";
                return 2;
            }
            FusedCandidate c;
            c.move = f[0];
            c.inSf = (parseInt(f[1], 0) != 0);
            c.sfRank = parseInt(f[2], 0);
            int sfCp = parseInt(f[3], -999999);
            c.sfHasCp = (sfCp != -999999);
            c.sfCp = c.sfHasCp ? sfCp : 0;
            int sfMate = parseInt(f[4], -999999);
            c.sfHasMate = (sfMate != -999999);
            c.sfMate = c.sfHasMate ? sfMate : 0;
            c.sfDepth = parseInt(f[5], 0);
            double sw = parseDouble(f[6], 0.5);
            double sd = parseDouble(f[7], 0.5);
            double sl = parseDouble(f[8], 0.5);
            c.sfHasWdl = !(f[6] == "NA");
            c.sfWdl[0] = sw;
            c.sfWdl[1] = sd;
            c.sfWdl[2] = sl;
            int pvLen = parseInt(f[9], 0);
            for (int i = 0; i < pvLen; ++i) c.sfPv.push_back("e2e4");
            c.inLc0 = (parseInt(f[10], 0) != 0);
            c.lc0Rank = parseInt(f[11], 0);
            int lcCp = parseInt(f[12], -999999);
            c.lc0HasCp = (lcCp != -999999);
            c.lc0Cp = c.lc0HasCp ? lcCp : 0;
            int lcMate = parseInt(f[13], -999999);
            c.lc0HasMate = (lcMate != -999999);
            c.lc0Mate = c.lc0HasMate ? lcMate : 0;
            double lw = parseDouble(f[14], 0.5);
            double ld = parseDouble(f[15], 0.5);
            double ll = parseDouble(f[16], 0.5);
            c.lc0HasWdl = !(f[14] == "NA");
            c.lc0Wdl[0] = lw;
            c.lc0Wdl[1] = ld;
            c.lc0Wdl[2] = ll;
            c.lc0Visits = parseInt64(f[17], 0);
            c.syzHas = (parseInt(f[18], 0) != 0);
            c.syzWdl = parseInt(f[19], 0);
            c.syzDtz = parseInt(f[20], 0);
            c.lc0Top = (parseInt(f[21], 0) != 0);
            cands.push_back(c);
        }
        std::vector<double> logits;
        if (!model.scoreCandidates(pos, cols[2], cands, logits)) {
            std::cerr << "scoring failed\n";
            return 2;
        }
        for (size_t i = 0; i < logits.size(); ++i) {
            if (i) std::cout << ' ';
            std::cout.precision(12);
            std::cout << logits[i];
        }
        std::cout << '\n';
    }
    return 0;
}
