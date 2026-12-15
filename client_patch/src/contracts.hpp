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
// Keys and bit positions are persistent. Append new rows, never reorder.
// June 2024 community prices, with local prices for the nine missing units.
struct Unit {uint32_t id,key;const char* name;int price;};
constexpr Unit units[]={
    {2,118,"Wasp",400},{1,78,"Gunbot",300},{11,104,"Dragonfly",500},{14,76,"Predator",700},
    {8,110,"Bomber",500},{9,119,"Mortar",700},{6,114,"Missilebot",400},{17,82,"Crusader",400},
    {13,117,"Falcon",700},{24,111,"Beetle",500},{25,120,"Hornet",400},{42,94,"Blink",200},
    {32,86,"Sniper",500},{41,84,"Shocker",300},{26,85,"Blaster",500},{27,103,"Scorpion",500},
    {20,100,"Turret",400},{30,102,"Valkyrie",500},{29,89,"Katbus",1500},{35,81,"Blink Hunter",400},
    {37,92,"Advancedbot",700},{38,109,"Heavy Hunter",700},{39,90,"Assaultbot",700},{40,113,"Recall Hunter",700},
    {48,105,"Kraken",1500},{49,87,"Artillery",400},{51,93,"Mammoth",400},{52,112,"Advanced Blink",700},
    {53,106,"Flak Turret",400},{54,107,"Locust",700},{57,101,"Behemoth",500},{58,98,"Destroyer",500},
    {61,99,"Advanced Recall",700},{64,116,"Swift Shocker",400},{68,83,"Recall Shocker",700},
    {69,122,"Advanced Mortar",700},{83,70,"Knight",400},{84,71,"Crossbow",400},
    {85,95,"Advanced Destroyer",700},{86,91,"Gargantua",700}
};
constexpr int totalUnits=int(std::size(units));
static_assert(totalUnits<64);
constexpr uint64_t fullRoster=(UINT64_C(1)<<totalUnits)-1;
constexpr int startingCredits=300, maxCredits=1000000000;
inline int unitIndex(uint32_t id) {
    for(int i=0;i<totalUnits;++i)if(units[i].id==id)return i;
    return -1;
}
// Legacy profiles earned a fixed prefix of the catalog. Never apply these
// thresholds to new XP after the first conversion.
inline int threshold(int index) {return 500+index*1000;}
inline int unlocked(int points) {
    return points>=threshold(totalUnits-1)?totalUnits:(points+500)/1000;
}
inline bool allows(int wins,uint64_t owned,uint32_t key) {
    using namespace ba_ai_ladder;
    if(wins==graduation && (owned==fullRoster || key==79 || key==115))return true;
    if(seriesAllows(wins==graduation?graduation-1:wins,key))return true;
    for(int i=0;i<totalUnits;++i)if(units[i].key==key)return (owned>>i)&1;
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
// Five credits per minute of simulation, up to ten minutes. The win
// bonus starts after a minute. Short forfeits cannot earn it.
inline int matchCredits(int frames,bool won) {
    if(frames<=0)return 0;
    return (std::min)(frames/240,50)+(won && frames>=1200?10:0);
}
inline int contractCredits(int xp) {return xp/5;}
struct Book {
    int day=0,points=0;
    bool legacy=false;
    std::array<int,6> done{};
    std::string last="-";
    int balance=startingCredits;
    uint64_t owned=0;
    bool owns(int index) const {
        return index>=0 && index<totalUnits && (owned&(UINT64_C(1)<<index));
    }
    bool purchase(int index) {
        if(index<0 || index>=totalUnits || owns(index) || balance<units[index].price)return false;
        balance-=units[index].price;
        owned|=UINT64_C(1)<<index;
        return true;
    }
    void roll(int today) {
        if(today<=day)return;
        if(seasonStart(today)!=seasonStart(day))done.fill(0);
        done[0]=done[1]=0;
        day=today;
    }
    int credit(int today,const std::string& match,const Score& score,int frames) {
        if(frames<=0 || !ba_pass::validId(match) || match==last || today<day)return 0;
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
        balance=(std::min)(maxCredits,balance+matchCredits(frames,score.won)+contractCredits(award));
        return award;
    }
};
inline std::string legacyRecord(const Book& b) {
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
// One atomic profile record commits task counters, the last paid match,
// War Credits and owned blueprints together under native-settings.lock.
inline std::string record(const Book& b) {
    if(b.balance<0 || b.balance>maxCredits || b.owned>fullRoster || (b.legacy && b.owned!=fullRoster))
        throw std::invalid_argument("bad War Credits wallet");
    return "WC1 "+std::to_string(b.balance)+" "+std::to_string(b.owned)+" "+legacyRecord(b);
}
inline Book parse(const std::string& data) {
    Book b;
    std::istringstream in(data);
    const bool wallet=data.compare(0,4,"WC1 ")==0;
    if(wallet){in.ignore(4);in>>b.balance>>b.owned;}
    in>>b.day>>b.points>>b.legacy;
    for(int& count:b.done)in>>count;
    if(!(in>>b.last) || (wallet?record(b):legacyRecord(b))!=data)throw std::invalid_argument("bad contracts file");
    if(!wallet)b.owned=b.legacy?fullRoster:(UINT64_C(1)<<unlocked(b.points))-1;
    return b;
}
inline std::wstring path(const ba_native_settings::Session& session) {
    const auto& p=session.path();
    return p.substr(0,p.find_last_of(L'\\')+1)+L"contracts-1.txt";
}
inline void write(const ba_native_settings::Session& session,const Book& b) {
    ba_pass::writeProgress(path(session),record(b));
}
inline Book read(const ba_native_settings::Session& session,int day,bool graduate,bool* needsWrite=nullptr) {
    auto data=ba_pass::readProgress<256>(path(session));
    Book b;
    if(data)b=parse(*data);
    else if(graduate){b.legacy=true;b.owned=fullRoster;}
    b.roll(day);
    if(needsWrite)*needsWrite=!data || *data!=record(b);
    return b;
}
}
