#pragma once
#include "contracts.hpp"

namespace ba_contracts {
using ba::Obj;
using ba_local::Root;
static Book current,previous;
static bool ready=false,failed=false;
static int bonus=0,creditsEarned=0;
static uint64_t roster(int wins) {
    if(!ba::unified())return fullRoster;
    if(!ready && !failed)try {
        auto& session=ba_native_settings::prepareSession();
        bool persist=false;
        current=read(session,utcDay(),wins==ba_ai_ladder::graduation,&persist);
        // Enroll before win five, even if the player exits via Play options.
        if(persist)write(session,current);
        ready=true;
        ba::log("Contracts loaded: day=%d points=%d previousGraduate=%d",current.day,current.points,current.legacy);
    }catch(const std::exception& e) {
        failed=true;
        ba::log("Contracts file retained, progression unavailable: %s",e.what());
    }
    if(!ready)return wins==ba_ai_ladder::graduation?fullRoster:0;
    return current.owned;
}
// Read once at the completed result, on the Unity thread. Aggregate only
// playable UnitTable IDs. TotalUnitsProduced also counts the starting base,
// resource workers and platforms. Count the local army, not its teammates.
static Score stats(Obj sim,unsigned winner) {
    Obj player=ba::get<Obj>(sim,"_localPlayer");
    if(!player)throw std::runtime_error("no local player");
    Score score{ba::get<uint32_t>(player,"AllianceID")==winner,0,0};
    try {
        auto army=ba::get<uint32_t>(player,"ArmyID");
        Obj changed=ba::get<Obj>(sim,"FrameUpdatedEvent");
        if(!changed)throw std::runtime_error("no simulation listeners");
        Root listeners(ba::call(changed,"GetInvocationList"));
        Obj cls=ba::find_class("Uncapped.Systems","ConditionStatsTrackingSystem");
        for(size_t i=0;i<ba_catalog::length(listeners.get());++i) {
            Root tracker(ba::call(ba_catalog::arrayAt(listeners.get(),i),"get_Target"));
            if(!tracker.get() || ba::klass(tracker.get())!=cls)continue;
            Root filter(ba::make("Uncapped","LabelFilter"));
            auto add=[&](uint32_t unit) {
                void* args[]={&army,&unit,filter.get(),nullptr};
                score.built+=ba_catalog::unbox<int>(ba::call(tracker.get(),"UnitProduced",4,args));
                score.killed+=ba_catalog::unbox<int>(ba::call(tracker.get(),"UnitKilled",4,args));
            };
            for(uint32_t id:{73u,74u,75u,76u,77u,80u,12u,70u,105u,72u,47u,34u})add(id);
            for(auto& unit:units)add(unit.id);
            return score;
        }
        throw std::runtime_error("no condition stats tracker");
    } catch(const std::exception& e) {
        ba::log("Contracts unit counts unavailable: %s",e.what());
        return {score.won,0,0};
    }
}
static bool purchase(int index) {
    if(!ready)return false;
    auto next=current;
    if(!next.purchase(index))return false;
    write(ba_native_settings::prepareSession(),next);
    current=std::move(next);
    ba::log("War Credits purchase: unit=%u cost=%d balance=%d",units[index].id,units[index].price,current.balance);
    return true;
}
static void complete(const std::string& id,Obj sim,unsigned winner,int frames) {
    bonus=creditsEarned=0;
    previous=current;
    if(!ready || !sim || current.last==id)return;
    try {
        const auto today=utcDay();
        if(today<current.day)return;
        previous.roll(today);
        auto next=previous;
        const auto score=stats(sim,winner);
        const auto awarded=next.credit(today,id,score,frames);
        write(ba_native_settings::prepareSession(),next);
        current=std::move(next);
        bonus=awarded;
        creditsEarned=current.balance-previous.balance;
        ba::log("Contracts result: day=%d win=%d built=%d kills=%d bonus=%d total=%d credits=%d balance=%d",
            today,score.won,score.built,score.killed,bonus,current.points,creditsEarned,current.balance);
    } catch(const std::exception& e){ba::log("Contracts result unavailable: %s",e.what());}
}
}
