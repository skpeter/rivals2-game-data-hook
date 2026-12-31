#include <Mod/CppUserModBase.hpp>
#include <LuaMadeSimple/LuaMadeSimple.hpp>
#include <thread>
#include "server.hpp"

using RC::LuaMadeSimple::Lua;

namespace {
Server server;

int publish(const Lua& lua) {
    try {
        if (lua.is_string()) server.feed.publish(lua.get_string());
    } catch (...) {
        // Never unwind a native allocation failure across the Lua boundary.
    }
    lua.set_string(std::string_view(server.status.load()));
    return 1;
}

int exportHz(const Lua& lua) {
    lua.set_integer(collectorHz());
    return 1;
}

class Mod final : public RC::CppUserModBase {
    std::jthread worker;
public:
    Mod() {
        ModName = STR("Rivals2GameData");
        ModVersion = STR("0.1.0");
        register_on_lua_start([](CppUserModBase* base, Lua& lua, Lua&, Lua&, Lua*) {
            lua.register_function("R2Publish", publish);
            lua.register_function("R2ExportHz", exportHz);
            try {
                static_cast<Mod*>(base)->worker = std::jthread([](std::stop_token stop){ server.run(stop); });
            } catch (...) {
                server.status="could not start network worker";
            }
        });
        register_on_lua_stop([](CppUserModBase* base, Lua&, Lua&, Lua&, Lua*) {
            static_cast<Mod*>(base)->worker = std::jthread{};
        });
    }
};
}

extern "C" __declspec(dllexport) RC::CppUserModBase* start_mod() { return new Mod; }
extern "C" __declspec(dllexport) void uninstall_mod(RC::CppUserModBase* mod) { delete mod; }
