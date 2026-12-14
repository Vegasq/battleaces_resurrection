#pragma once
#include "contracts.hpp"
#include <vector>
#include <array>
#include <sstream>

namespace ba_ace {
constexpr int days=7;
struct Logins {
    std::array<int,days> dates{};
    int count() const {
        int n=0;
        while(n<days && dates[n])++n;
        return n;
    }
    bool visit(int day) {
        const int n=count();
        if(day<=0 || day>999999 || n==days || (n && day<=dates[n-1]))return false;
        dates[n]=day;return true;
    }
};
inline std::string record(const Logins& l) {
    std::string out;
    Logins checked;
    for(int day:l.dates) {
        if(day && !checked.visit(day))throw std::invalid_argument("invalid login day");
        out+=std::to_string(day)+" ";
    }
    if(checked.dates!=l.dates)throw std::invalid_argument("missing login day");
    out.back()='\n';return out;
}
inline Logins parseLogins(const std::string& data) {
    Logins l;std::istringstream in(data);
    for(int& d:l.dates)if(!(in>>d))throw std::invalid_argument("missing login data");
    if(record(l)!=data)throw std::invalid_argument("bad login data");
    return l;
}
// Only recent gameplay, never network identities or chat. Seat zero is
// always the local player, followed by their ally, then the opponents.
struct Seat {
    uint32_t portrait=0,banner=0;
    std::array<uint32_t,8> units{};
};
struct Game {
    uint64_t end=0;
    int frames=0,players=0,mode=0;
    bool won=false;
    std::array<Seat,4> seats{};
};
struct Profile {
    int games=0,wins=0;
    std::string last="-";
    std::vector<Game> recent;
    bool finish(const std::string& id,bool won,const Game* game=nullptr) {
        if(!ba_pass::validId(id) || id==last || games>=99999999)return false;
        if(game) {
            recent.insert(recent.begin(),*game);
            if(recent.size()>5)recent.pop_back();
        }
        ++games;if(won)++wins;
        last=id;return true;
    }
};
inline bool playable(uint32_t id) {
    for(auto unit:ba_contracts::units)if(id==unit.id)return true;
    for(auto starter:{73u,74u,75u,76u,77u,80u,12u,70u,105u,72u,47u,34u})if(id==starter)return true;
    return false;
}
inline std::string record(const Profile& p) {
    if(p.games<0 || p.games>99999999 || p.wins<0 || p.wins>p.games ||
       p.recent.size()>5 || p.recent.size()>size_t(p.games) ||
       (p.games?!ba_pass::validId(p.last):p.last!="-"))throw std::invalid_argument("invalid profile");
    std::ostringstream out;
    out<<p.games<<' '<<p.wins<<' '<<p.last<<' '<<p.recent.size()<<'\n';
    for(const auto& g:p.recent) {
        if(!g.end || g.end>253402300799ULL || g.frames<=0 || (g.players!=2 && g.players!=4) ||
           (g.mode!=1 && g.mode!=2 && g.mode!=5))throw std::invalid_argument("invalid match");
        out<<g.end<<' '<<g.frames<<' '<<g.players<<' '<<g.mode<<' '<<g.won;
        for(int i=0;i<g.players;++i) {
            const auto& s=g.seats[i];
            if(s.portrait>65535 || s.banner>65535)throw std::invalid_argument("invalid appearance");
            out<<' '<<s.portrait<<' '<<s.banner;
            for(auto u:s.units) {
                if(!playable(u))throw std::invalid_argument("invalid unit");
                out<<' '<<u;
            }
        }
        out<<'\n';
    }
    return out.str();
}
inline Profile parseProfile(const std::string& data) {
    Profile p;std::istringstream in(data);size_t count=0;
    if(!(in>>p.games>>p.wins>>p.last>>count) || count>5)throw std::invalid_argument("bad profile data");
    p.recent.resize(count);
    for(auto& g:p.recent) {
        if(!(in>>g.end>>g.frames>>g.players>>g.mode>>g.won) || (g.players!=2 && g.players!=4))
            throw std::invalid_argument("invalid match summary");
        for(int i=0;i<g.players;++i) {
            auto& s=g.seats[i];in>>s.portrait>>s.banner;
            for(auto& u:s.units)in>>u;
        }
    }
    if(!in || record(p)!=data)throw std::invalid_argument("bad profile data");
    return p;
}
inline std::wstring file(const ba_native_settings::Session& s,const wchar_t* name) {
    return s.path().substr(0,s.path().find_last_of(L'\\')+1)+name;
}
}
