#include "metrics.hpp"
#include <filesystem>
#include <iostream>
int main() {
    hl::Metrics metrics;
    metrics.enable(true);
    metrics.record(1, true);
    if (metrics.pending() != 0) return 5;
    metrics.record(1, false);
    if (metrics.pending() != 1) return 6;
    metrics.enable(false);
    metrics.record(2, false);
    if (metrics.pending() != 0) return 7;
    hl::Sample s;
    for (int i=0; i<100; ++i)
        if (s.add(i%5 == 0 ? -1 : i%5 == 1 ? 0 : i%5 == 2 ? 1 : i%5 == 3 ? 4 : 5) != (i==99)) return 1;
    if (s.json() != R"({"first":20,"next4":40,"later":20,"cancel":20})") return 2;
    char path[] = "/tmp/hl-test-XXXXXX";
    if (!mkdtemp(path)) return 3;
    std::string file = std::string(path) + "/last";
    std::atomic<std::time_t> next{0};
    bool ok = hl::reserveAttempt(file, 1000000, next) && !hl::reserveAttempt(file, 999999, next);
    next.store(0);
    ok = ok && !hl::reserveAttempt(file, 1086399, next) && next == 1086400
        && hl::reserveAttempt(file, 1086400, next) && next == 1172800
        && !hl::reserveAttempt(file, 1086400, next);
    std::filesystem::remove_all(path);
    return ok ? 0 : 4;
}
