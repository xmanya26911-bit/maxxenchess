#pragma once

#include "maxxen/fusion.hpp"

#include <string>
#include <vector>

namespace maxxen {

// Loads a MAXXENRANKER 1 MLP weight file and scores fused candidates.
class RankerModel {
public:
    bool load(const std::string& path, std::string& err);
    bool loaded() const { return loaded_; }
    const std::string& path() const { return path_; }
    int inputDim() const { return inputDim_; }
    int hiddenDim() const { return hiddenDim_; }
    int version() const { return version_; }

    bool scoreCandidates(const PositionFeatures& pos,
                         const std::string& positionClass,
                         const std::vector<FusedCandidate>& cands,
                         std::vector<double>& logits) const;

private:
    bool loaded_ = false;
    std::string path_;
    int version_ = 0;
    int inputDim_ = 0;
    int hiddenDim_ = 0;
    std::vector<std::string> features_;
    std::vector<double> W1_;  // row-major [inputDim_ * hiddenDim_]
    std::vector<double> b1_;  // [hiddenDim_]
    std::vector<double> W2_;  // [hiddenDim_]
    std::vector<double> b2_;  // [1]
};

}  // namespace maxxen
