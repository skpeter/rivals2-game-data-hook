#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <iphlpapi.h>
#include <netlistmgr.h>
#include <wrl/client.h>
#include <algorithm>
#include <filesystem>
#include <list>
#include <optional>
#include <thread>
#include <utility>
#include <vector>
#include "server.hpp"

using Microsoft::WRL::ComPtr;
using namespace std::chrono_literals;
using Clock = Feed::Clock;
extern "C" IMAGE_DOS_HEADER __ImageBase;

namespace {
struct Settings {
    std::string bindIp;
    UINT port, udp;
    bool discovery;
};

std::filesystem::path configPath() {
    wchar_t module[32768];
    auto n = GetModuleFileNameW(reinterpret_cast<HMODULE>(&__ImageBase), module, std::size(module));
    if (!n || n == std::size(module)) return {};
    auto ini = std::filesystem::path(module).parent_path().parent_path() / L"config.ini";
    if (!std::filesystem::is_regular_file(ini)) return {};
    return ini;
}

std::optional<Settings> settings() {
    auto ini = configPath();
    if (ini.empty()) return {};
    auto number = [&](const wchar_t* key) { return GetPrivateProfileIntW(L"network",key,0,ini.c_str()); };
    wchar_t ip[64]{};
    GetPrivateProfileStringW(L"network",L"BindAddress",L"",ip,std::size(ip),ini.c_str());
    char bindIp[64]{};
    if (!WideCharToMultiByte(CP_UTF8,0,ip,-1,bindIp,sizeof(bindIp),nullptr,nullptr)) return {};
    Settings cfg{bindIp,number(L"TcpPort"),number(L"UdpPort"),number(L"Discovery")==1};
    if (cfg.bindIp.empty() || !cfg.port || cfg.port>65535 || !cfg.udp || cfg.udp>65535) return {};
    return cfg;
}

struct Lan {
    unsigned ip, mask; // host byte order
    std::string address;
    bool operator==(const Lan&) const = default;
    bool permits(unsigned peer) const { return (peer & mask) == (ip & mask); }
};

// Require both a Windows Private profile and an RFC1918 local subnet.
std::optional<Lan> chooseLan(const Settings& cfg) {
    if (cfg.bindIp=="127.0.0.1") return Lan{0x7f000001,0xffffffff,"127.0.0.1"};
    ComPtr<INetworkListManager> manager;
    ComPtr<IEnumNetworkConnections> connections;
    if (FAILED(CoCreateInstance(CLSID_NetworkListManager,nullptr,CLSCTX_ALL,IID_PPV_ARGS(&manager))) ||
        FAILED(manager->GetNetworkConnections(&connections))) return {};
    std::vector<GUID> trusted;
    ComPtr<INetworkConnection> connection;
    while (connections->Next(1,connection.ReleaseAndGetAddressOf(),nullptr)==S_OK) {
        ComPtr<INetwork> network;
        NLM_NETWORK_CATEGORY category{};
        GUID id{};
        if (SUCCEEDED(connection->GetAdapterId(&id)) && SUCCEEDED(connection->GetNetwork(&network)) &&
            SUCCEEDED(network->GetCategory(&category)) && category==NLM_NETWORK_CATEGORY_PRIVATE)
            trusted.push_back(id);
    }
    ULONG size=16384;
    std::vector<unsigned char> buffer(size);
    auto adapters = reinterpret_cast<IP_ADAPTER_ADDRESSES*>(buffer.data());
    auto rc = GetAdaptersAddresses(AF_INET,0,nullptr,adapters,&size);
    if (rc==ERROR_BUFFER_OVERFLOW) {
        buffer.resize(size);
        adapters=reinterpret_cast<IP_ADAPTER_ADDRESSES*>(buffer.data());
        rc=GetAdaptersAddresses(AF_INET,0,nullptr,adapters,&size);
    }
    if (rc!=NO_ERROR) return {};
    for (auto* a=adapters; a; a=a->Next) {
        GUID id{};
        if (a->OperStatus!=IfOperStatusUp || ConvertInterfaceLuidToGuid(&a->Luid,&id)!=NO_ERROR ||
            std::find(trusted.begin(),trusted.end(),id)==trusted.end()) continue;
        for (auto* u=a->FirstUnicastAddress; u; u=u->Next) {
            if (u->DadState!=IpDadStatePreferred || u->OnLinkPrefixLength>30) continue;
            auto addr=reinterpret_cast<sockaddr_in*>(u->Address.lpSockaddr)->sin_addr;
            unsigned ip=ntohl(addr.s_addr);
            int minPrefix=(ip>>24)==10 ? 8 : (ip>>20)==0xac1 ? 12 : (ip>>16)==0xc0a8 ? 16 : 33;
            if (u->OnLinkPrefixLength < minPrefix) continue;
            char text[INET_ADDRSTRLEN]{};
            if (!InetNtopA(AF_INET,&addr,text,sizeof(text))) continue;
            if (cfg.bindIp=="auto" || cfg.bindIp==text)
                return Lan{ip,0xffffffffu << (32-u->OnLinkPrefixLength),text};
        }
    }
    return {};
}

struct Socket {
    SOCKET fd;
    explicit Socket(SOCKET s) : fd(s) {
        u_long nonblocking=1;
        if (fd!=INVALID_SOCKET && ioctlsocket(fd,FIONBIO,&nonblocking)!=0) {
            closesocket(fd);
            fd=INVALID_SOCKET;
        }
    }
    Socket(const Socket&)=delete;
    Socket(Socket&& s) noexcept : fd(std::exchange(s.fd,INVALID_SOCKET)) {}
    ~Socket() { if (fd!=INVALID_SOCKET) closesocket(fd); }
    bool bindTo(unsigned ip, UINT port) {
        sockaddr_in addr{};
        addr.sin_family=AF_INET;
        addr.sin_port=htons(static_cast<u_short>(port));
        addr.sin_addr.s_addr=htonl(ip);
        return bind(fd,reinterpret_cast<sockaddr*>(&addr),sizeof(addr))==0;
    }
};

struct Client {
    Socket socket;
    std::string pending;
    size_t offset=0;
    unsigned long long sequence=0;
    Clock::time_point started{};

    bool pump(const Feed::Snapshot& current, Clock::time_point now) {
        // Subscribers send no requests. Detect disconnects and reject incoming data.
        char c;
        int r=recv(socket.fd,&c,1,MSG_PEEK);
        if (r>=0 || WSAGetLastError()!=WSAEWOULDBLOCK) return false;
        if (pending.empty()) {
            if (sequence==current.sequence) return true;
            sequence=current.sequence;
            pending=current.line;
            offset=0;
            started=now;
        }
        if (now-started>1s) return false;
        int n=send(socket.fd,pending.data()+offset,static_cast<int>(pending.size()-offset),0);
        if (n==SOCKET_ERROR) return WSAGetLastError()==WSAEWOULDBLOCK;
        if (n==0) return false;
        offset+=n;
        if (offset==pending.size()) pending.clear();
        return true;
    }
};

void serve(Server& server, const Settings& cfg, const Lan& lan, std::stop_token stop) {
    Socket listener(socket(AF_INET,SOCK_STREAM,IPPROTO_TCP));
    BOOL yes=TRUE;
    setsockopt(listener.fd,SOL_SOCKET,SO_EXCLUSIVEADDRUSE,reinterpret_cast<char*>(&yes),sizeof(yes));
    if (!listener.bindTo(lan.ip,cfg.port) || listen(listener.fd,8)!=0) {
        server.status="TCP bind/listen failed; check port and address";
        return;
    }
    bool advertise=cfg.discovery && lan.ip!=0x7f000001;
    Socket udp(advertise ? socket(AF_INET,SOCK_DGRAM,IPPROTO_UDP) : INVALID_SOCKET);
    if (advertise) {
        advertise=udp.bindTo(lan.ip,0) &&
            setsockopt(udp.fd,SOL_SOCKET,SO_BROADCAST,reinterpret_cast<char*>(&yes),sizeof(yes))==0;
    }
    sockaddr_in target{};
    target.sin_family=AF_INET;
    target.sin_port=htons(static_cast<u_short>(cfg.udp));
    target.sin_addr.s_addr=htonl(lan.ip | ~lan.mask);
    char host[MAX_COMPUTERNAME_LENGTH+1]{};
    DWORD len=sizeof(host);
    GetComputerNameA(host,&len);
    std::string beacon=std::string("roa2_game_data_hook:")+host+":"+lan.address;
    server.status=advertise ? "TCP and UDP ready" : "TCP ready; no discovery";
    Feed::Snapshot current;
    std::list<Client> clients;
    auto nextCheck=Clock::now()+3s, nextBeacon=Clock::now();
    while (!stop.stop_requested()) {
        auto now=Clock::now();
        if (now>=nextCheck) {
            if (chooseLan(cfg)!=lan) { server.status="network changed"; return; }
            nextCheck=now+3s;
        }
        server.feed.read(current);
        bool fresh=current.sequence && now-current.at<2s;
        if (advertise && fresh && now>=nextBeacon) {
            int sent=sendto(udp.fd,beacon.data(),static_cast<int>(beacon.size()),0,
                            reinterpret_cast<sockaddr*>(&target),sizeof(target));
            server.status=sent==SOCKET_ERROR ? "TCP ready; UDP send failed" : "TCP and UDP ready";
            nextBeacon=now+1s;
        }
        sockaddr_in peer{};
        int size=sizeof(peer);
        Socket incoming(accept(listener.fd,reinterpret_cast<sockaddr*>(&peer),&size));
        if (incoming.fd!=INVALID_SOCKET && clients.size()<8 && lan.permits(ntohl(peer.sin_addr.s_addr))) {
            setsockopt(incoming.fd,IPPROTO_TCP,TCP_NODELAY,reinterpret_cast<char*>(&yes),sizeof(yes));
            clients.push_back(Client{std::move(incoming)});
        }
        clients.remove_if([&](Client& client){ return !fresh || !client.pump(current,now); });
        std::this_thread::sleep_for(5ms);
    }
}
}

int collectorHz() {
    auto ini = configPath();
    if (ini.empty()) return 20;
    int hz = GetPrivateProfileIntW(L"collector", L"ExportHz", 20, ini.c_str());
    return hz >= 1 && hz <= 60 ? hz : 20;
}

void Server::run(std::stop_token stop) noexcept {
    WSADATA data{};
    if (WSAStartup(MAKEWORD(2,2),&data)) { status="Winsock setup failed"; return; }
    HRESULT com=CoInitializeEx(nullptr,COINIT_MULTITHREADED);
    try {
        auto cfg=settings();
        if (!cfg) status="missing or invalid config.ini";
        while (cfg && !stop.stop_requested()) {
            auto lan=chooseLan(*cfg);
            if (lan) serve(*this,*cfg,*lan,stop);
            else status="waiting for selected Windows Private IPv4 network";
            for (int i=0; i<60 && !stop.stop_requested(); ++i) std::this_thread::sleep_for(50ms);
        }
    } catch (...) {
        status="network worker stopped unexpectedly";
    }
    if (SUCCEEDED(com)) CoUninitialize();
    WSACleanup();
}
