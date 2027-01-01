#include "metrics.hpp"
#include <curl/curl.h>
#include <fcntl.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>
#include <cstdlib>
#include <memory>

namespace hl {
constexpr int interval = 7 * 86400;

// Save only the last attempt. A failed request also consumes the weekly budget.
bool reserveAttempt(const std::string &path, std::time_t now, std::atomic<std::time_t> &next) {
    int fd = open(path.c_str(), O_CREAT | O_RDWR | O_NOFOLLOW | O_CLOEXEC, 0600);
    if (fd < 0) return false;
    struct stat info{};
    std::time_t last = 0;
    bool ok = flock(fd, LOCK_EX | LOCK_NB) == 0 && fstat(fd, &info) == 0 &&
        S_ISREG(info.st_mode) && info.st_uid == getuid() && info.st_nlink == 1 &&
        (!info.st_size || (info.st_size == sizeof last &&
            pread(fd, &last, sizeof last, 0) == sizeof last)) &&
        now >= interval && last >= 0;
    if (ok && last > now - interval) {
        if (last <= now) next.store(last + interval);
        ok = false;
    }
    ok = ok &&
        pwrite(fd, &now, sizeof now, 0) == sizeof now && fsync(fd) == 0;
    if (ok) next.store(now + interval);
    close(fd);
    return ok;
}

struct Transfer {
    std::atomic<unsigned> &generation;
    unsigned start;
    std::atomic<std::time_t> &next;
    bool cancelled() const { return start != generation.load(); }
    static int progress(void *ctx, curl_off_t, curl_off_t, curl_off_t, curl_off_t) {
        return static_cast<Transfer *>(ctx)->cancelled();
    }
    static size_t discard(char *, size_t size, size_t n, void *) { return size * n; }
    void post(const std::string &body) {
        auto home = std::getenv("HOME");
        if (!home || *home != '/' || cancelled() ||
            !reserveAttempt(std::string(home) + "/.hlime-metrics-last", std::time(nullptr), next)) return;
        std::unique_ptr<CURL, decltype(&curl_easy_cleanup)> h(curl_easy_init(),curl_easy_cleanup);
        std::unique_ptr<curl_slist, decltype(&curl_slist_free_all)> headers(
            curl_slist_append(nullptr, "Content-Type: application/json"),curl_slist_free_all);
        if (!h || !headers) return;
        if (curl_easy_setopt(h.get(), CURLOPT_URL, HL_METRICS_URL) ||
            curl_easy_setopt(h.get(), CURLOPT_NOSIGNAL, 1L) ||
            curl_easy_setopt(h.get(), CURLOPT_TIMEOUT_MS, 4000L) ||
            curl_easy_setopt(h.get(), CURLOPT_FOLLOWLOCATION, 0L) ||
            curl_easy_setopt(h.get(), CURLOPT_WRITEFUNCTION, discard) ||
            curl_easy_setopt(h.get(), CURLOPT_HTTPHEADER, headers.get()) ||
            curl_easy_setopt(h.get(), CURLOPT_POSTFIELDS, body.c_str()) ||
            curl_easy_setopt(h.get(), CURLOPT_XFERINFOFUNCTION, progress) ||
            curl_easy_setopt(h.get(), CURLOPT_XFERINFODATA, this) ||
            curl_easy_setopt(h.get(), CURLOPT_NOPROGRESS, 0L) || cancelled()) return;
        curl_easy_perform(h.get());
    }
};

Metrics::~Metrics() {
    enable(false);
    if (worker_.joinable()) worker_.join();
}
void Metrics::enable(bool on) {
    on_ = on;
    if (!on) {
        ++generation_;
        sample_ = {};
    }
}
void Metrics::record(int rank, bool sensitive) {
    if (!on_ || sensitive) return;
    auto now = std::time(nullptr);
    if (now < next_ || !sample_.add(rank)) return;
    auto batch = sample_;
    sample_ = {};
    next_ = now + interval;
    try {
        if (worker_.joinable()) worker_.join();
        worker_ = std::thread([this, batch, start = generation_.load()] {
            try { Transfer{generation_, start, next_}.post(batch.json()); } catch (...) {}
        });
    } catch (...) { /* Drop the batch if the worker cannot start. */ }
}
}
