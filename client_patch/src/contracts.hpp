#pragma once
#include "battle_pass.hpp"
#include "ai_ladder.hpp"
#include <array>
#include <sstream>

namespace ba_contracts {
// Build 37822 CriterionStatType and the goals/rewards from the shipped
// Quest and WeeklyQuest definitions. The calendar is Resurrection policy.
enum Stat : int { win=0, play=1, destroy=9, build=15 };
struct Goal {Stat stat;int target,xp;};
using Goals=std::array<Goal,6>;
constexpr int daily=2,seasonDays=28;
inline uint64_t utcSeconds() {
    FILETIME now{};GetSystemTimeAsFileTime(&now);
    const auto ticks=(uint64_t(now.dwHighDateTime)<<32)|now.dwLowDateTime;
    return ticks/10000000ULL-11644473600ULL;
}
inline int utcDay() {return int(utcSeconds()/86400);}
struct Timers {int64_t today,week;};
inline Timers refresh(uint64_t now) {
    // Unix day zero was a Thursday. Next Monday also rolls the season
    // on the fourth week.
    const int64_t today=86400-int(now%86400);
    const int64_t days=6-int((now/86400+3)%7);
    return {today*10000000,(today+days*86400)*10000000};
}
inline int seasonStart(int day) {
    // Monday, January 5 2026 is day 20458 of the Unix epoch.
    return day-(day+seasonDays-20458%seasonDays)%seasonDays;
}
// Fixed-width arithmetic, no process seed or library-specific shuffle.
inline uint32_t mix(uint32_t x) {
    x=(x^(x>>16))*0x7feb352du;
    x=(x^(x>>15))*0x846ca68bu;
    return x^(x>>16);
}
inline Goals schedule(int day) {
    const auto seed=mix(day);
    constexpr Goal games[]={{play,1,500},{play,2,500},{win,1,500},{play,3,500},{win,2,500}};
    Goals goals{};
    goals[0]=games[seed%5];
    goals[1]={day%2?build:destroy,80*(1+int((seed>>16)%3)),500};
    const auto start=seasonStart(day);
    auto s=mix(start);
    std::array<Goal,4> pool={{
        s&1?Goal{play,5,4500}:Goal{play,20,3200},
        {win,s&2?8:10,3200},{build,1000,3200},{destroy,s&4?800:1600,3200}
    }};
    for(size_t i=pool.size();i>1;--i) {
        s=mix(s+1);
        std::swap(pool[i-1],pool[s%i]);
    }
    for(int i=0;i<=(day-start)/7;++i)goals[daily+i]=pool[i];
    return goals;
}

// UnitTable id, inventory key, and display name. The other twelve playable
// units are six free starters, two rotation units and four series rewards.
struct Unit {uint32_t id,key;const char* name;};
constexpr Unit units[]={
    {2,118,"Wasp"},{1,78,"Gunbot"},{11,104,"Dragonfly"},{14,76,"Predator"},
    {8,110,"Bomber"},{9,119,"Mortar"},{6,114,"Missilebot"},{17,82,"Crusader"},
    {13,117,"Falcon"},{24,111,"Beetle"},{25,120,"Hornet"},{42,94,"Blink"},
    {32,86,"Sniper"},{41,84,"Shocker"},{26,85,"Blaster"},{27,103,"Scorpion"},
    {20,100,"Turret"},{30,102,"Valkyrie"},{29,89,"Katbus"},{35,81,"Blink Hunter"},
    {37,92,"Advancedbot"},{38,109,"Heavy Hunter"},{39,90,"Assaultbot"},{40,113,"Recall Hunter"},
    {48,105,"Kraken"},{49,87,"Artillery"},{51,93,"Mammoth"},{52,112,"Advanced Blink"},
    {53,106,"Flak Turret"},{54,107,"Locust"},{57,101,"Behemoth"},{58,98,"Destroyer"},
    {61,99,"Advanced Recall"},{64,116,"Swift Shocker"},{68,83,"Recall Shocker"},
    {69,122,"Advanced Mortar"},{83,70,"Knight"},{84,71,"Crossbow"},
    {85,95,"Advanced Destroyer"},{86,91,"Gargantua"}
};
constexpr int totalUnits=int(std::size(units));
inline int threshold(int index) {return 500+index*1000;}
inline int unlocked(int points) {
    return points>=threshold(totalUnits-1)?totalUnits:(points+500)/1000;
}
inline bool allows(int wins,int count,uint32_t key) {
    using namespace ba_ai_ladder;
    if(wins==graduation && (count==totalUnits || key==79 || key==115))return true;
    if(seriesAllows(wins==graduation?graduation-1:wins,key))return true;
    for(int i=0;i<count;++i)if(units[i].key==key)return true;
    return false;
}
struct Score {
    bool won;
    int built,killed;
    int amount(Stat stat) const {
        switch(stat) {
        case win:return won?1:0;
        case play:return 1;
        case build:return built;
        case destroy:return killed;
        }
        return 0;
    }
};
struct Book {
    int day=0,points=0;
    bool legacy=false;
    std::array<int,6> done{};
    std::string last="-";
    int count() const {return legacy?totalUnits:unlocked(points);}
    void roll(int today) {
        if(today<=day)return;
        if(seasonStart(today)!=seasonStart(day))done.fill(0);
        done[0]=done[1]=0;
        day=today;
    }
    int credit(int today,const std::string& match,const Score& score) {
        if(!ba_pass::validId(match) || match==last || today<day)return 0;
        roll(today);
        last=match;
        auto goals=schedule(day);
        int award=0;
        for(size_t i=0;i<done.size();++i) {
            auto g=goals[i];
            int left=g.target-done[i];
            int amount=score.amount(g.stat);
            if(left<=0 || amount<=0)continue;
            done[i]+=amount<left?amount:left;
            if(done[i]==g.target)award+=g.xp;
        }
        points=points>1000000000-award?1000000000:points+award;
        return award;
    }
};
inline std::string record(const Book& b) {
    if(b.day<=0 || b.day>3000000 || b.points<0 || b.points>1000000000 ||
       (b.last!="-" && !ba_pass::validId(b.last)))throw std::invalid_argument("bad contracts profile");
    std::string data=std::to_string(b.day)+" "+std::to_string(b.points)+(b.legacy?" 1":" 0");
    auto goals=schedule(b.day);
    for(size_t i=0;i<b.done.size();++i) {
        if(b.done[i]<0 || b.done[i]>goals[i].target)throw std::invalid_argument("bad contract count");
        data+=" "+std::to_string(b.done[i]);
    }
    return data+" "+b.last+"\n";
}
inline Book parse(const std::string& data) {
    Book b;
    std::istringstream in(data);
    in>>b.day>>b.points>>b.legacy;
    for(int& count:b.done)in>>count;
    if(!(in>>b.last) || record(b)!=data)throw std::invalid_argument("bad contracts file");
    return b;
}
inline std::wstring path(const ba_native_settings::Session& session) {
    const auto& p=session.path();
    return p.substr(0,p.find_last_of(L'\\')+1)+L"contracts-1.txt";
}
inline void write(const ba_native_settings::Session& session,const Book& b) {
    ba_pass::writeProgress(path(session),record(b));
}
inline Book read(const ba_native_settings::Session& session,int day,bool graduate) {
    auto data=ba_pass::readProgress(path(session));
    Book b;
    if(data)b=parse(*data);
    else b.legacy=graduate;
    b.roll(day);
    return b;
}
}
