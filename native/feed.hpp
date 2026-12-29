#pragma once
#include <chrono>
#include <mutex>
#include <string>
#include <string_view>

struct Feed {
    using Clock = std::chrono::steady_clock;
    struct Snapshot {
        std::string line;
        Clock::time_point at{};
        unsigned long long sequence = 0;
    };

    bool publish(std::string_view text) {
        if (text.empty() || text.size() >= 16384 || text.find_first_of("\r\n") != text.npos)
            return false;
        std::unique_lock guard(lock, std::try_to_lock);
        if (!guard) return false;
        latest.line.assign(text);
        latest.line.push_back('\n');
        latest.at = Clock::now();
        ++latest.sequence;
        return true;
    }

    bool read(Snapshot& copy) {
        std::lock_guard guard(lock);
        if (latest.sequence == copy.sequence) return false;
        copy = latest;
        return true;
    }
private:
    std::mutex lock;
    Snapshot latest;
};
