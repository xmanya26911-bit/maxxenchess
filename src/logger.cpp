#include "maxxen/logger.hpp"

#include <array>
#include <cstring>
#include <filesystem>
#include <iomanip>
#include <sstream>

namespace maxxen {

namespace {

// Minimal SHA-256 implementation (FIPS 180-4) for hashing baselines.lock.
class Sha256 {
public:
    void update(const uint8_t* data, size_t len) {
        totalLen_ += len;
        while (len > 0) {
            size_t take = std::min<size_t>(64 - bufLen_, len);
            std::memcpy(buf_ + bufLen_, data, take);
            bufLen_ += take;
            data += take;
            len -= take;
            if (bufLen_ == 64) {
                processBlock(buf_);
                bufLen_ = 0;
            }
        }
    }

    std::string finishHex() {
        uint64_t bitLen = totalLen_ * 8;
        uint8_t pad = 0x80;
        update(&pad, 1);
        uint8_t zero = 0x00;
        while (bufLen_ != 56) update(&zero, 1);
        uint8_t lenBytes[8];
        for (int i = 0; i < 8; ++i) lenBytes[i] = static_cast<uint8_t>((bitLen >> (56 - i * 8)) & 0xFF);
        update(lenBytes, 8);
        std::ostringstream oss;
        oss << std::hex << std::setfill('0');
        for (uint32_t v : state_) oss << std::setw(8) << v;
        return oss.str();
    }

private:
    static uint32_t rotr(uint32_t x, int n) { return (x >> n) | (x << (32 - n)); }

    void processBlock(const uint8_t block[64]) {
        static const uint32_t k[64] = {
            0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
            0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
            0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
            0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
            0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
            0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
            0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
            0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2};

        uint32_t w[64];
        for (int i = 0; i < 16; ++i) {
            w[i] = (static_cast<uint32_t>(block[i * 4]) << 24) |
                   (static_cast<uint32_t>(block[i * 4 + 1]) << 16) |
                   (static_cast<uint32_t>(block[i * 4 + 2]) << 8) |
                   static_cast<uint32_t>(block[i * 4 + 3]);
        }
        for (int i = 16; i < 64; ++i) {
            uint32_t s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >> 3);
            uint32_t s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >> 10);
            w[i] = w[i - 16] + s0 + w[i - 7] + s1;
        }

        uint32_t a = state_[0], b = state_[1], c = state_[2], d = state_[3];
        uint32_t e = state_[4], f = state_[5], g = state_[6], h = state_[7];
        for (int i = 0; i < 64; ++i) {
            uint32_t S1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
            uint32_t ch = (e & f) ^ ((~e) & g);
            uint32_t temp1 = h + S1 + ch + k[i] + w[i];
            uint32_t S0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
            uint32_t maj = (a & b) ^ (a & c) ^ (b & c);
            uint32_t temp2 = S0 + maj;
            h = g; g = f; f = e; e = d + temp1;
            d = c; c = b; b = a; a = temp1 + temp2;
        }
        state_[0] += a; state_[1] += b; state_[2] += c; state_[3] += d;
        state_[4] += e; state_[5] += f; state_[6] += g; state_[7] += h;
    }

    std::array<uint32_t, 8> state_ = {0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
                                      0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};
    uint8_t buf_[64]{};
    size_t bufLen_ = 0;
    uint64_t totalLen_ = 0;
};

std::string jsonEscape(const std::string& s) {
    std::ostringstream oss;
    for (unsigned char c : s) {
        switch (c) {
            case '"': oss << "\\\""; break;
            case '\\': oss << "\\\\"; break;
            case '\b': oss << "\\b"; break;
            case '\f': oss << "\\f"; break;
            case '\n': oss << "\\n"; break;
            case '\r': oss << "\\r"; break;
            case '\t': oss << "\\t"; break;
            default:
                if (c < 0x20) {
                    oss << "\\u" << std::hex << std::setw(4) << std::setfill('0') << static_cast<int>(c) << std::dec;
                } else {
                    oss << static_cast<char>(c);
                }
        }
    }
    return oss.str();
}

void writeNullableInt(std::ostringstream& oss, bool present, int64_t val) {
    if (present) oss << val;
    else oss << "null";
}

void writeStringArray(std::ostringstream& oss, const std::vector<std::string>& arr) {
    oss << '[';
    for (size_t i = 0; i < arr.size(); ++i) {
        if (i) oss << ',';
        oss << '"' << jsonEscape(arr[i]) << '"';
    }
    oss << ']';
}

}  // namespace

DisagreementLogger::~DisagreementLogger() {
    close();
}

std::string DisagreementLogger::sha256FileHex(const std::string& path) {
    std::ifstream in(path, std::ios::binary);
    if (!in.is_open()) return "";
    Sha256 sha;
    char buf[8192];
    while (in) {
        in.read(buf, sizeof(buf));
        std::streamsize n = in.gcount();
        if (n > 0) sha.update(reinterpret_cast<const uint8_t*>(buf), static_cast<size_t>(n));
    }
    return sha.finishHex();
}

bool DisagreementLogger::open(const std::string& logPath, const std::string& engineLockHash, std::string& err) {
    std::lock_guard<std::mutex> lk(mutex_);
    path_ = logPath;
    engineLockHash_ = engineLockHash;
    std::error_code ec;
    std::filesystem::path p(logPath);
    if (p.has_parent_path()) std::filesystem::create_directories(p.parent_path(), ec);
    out_.open(logPath, std::ios::out | std::ios::app);
    if (!out_.is_open()) {
        err = "failed to open logger file: " + logPath;
        return false;
    }
    return true;
}

bool DisagreementLogger::logDecision(const FusionDecision& dec,
                                     const std::string& gameId,
                                     int recordIndex,
                                     int timeBudgetMs) {
    std::lock_guard<std::mutex> lk(mutex_);
    if (!out_.is_open()) return false;

    std::ostringstream oss;
    std::string recordId = gameId + "_r" + std::to_string(recordIndex);
    oss << "{\"schema_version\":1"
        << ",\"record_id\":\"" << jsonEscape(recordId) << "\""
        << ",\"game_id\":\"" << jsonEscape(gameId) << "\""
        << ",\"ply\":" << dec.pos.ply
        << ",\"fen\":\"" << jsonEscape(dec.pos.fen) << "\""
        << ",\"phase\":\"" << jsonEscape(dec.positionClass) << "\""
        << ",\"is_disagreement\":" << (dec.disagreement ? "true" : "false")
        << ",\"disagreement_reason\":\"" << jsonEscape(dec.disagreementReason) << "\""
        << ",\"engine_lock_hash\":\"" << jsonEscape(engineLockHash_) << "\""
        << ",\"time_budget_ms\":" << timeBudgetMs
        << ",\"candidates\":[";

    for (size_t i = 0; i < dec.merged.size(); ++i) {
        const auto& c = dec.merged[i];
        if (i) oss << ',';
        oss << "{\"move_uci\":\"" << jsonEscape(c.move) << "\"";
        oss << ",\"sf19_rank\":";
        writeNullableInt(oss, c.inSf, c.sfRank);
        oss << ",\"sf19_cp\":";
        writeNullableInt(oss, c.inSf && c.sfHasCp, c.sfCp);
        oss << ",\"sf19_mate\":";
        writeNullableInt(oss, c.inSf && c.sfHasMate, c.sfMate);
        oss << ",\"sf19_depth\":";
        writeNullableInt(oss, c.inSf, c.sfDepth);
        oss << ",\"sf19_wdl\":";
        if (c.inSf && c.sfHasWdl) {
            oss.setf(std::ios::fixed);
            oss.precision(6);
            oss << '[' << c.sfWdl[0] << ',' << c.sfWdl[1] << ',' << c.sfWdl[2] << ']';
            oss.unsetf(std::ios::fixed);
        } else {
            oss << "null";
        }
        oss << ",\"sf19_pv\":";
        if (c.inSf && !c.sfPv.empty()) writeStringArray(oss, c.sfPv);
        else oss << "null";
        oss << ",\"lc0_rank\":";
        writeNullableInt(oss, c.inLc0, c.lc0Rank);
        oss << ",\"lc0_policy\":null";
        oss << ",\"lc0_q\":";
        if (c.inLc0) {
            oss.setf(std::ios::fixed);
            oss.precision(6);
            oss << c.lc0Q;
            oss.unsetf(std::ios::fixed);
        } else {
            oss << "null";
        }
        oss << ",\"lc0_cp\":";
        writeNullableInt(oss, c.inLc0 && c.lc0HasCp, c.lc0Cp);
        oss << ",\"lc0_mate\":";
        writeNullableInt(oss, c.inLc0 && c.lc0HasMate, c.lc0Mate);
        oss << ",\"lc0_depth\":";
        writeNullableInt(oss, c.inLc0, c.lc0Depth);
        oss << ",\"lc0_wdl\":";
        if (c.inLc0 && c.lc0HasWdl) {
            oss.setf(std::ios::fixed);
            oss.precision(6);
            oss << '[' << c.lc0Wdl[0] << ',' << c.lc0Wdl[1] << ',' << c.lc0Wdl[2] << ']';
            oss.unsetf(std::ios::fixed);
        } else {
            oss << "null";
        }
        oss << ",\"lc0_visits\":";
        writeNullableInt(oss, c.inLc0, c.lc0Visits);
        oss << ",\"tri_rank\":";
        writeNullableInt(oss, c.inTri, c.triRank);
        oss << ",\"tri_cp\":";
        writeNullableInt(oss, c.inTri && c.triHasCp, c.triCp);
        oss << ",\"tri_mate\":";
        writeNullableInt(oss, c.inTri && c.triHasMate, c.triMate);
        oss << ",\"tri_depth\":";
        writeNullableInt(oss, c.inTri, c.triDepth);
        oss << ",\"tri_nodes\":";
        writeNullableInt(oss, c.inTri, c.triNodes);
        oss << ",\"tri_wdl\":";
        if (c.inTri && c.triHasWdl) {
            oss.setf(std::ios::fixed);
            oss.precision(6);
            oss << '[' << c.triWdl[0] << ',' << c.triWdl[1] << ',' << c.triWdl[2] << ']';
            oss.unsetf(std::ios::fixed);
        } else {
            oss << "null";
        }
        oss << ",\"tri_pv\":";
        if (c.inTri && !c.triPv.empty()) writeStringArray(oss, c.triPv);
        else oss << "null";
        oss.setf(std::ios::fixed);
        oss.precision(6);
        oss << ",\"tri_score\":" << c.triScore;
        oss.unsetf(std::ios::fixed);
        oss << ",\"in_tri\":" << (c.inTri ? "true" : "false");
        oss << ",\"syzygy_wdl\":";
        writeNullableInt(oss, c.syzHas, c.syzWdl);
        oss << ",\"syzygy_dtz\":";
        writeNullableInt(oss, c.syzHas, c.syzDtz);
        oss << ",\"tactical_flags\":";
        if (!c.tacticalFlags.empty()) writeStringArray(oss, c.tacticalFlags);
        else oss << "null";
        oss.setf(std::ios::fixed);
        oss.precision(6);
        oss << ",\"fused_score\":" << c.fusedScore;
        oss << ",\"ranker_logit\":" << c.rankerLogit;
        oss << ",\"ranker_prob\":" << c.rankerProb;
        oss.unsetf(std::ios::fixed);
        oss << ",\"ranker_used\":" << (c.rankerUsed ? "true" : "false");
        oss << "}";
    }

    oss << "],\"fusion\":{\"engine_source\":\"" << jsonEscape(dec.engineSource) << "\""
        << ",\"chosen_move\":\"" << jsonEscape(dec.bestmove) << "\""
        << ",\"weight_sf\":" << dec.weightSf
        << ",\"weight_tri\":" << dec.weightTri
        << ",\"tri_available\":" << (dec.triAvailable ? "true" : "false")
        << ",\"weight_lc0\":" << dec.weightLc0
        << ",\"ranker_weight\":" << dec.rankerWeight
        << ",\"ranker_used\":" << (dec.rankerUsed ? "true" : "false")
        << ",\"syzygy_used\":" << (dec.syzygyUsed ? "true" : "false")
        << ",\"merged_count\":" << dec.merged.size()
        << "}}\n";

    out_ << oss.str();
    out_.flush();
    ++recordCount_;
    return out_.good();
}

void DisagreementLogger::close() {
    std::lock_guard<std::mutex> lk(mutex_);
    if (out_.is_open()) {
        out_.flush();
        out_.close();
    }
}

}  // namespace maxxen
