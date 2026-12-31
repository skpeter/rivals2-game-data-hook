// Isolated host for the real networking worker. No game or UE4SS required.
#include "../native/server.hpp"
#include <iostream>
#include <thread>

int main() {
    Server server;
    std::jthread worker([&](std::stop_token stop){ server.run(stop); });
    std::string line;
    while (std::getline(std::cin,line)) {
        if (line=="status") {
            std::cout << server.status.load() << std::endl;
            continue;
        }
        if (line=="hz") {
            std::cout << collectorHz() << std::endl;
            continue;
        }
        if (line.size() >= 16384) return 2;
        while (!server.feed.publish(line)) std::this_thread::yield();
    }
}
