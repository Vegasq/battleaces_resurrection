#pragma once
#include "secure_bridge.hpp"
#include "dedicated_wire.hpp"
#include "public_wire.hpp"
#include "online_frame_clock.hpp"
#include "original_command_scheduling.hpp"
#include "settings_connection.hpp"
// Experimental loopback transport. All IL2CPP work stays on Unity's main thread.
namespace ba_lan {
using ba::Obj; using ba_local::Root;
using Bytes=std::vector<unsigned char>;
static SOCKET socketValue=INVALID_SOCKET;
static bool secureMode() {static const bool enabled=!ba::argument(L"-secure-transport-socket=","").empty();return enabled;}
static unsigned secureVersion() {
    static const unsigned version=[]() {
        const auto value=ba::argument(L"-secure-transport-version=","1");
        if(value!="1" && value!="2")throw std::runtime_error("Unsupported private transport version");
        return value=="2"?2u:1u;
    }();return version;
}
static ba_secure::Channel& secureChannel() {
    // Process-lifetime owner: do not invoke Winsock teardown under DllMain's
    // loader lock. Session closes are explicit and the OS reaps the final handle.
    static auto* channel=new ba_secure::Channel();return *channel;
}
static bool connecting=false, welcomed=false, stopped=false, worldReady=false, running=false;
static bool winsockStarted=false,peerClosed=false,submittedFirst=false,helloSent=false;
static ULONGLONG connectStarted=0;
static std::string failureReason;
static Bytes rx,tx,bootstrap;
static Bytes dedicatedDeck;
static bool lobbyReady=false;
static bool matchEnded=false;
static bool publicMatch=false; // variable-count input frames, shared with Custom teams
static unsigned customTeamMode=0;
static bool customCoopAvailable=false;
static std::vector<Bytes> publicIdentities;
static std::string dedicatedMatchId;
static size_t txPosition=0;
struct QueuedFrame {Bytes payload;uint64_t receivedUs;};
static std::deque<QueuedFrame> frames;
struct LocalFrameTiming {int frame;uint64_t submittedUs;};
static std::optional<LocalFrameTiming> localFrameTiming;
static ba_client_status::Latency latency;
static int nextFrame=0;
static ba_original_commands::State originalCommands;
static Bytes originalWelcome;
struct DeferredCommunity {unsigned char type;Bytes payload;};
static std::deque<DeferredCommunity> originalDeferred;
static size_t originalDeferredBytes=0;
static bool originalCommandScheduling() {
    static const bool enabled=ba::flag(L"-original-command-scheduling-experimental");return enabled;
}
static bool originalCommandMatch(){return originalCommandScheduling() && originalCommands.assigned();}
static void resetOriginalCommandMatch(){originalCommands.clearMatch();}
static void originalOutputReady(Obj server);
// Native simulation output is a replaceable single slot. Admit only one
// unpresented frame and pace its consumption, allowing the worker to finish
// ahead of the next presentation deadline without overwriting prior output.
static ba_online_frame_clock::MicrosecondClock presentationClock;
static bool backlogRecoveryEnabled() {
    static const bool enabled=ba::flag(L"-online-backlog-recovery");
    return enabled;
}
static bool paceNativeFrames() {return ba::dedicated();}
static uint64_t presentationNowUs() {
    uint64_t value=0;
    return ba_frame_timing::timestampMicros(value)?value:GetTickCount64()*1000;
}
static bool presentationActive(Obj simulation) {
    Obj server=ba_local::server();
    return paceNativeFrames() && running && !stopped && worldReady &&
        !ba_client::replayWorld() && ba_local::isTarget(server) &&
        ba::read<Obj>(server,0x140)==simulation;
}
static unsigned inputWindow=0;
static uint64_t bootstrapHash=0;
static FILE* receipts=nullptr;
static void closeReceipts() {if(receipts){fclose(receipts);receipts=nullptr;}ba_frame_timing::flush();}
static void recordReceipt(int frame,int actions,int sim,const char* digest) {
    if(!ba::dedicated() || !ba::flag(L"-lan-audit"))return;
    if(dedicatedMatchId.empty())throw std::runtime_error("receipt match ID missing");
    if(!receipts) {
        wchar_t filename[32768],suffix[160];GetModuleFileNameW(ba::module,filename,32768);
        wchar_t* slash=wcsrchr(filename,L'\\');if(!slash)throw std::runtime_error("receipt module path");*(slash+1)=0;
        swprintf_s(suffix,L"investigation\\runtime\\dedicated-receipts-%lu-%hs.tsv",GetCurrentProcessId(),dedicatedMatchId.c_str());wcscat_s(filename,suffix);
        receipts=_wfsopen(filename,L"a",_SH_DENYNO);if(!receipts)throw std::runtime_error("receipt output unavailable");
        fprintf(receipts,"pid\tmatch\tframe\tactions\tsim\tsha256\n");
    }
    fprintf(receipts,"%lu\t%s\t%d\t%d\t%d\t%s\n",GetCurrentProcessId(),dedicatedMatchId.c_str(),frame,actions,sim,digest);fflush(receipts);
}
static void closeSocket() {
    customCoopAvailable=false;
    originalCommands.disconnect();originalWelcome.clear();originalDeferred.clear();originalDeferredBytes=0;
    latency={};
    localFrameTiming.reset();
    if(secureMode())secureChannel().end();
    if(socketValue!=INVALID_SOCKET){closesocket(socketValue);socketValue=INVALID_SOCKET;}
    connecting=false;helloSent=false;
    if(winsockStarted){WSACleanup();winsockStarted=false;}
}
static void saveReceivedBootstrap(const Bytes& data) {
    wchar_t path[32768],suffix[128];GetModuleFileNameW(ba::module,path,32768);wchar_t* slash=wcsrchr(path,L'\\');if(slash)*(slash+1)=0;
    swprintf_s(suffix,L"investigation\\runtime\\lan-bootstrap-%lu.pb.gz",GetCurrentProcessId());wcscat_s(path,suffix);
    FILE* evidence=_wfsopen(path,L"wb",_SH_DENYNO);
    if(!evidence)throw std::runtime_error("client bootstrap evidence file unavailable");
    size_t written=fwrite(data.data(),1,data.size(),evidence);fclose(evidence);
    if(written!=data.size())throw std::runtime_error("client bootstrap evidence write incomplete");
    // Keep the legacy latest capture and an immutable per-match capture. A
    // second match in the same process must not erase the first bootstrap.
    if(!dedicatedMatchId.empty()) {
        wchar_t* end=wcsrchr(path,L'\\');if(end)*(end+1)=0;
        swprintf_s(suffix,L"dedicated-bootstrap-%lu-%hs.pb.gz",GetCurrentProcessId(),dedicatedMatchId.c_str());wcscat_s(path,suffix);
        evidence=_wfsopen(path,L"wb",_SH_DENYNO);
        if(!evidence)throw std::runtime_error("per-match bootstrap evidence file unavailable");
        written=fwrite(data.data(),1,data.size(),evidence);fclose(evidence);
        if(written!=data.size())throw std::runtime_error("per-match bootstrap evidence write incomplete");
    }
}
static std::array<unsigned char,32> sha(const Bytes& bytes) {
    BCRYPT_ALG_HANDLE alg=nullptr; BCRYPT_HASH_HANDLE hash=nullptr;
    std::array<unsigned char,32> result{};
    if(BCryptOpenAlgorithmProvider(&alg,BCRYPT_SHA256_ALGORITHM,nullptr,0)<0)throw std::runtime_error("SHA256 provider failed");
    if(BCryptCreateHash(alg,&hash,nullptr,0,nullptr,0,0)<0){BCryptCloseAlgorithmProvider(alg,0);throw std::runtime_error("SHA256 create failed");}
    NTSTATUS status=BCryptHashData(hash,const_cast<PUCHAR>(bytes.data()),static_cast<ULONG>(bytes.size()),0);
    if(status>=0)status=BCryptFinishHash(hash,result.data(),32,0);
    BCryptDestroyHash(hash); BCryptCloseAlgorithmProvider(alg,0);
    if(status<0)throw std::runtime_error("SHA256 failed");return result;
}
static uint32_t u32(const Bytes& b,size_t at) {
    if(at+4>b.size())throw std::runtime_error("short LAN frame");uint32_t n;memcpy(&n,b.data()+at,4);return n;
}
static void append32(Bytes& b,uint32_t n) { const unsigned char* p=reinterpret_cast<unsigned char*>(&n);b.insert(b.end(),p,p+4); }
static void send(unsigned char type,const Bytes& payload={}) {
    if(stopped || payload.size()>1024*1024 || tx.size()-txPosition>2*1024*1024)throw std::runtime_error("LAN send queue limit");
    if(txPosition){tx.erase(tx.begin(),tx.begin()+txPosition);txPosition=0;}
    append32(tx,static_cast<uint32_t>(payload.size()+1));tx.push_back(type);tx.insert(tx.end(),payload.begin(),payload.end());
}
static void fail(const char* where,const std::exception& e) {
    if(ba_client::optionalFailure(where,e))return;
    failureReason=e.what();
    stopped=true;running=false;closeSocket();
    ba_local::fail(where,e);
}
static Bytes arrayBytes(Obj array) {
    if(!array)throw std::runtime_error("null managed byte array");
    size_t length=ba::api<uintptr_t(*)(Obj)>("il2cpp_array_length")(array);
    if(length>1024*1024)throw std::runtime_error("LAN protobuf too large");
    auto p=static_cast<unsigned char*>(array)+32;return Bytes(p,p+length);
}
static Obj byteArray(const Bytes& bytes) {
    Obj array=ba::api<Obj(*)(Obj,uintptr_t)>("il2cpp_array_new")(ba::find_class("System","Byte"),bytes.size());
    if(!array)throw std::runtime_error("byte array allocation failed");
    if(!bytes.empty())memcpy(static_cast<unsigned char*>(array)+32,bytes.data(),bytes.size());return array;
}
static Bytes serialize(Obj message) {
    void* args[]={message};Root bytes(ba::invoke(ba::find_class("Google.Protobuf","MessageExtensions"),nullptr,"ToByteArray",1,args));return arrayBytes(bytes.get());
}
static Obj byteString(const Bytes& bytes) {
    Root array(byteArray(bytes));int offset=0,length=static_cast<int>(bytes.size());void* args[]={array.get(),&offset,&length};
    return ba::invoke(ba::find_class("Google.Protobuf","ByteString"),nullptr,"CopyFrom",3,args);
}
static Obj parse(const char* type,const Bytes& bytes) {
    Root output(ba::make("GamePb",type)),array(byteArray(bytes));
    Obj selected=nullptr;void* iterator=nullptr;
    Obj k=ba::find_class("Google.Protobuf","MessageExtensions");
    while(Obj m=ba::api<Obj(*)(Obj,void**)>("il2cpp_class_get_methods")(k,&iterator)) {
        if(strcmp(ba::api<const char*(*)(Obj)>("il2cpp_method_get_name")(m),"MergeFrom") || ba::api<uint32_t(*)(Obj)>("il2cpp_method_get_param_count")(m)!=2)continue;
        Obj pt=ba::api<Obj(*)(Obj,uint32_t)>("il2cpp_method_get_param")(m,1);
        Obj pc=ba::api<Obj(*)(Obj)>("il2cpp_class_from_type")(pt);
        if(pc==ba::klass(array.get())){selected=m;break;}
    }
    if(!selected)throw std::runtime_error("MergeFrom(IMessage,byte[]) unavailable");
    void* args[]={output.get(),array.get()};ba_local::invokeMethod(selected,nullptr,args);return output.get();
}
static std::string authenticatedProfile() {
    if(secureMode() && secureVersion()==2)return secureChannel().profile();
    const int slot=ba::community()?255:ba::requestedLanSlot();
    return ba::argument(L"-player-id=",slot==255?"":(slot?"player1":"player0"));
}
static void connect() {
    ba_original_commands::validateContext(originalCommandScheduling(),ba::unified(),
        secureMode() && secureVersion()==2,ba::community() && ba::dedicated());
    connectStarted=GetTickCount64();helloSent=false;
    std::string endpoint=ba::argument(L"-dedicated-server=","127.0.0.1:47622");
    if(secureMode()) {
        if(!ba::dedicated())throw std::runtime_error("Secure transport requires the dedicated adapter");
        auto& channel=secureChannel();
        if(!channel.attached()) {
            const std::string value=ba::argument(L"-secure-transport-socket=","");
            if(value.empty() || value.size()>20 || value.find_first_not_of("0123456789")!=std::string::npos)
                throw std::runtime_error("Invalid secure transport handle argument");
            char* end=nullptr;const unsigned long long handle=_strtoui64(value.c_str(),&end,10);
            if(!end || *end)throw std::runtime_error("Invalid secure transport handle argument");
            const bool status=ba::flag(L"-client-status");
            channel.attach(static_cast<uintptr_t>(handle),secureVersion(),status);
            if(status)ba::log("Public client connection details enabled BA_RESURRECTION_CLIENT_STATUS_V1");
        }
        channel.begin();connecting=false;
        ba::log("Secure transport ABI %s; invite remains in parent process",secureVersion()==2?
            "BA_RESURRECTION_TLS_BRIDGE_V2":"BA_RESURRECTION_TLS_BRIDGE_V1");
    } else {
    WSADATA data{};if(WSAStartup(MAKEWORD(2,2),&data))throw std::runtime_error("WSAStartup failed");winsockStarted=true;
    socketValue=socket(AF_INET,SOCK_STREAM,IPPROTO_TCP);if(socketValue==INVALID_SOCKET)throw std::runtime_error("LAN socket failed");
    u_long nonblocking=1;if(ioctlsocket(socketValue,FIONBIO,&nonblocking))throw std::runtime_error("LAN nonblocking mode failed");
    BOOL yes=TRUE;setsockopt(socketValue,IPPROTO_TCP,TCP_NODELAY,reinterpret_cast<char*>(&yes),sizeof(yes));
    size_t colon=endpoint.rfind(':');if(colon==std::string::npos)throw std::runtime_error("server address must be IPv4:port");
    std::string host=endpoint.substr(0,colon);int port=atoi(endpoint.substr(colon+1).c_str());
    sockaddr_in address{};address.sin_family=AF_INET;address.sin_port=htons(static_cast<u_short>(port));
    if(port<1 || port>65535 || InetPtonA(AF_INET,host.c_str(),&address.sin_addr)!=1)throw std::runtime_error("server address must be IPv4:port");
    int r=::connect(socketValue,reinterpret_cast<sockaddr*>(&address),sizeof(address));
    if(r==SOCKET_ERROR && WSAGetLastError()!=WSAEWOULDBLOCK)throw std::runtime_error("loopback relay connection failed");
    connecting=r==SOCKET_ERROR;
    }
}
static void sendHello() {
    static const char* hex="e59d08c01479b27404778048d7e13546dbf3771f6b3912744c7c2bdf80c4e758";
    const int requestedSlot=ba::community()?255:ba::requestedLanSlot();
    Bytes hello;if(ba::dedicated()){hello.push_back(ba_wire::protocol);hello.push_back(0);}hello.push_back(static_cast<unsigned char>(requestedSlot));
    for(int i=0;i<32;++i){unsigned value=0;sscanf_s(hex+2*i,"%2x",&value);hello.push_back(static_cast<unsigned char>(value));}
    if(ba::dedicated()) {
        const char* sim="107bb83dc416a16492277392c50104660e34c48911345ae2e0d5afe3929a07fb";
        for(int i=0;i<32;++i){unsigned value=0;sscanf_s(sim+2*i,"%2x",&value);hello.push_back(static_cast<unsigned char>(value));}
        std::string profile=authenticatedProfile();
        if(profile.empty())throw std::runtime_error("server-assigned seat requires a stable player identity");
        std::string values[]={profile,ba::argument(L"-player-name=",requestedSlot==1?"Player2":"Player1"),ba::community()?"community":ba::argument(L"-room=","local")};
        for(const auto& value:values){if(value.size()>128)throw std::runtime_error("dedicated hello value too long");hello.push_back(static_cast<unsigned char>(value.size()));hello.push_back(0);hello.insert(hello.end(),value.begin(),value.end());}
    }
    // Online rating negotiation is independent of local practice map resources.
    if(ba::dedicated()){
        append32(hello,ba::community() && ba::unified()?ba_community_wire::teamRevision:
            secureMode()?ba_client_status::latencyRevision:ba_client_compat::revision);
        const std::string package=ba_client_compat::packageVersion;
        hello.push_back(static_cast<unsigned char>(package.size()));hello.push_back(0);
        hello.insert(hello.end(),package.begin(),package.end());
        ba::log("Dedicated release %s",ba_client_compat::packageMarker);
    }
    if(ba::community())hello.insert(hello.begin(),{2,0});
    send(ba::community()?40:ba::dedicated()?21:1,hello);helloSent=true;
    ba::log("LAN connecting to %s requested slot %d protocol=%d transport=%s",ba::argument(L"-dedicated-server=","127.0.0.1:47622").c_str(),requestedSlot,ba::dedicated()?ba_wire::protocol:1,secureMode()?"private-TLS-bridge":"development-TCP");
    if(ba::dedicated())ba::log("Dedicated wire ABI BA_RESURRECTION_GAME_PROTOCOL_3");
}
static void flushOutgoing() {
    while(txPosition<tx.size()) {
        int n=secureMode()?secureChannel().send(reinterpret_cast<const char*>(tx.data()+txPosition),static_cast<int>(tx.size()-txPosition)):
            ::send(socketValue,reinterpret_cast<const char*>(tx.data()+txPosition),static_cast<int>(tx.size()-txPosition),0);
        if(n==SOCKET_ERROR){if(secureMode() || WSAGetLastError()==WSAEWOULDBLOCK)break;throw std::runtime_error("LAN send failed");}
        if(n<=0)throw std::runtime_error("LAN send closed");txPosition+=n;
    }
    if(txPosition==tx.size()){tx.clear();txPosition=0;}
}
static void originalHeartbeat() {
    if(!originalCommandMatch() || stopped || matchEnded || (ba::community() && ba_community::abortPending))return;
    const auto now=GetTickCount64();
    if(auto payload=originalCommands.heartbeat(now)) {
        send(ba_original_commands::heartbeat,*payload);
        ba::log("Original command heartbeat: match=%s lastApplied=%d sendTick=%llu",
            originalCommands.match().c_str(),originalCommands.lastApplied(),static_cast<unsigned long long>(now));
    }
}
static void communityMessage(unsigned char type,const Bytes& payload) {
    if(type==41 && originalCommandScheduling()) {
        originalCommands.request();originalWelcome=payload;
        send(ba_original_commands::negotiate,ba_original_commands::negotiation());
        ba::log("Original command scheduling requested: version=1 capability=2 custom1v1=1 publicModes=1,2,5 BA_RESURRECTION_ORIGINAL_COMMAND_SCHEDULING_V1 BA_RESURRECTION_SERVER_AI_COMMAND_SCHEDULING_V1");
        return; // Native matchmaking callbacks cannot run until the host ACKs.
    }
    if(originalCommands.pending()) {
        if(originalDeferred.size()>=64 || originalDeferredBytes+payload.size()>1024*1024)
            throw std::runtime_error("original command negotiation deferred queue limit");
        originalDeferred.push_back({type,payload});originalDeferredBytes+=payload.size();return;
    }
    ba_community::receive(type,payload);if(type==41)ba_client_compat::state.accepted();
}
static bool online() {return ba::community()?ba_community::online:welcomed;}
static bool probeLatency() {
    if(!latency.available || !online())return false;
    const auto now=presentationNowUs();
    if(latency.expire(now))ba::log("Server ping timed out: match=%s",dedicatedMatchId.c_str());
    if(!tx.empty())return false;
    const auto sequence=latency.request(now);
    if(!sequence)return false;
    Bytes payload;
    append32(payload,sequence);
    send(ba_client_status::latencyPing,payload);
    return true;
}
static void queueFrame(Bytes payload) {
    const int frame=static_cast<int>(u32(payload,0));
    const auto receivedUs=ba::dedicated()?presentationNowUs():0;
    if(receivedUs && backlogRecoveryEnabled())presentationClock.arrived(receivedUs);
    frames.push_back({std::move(payload),receivedUs});
    ba_frame_timing::arrival(frame,frames.size());
}
static void localFramePresented(int frame,uint64_t now) {
    if(!localFrameTiming || localFrameTiming->frame>frame)return;
    if(localFrameTiming->frame==frame)
        ba::log("Local input frame presented: match=%s frame=%d presentedUs=%llu submitToPresentUs=%llu",
            dedicatedMatchId.c_str(),frame,static_cast<unsigned long long>(now),
            static_cast<unsigned long long>(now-localFrameTiming->submittedUs));
    localFrameTiming.reset();
}
static void poll() {
    if(stopped || peerClosed)return;
    if(ba::unified())ba_rating::publish();
    if(socketValue==INVALID_SOCKET && (!secureMode() || !secureChannel().active()))connect();
    if(!(ba::community()?ba_community::online:welcomed) && GetTickCount64()-connectStarted>(secureMode()?30000u:15000u))throw std::runtime_error("match server welcome timed out");
    if(connecting) {
        fd_set writeSet,errorSet;FD_ZERO(&writeSet);FD_ZERO(&errorSet);FD_SET(socketValue,&writeSet);FD_SET(socketValue,&errorSet);timeval time{};
        if(select(0,nullptr,&writeSet,&errorSet,&time)==SOCKET_ERROR)throw std::runtime_error("LAN select failed");
        if(FD_ISSET(socketValue,&errorSet))throw std::runtime_error("configured match server unavailable");
        if(!FD_ISSET(socketValue,&writeSet))return;
        int error=0,errorSize=sizeof(error);if(getsockopt(socketValue,SOL_SOCKET,SO_ERROR,reinterpret_cast<char*>(&error),&errorSize)||error)throw std::runtime_error("LAN connection failed");connecting=false;
    }
    if(!helloSent) {
        if(secureMode() && secureVersion()==2 && !secureChannel().ready())return;
        sendHello();
    }
    flushOutgoing();
    unsigned char buffer[65536];bool reachedEof=false;
    for(int i=0;i<16;++i) {
        int n=secureMode()?secureChannel().receive(reinterpret_cast<char*>(buffer),sizeof(buffer)):
            recv(socketValue,reinterpret_cast<char*>(buffer),sizeof(buffer),0);
        if(n==SOCKET_ERROR){if(secureMode() || WSAGetLastError()==WSAEWOULDBLOCK)break;throw std::runtime_error("LAN receive failed");}
        // FIN can arrive in the same poll as the final S36. Parse all preceding
        // bytes before deciding whether the close aborted an unfinished match.
        if(!n){reachedEof=true;break;}rx.insert(rx.end(),buffer,buffer+n);
        if(rx.size()>2*1024*1024)throw std::runtime_error("LAN receive queue limit");
    }
    size_t consumed=0;
    while(rx.size()-consumed>=4) {
        uint32_t length=u32(rx,consumed);if(length<1 || length>1024*1024+1)throw std::runtime_error("LAN message length invalid");
        if(rx.size()-consumed<length+4)break;
        unsigned char type=rx[consumed+4];Bytes payload(rx.begin()+consumed+5,rx.begin()+consumed+4+length);consumed+=4+length;
        if(type==ba_original_commands::ack) {
            if(!originalCommandScheduling())throw std::runtime_error("unsolicited original command ACK");
            originalCommands.acknowledge(payload);
            ba_community::receive(41,originalWelcome);originalWelcome.clear();ba_client_compat::state.accepted();
            while(!originalDeferred.empty()) {
                auto message=std::move(originalDeferred.front());originalDeferred.pop_front();
                ba_community::receive(message.type,message.payload);
            }
            originalDeferredBytes=0;
            ba::log("Original command scheduling negotiated: version=1 capability=2 custom1v1=1 publicModes=1,2,5 BA_RESURRECTION_ORIGINAL_COMMAND_SCHEDULING_V1 BA_RESURRECTION_SERVER_AI_COMMAND_SCHEDULING_V1");
        }
        else if(ba::unified() && (type==ba_rating::offer || type==ba_rating::roster)) {
            ba_rating::receive(type,payload,dedicatedMatchId);
        }
        else if(type==ba_community_wire::CoopAvailable && ba::unified()){
            if(!payload.empty() || customCoopAvailable)throw std::runtime_error("unexpected co-op capability");
            customCoopAvailable=true;
        }
        else if(type==ba_client_status::latencyAvailable) {
            if(!secureMode() || latency.available || !payload.empty())throw std::runtime_error("invalid latency offer");
            latency.available=true;
        }
        else if(type==ba_client_status::latencyPong) {
            if(!latency.available || payload.size()!=4)throw std::runtime_error("invalid latency response");
            const auto sequence=u32(payload,0);
            if(const auto elapsed=latency.reply(sequence,presentationNowUs()))
                ba::log("Server ping: match=%s sequence=%u rttUs=%llu",
                    dedicatedMatchId.c_str(),sequence,static_cast<unsigned long long>(*elapsed));
        }
        else if(ba::community() && (type==62 || type==63 || type==67)) {
            if(originalCommandScheduling() && !originalCommands.ready())throw std::runtime_error("public scheduling event before capability negotiation");
            ba_public::receive(type,payload);
        }
        else if(ba::community() && ba_public::ignoreMatchData() && (type==12 || type==13 || type==14 || type==36 || type==64))continue;
        else if(ba::community() && (type==41 || type==42 || type==44 || type==53 || type==54 || type==56 || type==68 || type==69 || type==ba_community_wire::PartySearch))communityMessage(type,payload);
        else if(type==11){if(payload.size()!=1 || payload[0]!=ba::lanSlot())throw std::runtime_error("LAN slot mismatch");welcomed=true;ba::log("LAN welcome slot %d",payload[0]);}
        else if(type==ba_community_wire::TeamWelcome) {
            const auto& lobby=ba_community::lobby;
            if(!ba::unified() || welcomed || payload.size()!=35 || lobby.phase!=ba_community_wire::Loading ||
               !lobby.filled() || (payload[0]!=2 && payload[0]!=5) || payload[0]!=lobby.mode ||
               payload[2]<2 || payload[2]>12)throw std::runtime_error("unexpected custom team assignment");
            const auto* assigned=lobby.assigned(payload[1]);
            if(!assigned || assigned->profile!=ba_community::welcome.profile)
                throw std::runtime_error("custom team assignment changed seat");
            customTeamMode=payload[0];ba::dedicatedAssignedSlot=payload[1];inputWindow=payload[2];
            dedicatedDeck=Bytes(payload.begin()+3,payload.end());welcomed=true;publicMatch=true;
        }
        else if(type==31){
            if(!ba::dedicated() || welcomed)throw std::runtime_error("unexpected dedicated welcome");
            const auto settings=ba_wire::parseWelcome(payload,ba::requestedLanSlot());
            ba::dedicatedAssignedSlot=settings.slot;inputWindow=settings.inputWindow;
            dedicatedDeck=Bytes(payload.begin()+2,payload.end());welcomed=true;
            ba_client_compat::state.accepted();
            ba::log("Dedicated lobby welcome slot %d; saved deck received; input_window=%u tick_ms=50",payload[0],inputWindow);
        }
        else if(type==32){if(payload.size()!=32 || !dedicatedMatchId.empty())throw std::runtime_error("dedicated match ID invalid");for(unsigned char c:payload)if(!((c>='0'&&c<='9')||(c>='a'&&c<='f')))throw std::runtime_error("dedicated match ID malformed");dedicatedMatchId=std::string(payload.begin(),payload.end());if(originalCommandScheduling())originalCommands.assign(dedicatedMatchId,GetTickCount64());}
        else if(type==35){if(!welcomed || payload.size()!=70)throw std::runtime_error("dedicated lobby payload invalid");lobbyReady=(payload[1]&(1<<ba::lanSlot()))!=0;ba::log("Dedicated lobby connected_mask=%u ready_mask=%u revision=%u",payload[0],payload[1],u32(payload,2));}
        else if(type==37){std::string notice(payload.begin(),payload.end());ba::log("Dedicated server notice: %s",notice.c_str());}
        else if(type==36){std::string result(payload.begin(),payload.end());ba::log("Dedicated match ended: %s",result.c_str());ba_dedicated_results::receive(result);matchEnded=true;}
        else if(type==12){if(!bootstrap.empty() || payload.empty())throw std::runtime_error("duplicate or empty bootstrap");bootstrap=std::move(payload);if(ba::dedicated())saveReceivedBootstrap(bootstrap);auto h=sha(bootstrap);memcpy(&bootstrapHash,h.data(),8);ba::log("LAN canonical GameData received: %llu bytes hash-prefix=%016llx",static_cast<unsigned long long>(bootstrap.size()),bootstrapHash);}
        else if(type==13){if(!worldReady || !payload.empty() || running)throw std::runtime_error("unexpected LAN start");if(originalCommandMatch())originalCommands.start(GetTickCount64());running=true;nextFrame=0;presentationClock.reset();localFrameTiming.reset();ba::log("LAN both players ready; synchronized start");}
        else if(type==14){if(!running || frames.size()>=(paceNativeFrames()?64u:ba::dedicated()?inputWindow+4:8))throw std::runtime_error("unexpected LAN frame");queueFrame(std::move(payload));}
        else if(type==64){if(!publicMatch || !running || frames.size()>=(paceNativeFrames()?64u:inputWindow+4))throw std::runtime_error("unexpected public frame");ba_public_wire::frame(payload,static_cast<unsigned>(publicIdentities.size()));queueFrame(std::move(payload));}
        else if(type==255){std::string message(payload.begin(),payload.end());
            if(ba_client_compat::state.serverError(message))ba::log("Client compatibility blocked: persistentOverlay=1 BA_RESURRECTION_CLIENT_REVISION_V1");
            throw std::runtime_error(message.c_str());}
        else throw std::runtime_error("unknown LAN message type");
    }
    if(consumed)rx.erase(rx.begin(),rx.begin()+consumed);
    if(!reachedEof) {
        const bool pingQueued=probeLatency();
        const bool original=originalCommandScheduling();
        if(original) {
            originalHeartbeat();
            originalOutputReady(ba_local::server());
        }
        if(pingQueued || original) {
            flushOutgoing();
            if(secureChannel().active())secureChannel().ready(); // Flush private queued bytes without waiting for simulation.
        }
    }
    if(reachedEof) {
        if(!rx.empty())throw std::runtime_error("match server disconnected mid-message");
        closeSocket();peerClosed=true;
        if(ba::community() || !ba::dedicated() || !matchEnded)throw std::runtime_error("match server disconnected before a result");
        tx.clear();txPosition=0;
        ba::log("Dedicated result connection closed; preserving native result/Continue flow");
    }
}
static void publish(Obj encoded) {
    Root bytes(ba::call(encoded,"ToByteArray"));Bytes data=arrayBytes(bytes.get());
    wchar_t path[32768],suffix[128];GetModuleFileNameW(ba::module,path,32768);wchar_t* slash=wcsrchr(path,L'\\');if(slash)*(slash+1)=0;
    swprintf_s(suffix,L"investigation\\runtime\\lan-bootstrap-%lu.pb.gz",GetCurrentProcessId());wcscat_s(path,suffix);
    FILE* evidence=_wfsopen(path,L"wb",_SH_DENYNO);
    if(evidence){fwrite(data.data(),1,data.size(),evidence);fclose(evidence);}
    send(2,data);ba::log("LAN host published shared GameData; evidence lan-bootstrap-%lu.pb.gz",GetCurrentProcessId());
}
static void ready() { worldReady=true;auto h=sha(bootstrap);send(3,Bytes(h.begin(),h.end()));ba::log("LAN world ready; waiting for other player"); }
static void normalizeAction(Obj action) {
    Root join(ba::call(action,"get_JoinArmy"));
    if(join.get()) {
        uint32_t army=ba::get<uint32_t>(join.get(),"armyId_");
        if(army==31) {
            ba::set<uint32_t>(join.get(),"armyId_",ba::lanSlot());
            ba::log("LAN resolved JoinArmy auto-assignment 31 to fixed army%d",ba::lanSlot());
        } else if(army!=static_cast<uint32_t>(ba::lanSlot()))throw std::runtime_error("LAN JoinArmy must match fixed slot");
        if(ba::community()) {
            if(ba_public::active())ba_public::normalizeJoin(action);
            else ba_community_match::normalizeJoin(action);
        }
    }
}
static Bytes playerInput(Obj server,int& count) {
    Root player(ba::make("GamePb","InputActionsByPlayer"));ba::set<Obj>(player.get(),"playerHandle_",ba::read<Obj>(server,0x1a8));
    Obj output=ba::get<Obj>(player.get(),"actions_");count=0;
    while(count<256){Root command(ba_local::dequeue(ba::read<Obj>(server,0x180)));if(!command.get())break;Root action(ba_local::toProto(command.get()));normalizeAction(action.get());ba_local::addItem(output,action.get());++count;}
    while(count<256){Root action(ba_local::dequeue(ba::read<Obj>(server,0x188)));if(!action.get())break;normalizeAction(action.get());ba_local::addItem(output,action.get());++count;}
    Bytes body=serialize(player.get());if(body.size()>65536)throw std::runtime_error("LAN input batch exceeds 64KiB");return body;
}
static void submit(Obj server,int frame) {
    if(matchEnded || (ba::community() && ba_community::abortPending))return;
    if(wcsstr(GetCommandLineW(),L"-lan-smoke"))ba_lan_smoke::enqueue(server,frame);
    int count=0;Bytes body=playerInput(server,count);
    Bytes payload;append32(payload,frame);payload.insert(payload.end(),body.begin(),body.end());send(4,payload);
    if(count)ba::log("LAN submitted frame %d with %d local actions",frame,count);
}
static void originalInput(Obj server) {
    if(matchEnded || ba_community::abortPending)return;
    if(ba::flag(L"-lan-smoke") && originalCommands.smoke(nextFrame))
        ba_lan_smoke::enqueue(server,nextFrame);
    // Like the reviewed retail sender, an empty input queue produces no batch.
    // This collection is outside all canonical-frame/presentation admission gates.
    if(!ba_local::count(ba::read<Obj>(server,0x180)) && !ba_local::count(ba::read<Obj>(server,0x188)))return;
    int count=0;const Bytes body=playerInput(server,count);
    if(auto value=originalCommands.batch(body,static_cast<unsigned>(count))) {
        const auto hash=sha(body);char hex[65];for(int i=0;i<32;++i)sprintf_s(hex+i*2,3,"%02x",hash[i]);
        const auto now=GetTickCount64();
        const auto sentUs=presentationNowUs();
        send(ba_original_commands::batch,value->payload);
        flushOutgoing();secureChannel().ready();
        ba::log("Original command batch submitted: match=%s sequence=%llu actions=%d bytes=%zu body_sha256=%s sendTick=%llu sourceNextFrame=%d sendUs=%llu",
            dedicatedMatchId.c_str(),static_cast<unsigned long long>(value->sequence),count,body.size(),hex,
            static_cast<unsigned long long>(now),nextFrame,static_cast<unsigned long long>(sentUs));
    }
}
static void originalOutputReady(Obj server) {
    if(!originalCommandMatch() || !running || !worldReady || stopped || matchEnded ||
       ba_community::abortPending || !ba_local::isTarget(server))return;
    Obj simulation=ba::read<Obj>(server,0x140);if(!simulation)return;
    // This is the ORIGINAL presented-output counter, not the applied input
    // counter. Publishing frame0 can take time during native world startup.
    const int presented=ba::read<int>(simulation,0xac);
    if(auto payload=originalCommands.firstOutputReady(presented)) {
        const auto now=GetTickCount64();send(ba_original_commands::firstOutputReady,*payload);
        flushOutgoing();secureChannel().ready();
        ba::log("Original command first output ready: match=%s presentedFrame=%d sendTick=%llu",
            dedicatedMatchId.c_str(),presented,static_cast<unsigned long long>(now));
    }
}
static void tick(Obj server) {
    if(ba::community() && ba_community::abortPending)return;
    if(!running || stopped || !ba_local::isTarget(server))return;
    // The server freezes the bounded pipeline for both seats. Replenish after
    // each accepted frame; native simulation still advances exactly50ms per tick.
    const int window=ba::dedicated()?static_cast<int>(inputWindow):3;
    if(window<2 || window>12)throw std::runtime_error("input window was not negotiated");
    const bool original=originalCommandMatch();
    if(original)originalInput(server);
    else if(!submittedFirst){for(int f=0;f<window;++f)submit(server,f);submittedFirst=true;}
    Obj sim=ba::read<Obj>(server,0x140);
    if(original)originalOutputReady(server); // Must precede admitting frame1.
    const bool paced=paceNativeFrames();
    if(paced && nextFrame==0 && !ba_original_commands::canStart(original,frames.size()) && !matchEnded)return;
    while(!frames.empty() && nextFrame-ba::read<int>(sim,0xa8)<4 &&
          (!paced || ba_online_frame_clock::canFeed(nextFrame,ba::read<int>(sim,0xac)))) {
        auto queued=std::move(frames.front());
        frames.pop_front();
        const auto& frame=queued.payload;
        if(u32(frame,0)!=static_cast<uint32_t>(nextFrame))throw std::runtime_error("noncontiguous LAN frame");
        std::vector<Bytes> inputs;
        if(publicMatch)inputs=ba_public_wire::frame(frame,static_cast<unsigned>(publicIdentities.size())).inputs;
        else {
            uint32_t length=u32(frame,4);if(frame.size()<8 || length>frame.size()-8)throw std::runtime_error("invalid LAN player payload");
            inputs.emplace_back(frame.begin()+8,frame.begin()+8+length);inputs.emplace_back(frame.begin()+8+length,frame.end());
        }
        Root message(ba::make("GamePb","InputActions"));ba::set<int>(message.get(),"gameFrame_",nextFrame);ba::set<int>(message.get(),"debugFramesPerSecond_",20);ba::set<int>(message.get(),"debugGameTimeStepMs_",50);ba::set<float>(message.get(),"debugGameSpeed_",1.0f);
        int total=0,localActions=0;
        for(size_t slot=0;slot<inputs.size();++slot) {
            const auto& body=inputs[slot];
            Root player(parse("InputActionsByPlayer",body));
            Obj handle=ba::get<Obj>(player.get(),"playerHandle_");Obj name=ba::get<Obj>(handle,"playerHandleWithName_");Obj id=ba::get<Obj>(name,"playerHandle_");
            if(ba::get<uint64_t>(id,"steamId_")!=static_cast<uint64_t>(slot+1) || !ba::get<bool>(id,"isAliased_") ||
                (publicMatch?serialize(handle)!=publicIdentities[slot]:ba::get<uint32_t>(handle,"aiProfileId_")!=0))throw std::runtime_error("LAN input identity mismatch");
            int actions=ba_local::count(ba::get<Obj>(player.get(),"actions_"));total+=actions;
            if(static_cast<int>(slot)==ba::lanSlot())localActions=actions;
            if(actions)ba_local::addItem(ba::get<Obj>(message.get(),"playerInputActions_"),player.get());
        }
        bool catching=false;void* args[]={message.get(),&catching};ba::call(server,"ProcessInputActions",2,args);void* push[]={message.get()};ba::call(sim,"PushSimMessage",1,push);
        if(paced && localActions) {
            const auto submittedUs=presentationNowUs();
            localFrameTiming=LocalFrameTiming{nextFrame,submittedUs};
            ba::log("Local input frame submitted: match=%s frame=%d slot=%d actions=%d receivedUs=%llu submittedUs=%llu receiveToSubmitUs=%llu queued=%zu",
                dedicatedMatchId.c_str(),nextFrame,ba::lanSlot(),localActions,static_cast<unsigned long long>(queued.receivedUs),
                static_cast<unsigned long long>(submittedUs),static_cast<unsigned long long>(submittedUs-queued.receivedUs),frames.size());
        }
        ba_frame_timing::applied(nextFrame,sim,frames.size());
        if(nextFrame%200==0 || total || (ba::dedicated() && ba::flag(L"-lan-audit"))) {
            auto hash=sha(frame);char hex[65];for(int i=0;i<32;++i)sprintf_s(hex+i*2,3,"%02x",hash[i]);
            recordReceipt(nextFrame,total,ba::read<int>(sim,0xa8),hex);
            if(nextFrame%200==0 || total)ba::log("LAN received frame %d, actions=%d, sim=%d sha256=%s match=%s",nextFrame,total,ba::read<int>(sim,0xa8),hex,dedicatedMatchId.c_str());
        }
        if(original)originalCommands.applied(nextFrame);
        ++nextFrame;if(!original)submit(server,nextFrame+window-1);
        if(paced){
            break; // The previous native output must be presented first.
        }
    }
    if(matchEnded && frames.empty())running=false;
}
}

// Settings reads snapshots only; it must never pump sockets or change a match.
namespace ba_settings_connection {
static std::string buildLabel() {
    static const auto text=ba_client_status::safeBuild(ba::argument(L"-client-build="));return text;
}
static std::string statusLine() {
    if(ba_lan::stopped || ba_lan::peerClosed)return "Offline";
    if(ba_lan::secureMode()) {
        const auto& channel=ba_lan::secureChannel();
        // end() clears active immediately, including optionalFailure before the
        // next menu reset clears the old community welcome.
        if(!channel.liveForStatus())return "Offline";
        if(!ba_lan::online() || !channel.authenticatedForStatus())return "Connecting";
        if(const auto ping=ba_lan::latency.ping(ba_lan::presentationNowUs()))return "Online ("+std::to_string(*ping)+" ms)";
        return "Online";
    }
    if(ba_lan::socketValue==INVALID_SOCKET)return "Offline";
    return (ba::community()?ba_community::online:ba_lan::welcomed)?"Online":"Connecting";
}
static std::string serverLabel() {
    if(ba_lan::secureMode()) {
        const auto& channel=ba_lan::secureChannel();
        if(channel.targetKnown())return channel.target().label();
        return ba_client_status::safeConfigured(ba::argument(L"-client-server="));
    }
    return ba_client_status::safeConfigured(ba::argument(L"-dedicated-server="));
}
}
