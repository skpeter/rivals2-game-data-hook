#pragma once
#include "feed.hpp"
#include <atomic>
#include <stop_token>

struct Server {
    Feed feed;
    std::atomic<const char*> status{"starting"};
    void run(std::stop_token stop) noexcept;
};

int collectorHz();
