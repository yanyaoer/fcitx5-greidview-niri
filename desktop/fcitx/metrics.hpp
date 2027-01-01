#pragma once
#include <array>
#include <atomic>
#include <ctime>
#include <string>
#include <thread>

namespace hl {
struct Sample {
    std::array<unsigned, 4> counts{};
    unsigned size = 0;
    // -1 is explicit Escape. All other values are zero-based candidate ranks.
    bool add(int rank) {
        ++counts[rank < 0 ? 3 : rank == 0 ? 0 : rank <= 4 ? 1 : 2];
        return ++size == 100;
    }
    std::string json() const {
        return "{\"first\":" + std::to_string(counts[0]) +
               ",\"next4\":" + std::to_string(counts[1]) +
               ",\"later\":" + std::to_string(counts[2]) +
               ",\"cancel\":" + std::to_string(counts[3]) + "}";
    }
};

bool reserveAttempt(const std::string &path, std::time_t now, std::atomic<std::time_t> &next);
class Metrics {
public:
    ~Metrics();
    void enable(bool on);
    void record(int rank, bool sensitive);
#ifdef HL_METRICS_TEST
    unsigned pending() const { return sample_.size; }
#endif
private:
    Sample sample_;
    bool on_ = false;
    std::atomic<std::time_t> next_{0};
    std::atomic<unsigned> generation_{0};
    std::thread worker_;
};
}
