#pragma once
#include "battle_pass.hpp"
namespace ba_pass {
using ba::Obj;
using ba_local::Root;
using ba_tables::require;
struct Tier {
    uint32_t key=0,item=0;
    std::string label;
    std::unique_ptr<Root> definition;
};
static auto& rewards=*new std::array<Tier,tiers>();
static auto& standard=*new ba_tables::Asset("BattlePassProgressionDefinition","21a118501cd724640b7b7d22c1f5977a");
static auto& extra=*new ba_tables::Asset("BattlePassProgressionDefinition","4d4d2bf995e918c47b5e30036642da86");
static Progress progress;
static bool loaded=false,damaged=false,catalog=false,catalogFailed=false;
static std::string shownMatch;
static int earnedXP=0,shownMode=0;
static void load() {
    if(loaded || damaged)return;
    try {
        progress=read(ba_native_settings::prepareSession());
        loaded=true;
        ba::log("Battle Pass loaded: xp=%d tier=%d all=%d",progress.xp,progress.level(),progress.all);
    } catch(const std::exception& e) {
        damaged=true;
        ba::log("Battle Pass file retained, progression unavailable: %s",e.what());
    }
}
static void complete(const std::string& id,int mode,int frame,unsigned winner) {
    if(!ba::unified())return;
    load();
    if(!loaded || id==shownMatch || !validId(id) || winner>1 || (mode!=1 && mode!=2 && mode!=5))return;
    try {
        auto next=award(progress,id,mode,frame,winner);
        if(next.xp!=progress.xp)write(ba_native_settings::prepareSession(),next);
        earnedXP=next.xp-progress.xp;
        progress=std::move(next);
        shownMatch=id;
        shownMode=mode;
        ba::log("Battle Pass result: mode=%d frame=%d earned=%d xp=%d tier=%d all=%d match=%s",
            mode,frame,earnedXP,progress.xp,progress.level(),progress.all,id.c_str());
    } catch(const std::exception& e){ba::log("Battle Pass save failed, keeping previous XP: %s",e.what());}
}
static void track(Obj asset,size_t count) {
    Root defs(ba::get<Obj>(asset,"_items"));
    require(defs.get() && ba_catalog::length(defs.get())==count,"season track changed");
    for(size_t i=0;i<count;++i) {
        Root grant(ba_catalog::arrayAt(defs.get(),i));
        Root criteria(ba::get<Obj>(grant.get(),"_criteria"));
        Root rules(ba::get<Obj>(criteria.get(),"_criteria"));
        require(rules.get() && ba_catalog::length(rules.get())==1,"season rules");
        Root criterion(ba_catalog::arrayAt(rules.get(),0));
        const auto threshold=ba::get<uint64_t>(criterion.get(),"_value");
        require(threshold>0 && threshold<=maxXP && threshold%step==0,"season threshold");
        auto& slot=rewards[threshold/step-1];
        Root reward(ba::get<Obj>(grant.get(),"_reward"));
        Root entries(ba::get<Obj>(reward.get(),"_items"));
        require(!slot.key && entries.get() && ba_catalog::length(entries.get())==1 &&
            ba::get<int>(reward.get(),"_rewardType")==0,"season item");
        slot.key=ba::get<uint32_t>(ba_catalog::arrayAt(entries.get(),0),"_id");
        require(slot.key!=0,"empty cosmetic key");
        slot.definition=std::make_unique<Root>(grant.get());
    }
}
static bool prepare(Obj cosmetics) {
    if(!ba::unified() || catalog || catalogFailed)return true;
    load();
    if(!loaded)return true;
    try {
        const bool a=standard.ready(),b=extra.ready();
        if(!a || !b)return false;
        track(standard.get(),9);track(extra.get(),11);
        Root elements(ba::call(cosmetics,"get_Elements"));
        for(size_t i=0;i<ba_catalog::length(elements.get());++i) {
            Root item(ba_catalog::arrayAt(elements.get(),i)),def(ba::call(item.get(),"get_Definition"));
            const auto key=ba::get<uint32_t>(def.get(),"EntitlementKey");
            for(auto& t:rewards)if(t.key==key) {
                require(!t.item,"duplicate season reward");
                t.item=ba_catalog::unbox<uint32_t>(ba::call(item.get(),"get_ID"));
                Root name(ba::call(item.get(),"get_Name"));
                t.label=ba_catalog::utf8(name.get());
                const auto end=t.label.rfind(" (");
                if(end!=std::string::npos) {
                    auto kind=t.label.substr(end+2);
                    kind=kind.substr(0,kind.find_first_of("_ )"));
                    if(kind=="ResBase")kind="Resource base";
                    if(kind=="ArmyColor")kind="Army color";
                    t.label=kind+"  /  "+t.label.substr(0,end);
                }
                require(!t.label.empty() && t.label.size()<=160,"season reward label");
                for(char& c:t.label)if(c=='<' || c=='>' || c=='\r' || c=='\n')c=' ';
            }
        }
        for(const auto& t:rewards)require(t.item!=0,"season reward missing");
        catalog=true;
        ba::log("Battle Pass ready: tracks=2 cosmetics=20 earned=%d all=%d",progress.level(),progress.all);
    } catch(const std::exception& e) {
        catalogFailed=true;
        ba::log("Battle Pass catalog unavailable, keeping local cosmetics available: %s",e.what());
    }
    return true;
}
static bool available(uint32_t id,bool key=false) {
    if(catalog && !progress.all && id)for(int i=0;i<tiers;++i)
        if((key?rewards[i].key:rewards[i].item)==id)return progress.available(i+1);
    return true;
}
}
