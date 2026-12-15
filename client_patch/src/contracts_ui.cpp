#pragma once
namespace ba_contracts {
static Obj one(const char* kind,Obj item) {
    Root rows(ba::api<Obj(*)(Obj,uintptr_t)>("il2cpp_array_new")(ba::find_class("Uncapped",kind),1));
    ba_tables::arraySet(rows.get(),0,item);
    return rows.get();
}
static Obj quest(int type,int stat,int target,int xp,int before,int progress,int id) {
    Root config(ba::make("Uncapped","QuestConfig"));
    ba::set<uint32_t>(config.get(),"_id",id);
    Root criterion(ba::make("Uncapped","Criterion"));
    ba::set<int>(criterion.get(),"_stat",stat);
    ba::set<uint64_t>(criterion.get(),"_value",target);
    Root criteria(ba::get<Obj>(config.get(),"_criteria"));
    ba::set<Obj>(criteria.get(),"_criteria",one("Criterion",criterion.get()));
    Root reward(ba::make("Uncapped","Reward"));
    Root grant(ba::make("Uncapped","RewardItemStat"));
    struct Source {int key,pad;uint64_t amount;};
    ba::set<Source>(grant.get(),"_statSource",Source{2,0,uint64_t(xp)});
    ba::set<int>(reward.get(),"_rewardType",2);
    ba::set<Obj>(reward.get(),"_stats",one("RewardItemStat",grant.get()));
    Root grants(ba::get<Obj>(config.get(),"_rewards"));
    void* add[]={reward.get()};ba::call(grants.get(),"Add",1,add);
    Root state(ba::make("Uncapped","QuestState"));
    ba::set<int64_t>(state.get(),"<InstanceId>k__BackingField",id);
    ba::set<uint32_t>(state.get(),"<QuestConfigId>k__BackingField",id);
    ba::set<int>(state.get(),"<QuestType>k__BackingField",type);
    ba::set<int>(state.get(),"<QuestRewardStatus>k__BackingField",progress>=target?2:0);
    Root row(ba::make("Uncapped","QuestRuntimeState"));
    ba::set<Obj>(row.get(),"_questConfig",config.get());
    ba::set<Obj>(row.get(),"_questState",state.get());
    ba::set<uint64_t>(row.get(),"_previousProgress",before);
    ba::set<uint64_t>(row.get(),"_currentProgress",progress);
    return row.get();
}
static Obj manager(bool result) {
    Root ux(ba::make("Uncapped","TailoredUXManager"));
    Root mgr(ba::api<Obj(*)(Obj)>("il2cpp_object_new")(ba::find_class("Uncapped","QuestManager")));
    void* args[]={ux.get()};ba::call(mgr.get(),".ctor",1,args);
    auto goals=schedule(current.day);
    if(ready)for(size_t i=0;i<goals.size();++i) {
        const auto g=goals[i];
        const int before=result?previous.done[i]:current.done[i];
        // Native result totals include every finalized row in the view.
        // Keep completed tasks in the menu, show each payout only once.
        if(!g.target || (result && before>=g.target))continue;
        const bool seasonal=i>=daily;
        Root row(quest(seasonal?1:0,g.stat,g.target,g.xp,before,current.done[i],6000001+int(i)));
        Root list(ba::get<Obj>(mgr.get(),seasonal?"_weeklyQuests":"_dailyQuests"));
        void* insert[]={row.get()};ba::call(list.get(),"Add",1,insert);
    }
    return mgr.get();
}
static Obj filter(Obj mgr) {
    int kind=0;void* args[]={&kind};
    return ba::call(mgr,"GetQuestFilter",1,args);
}
static void bindLists(Obj vm,Obj mgr) {
    Root all(filter(mgr));
    for(int i:{0,1}) {
        Root list(ba::get<Obj>(vm,i?"_weeklyQuestList":"_dailyQuestList"));
        void* args[]={all.get()};ba::call(list.get(),"SetQuestFilter",1,args);
        ba_match_loading::setObject(list.get(),"set_Model",ba::get<Obj>(mgr,i?"_weeklyQuests":"_dailyQuests"));
    }
}
// The offline inventory has no exchange definitions. Present the local
// payout in the shipped quest row beside its XP reward.
static void prices(Obj source,bool compact=false) {
    Root rows(ba_pass::children(source,"QuestItemVM"));
    for(size_t i=0;i<ba_catalog::length(rows.get());++i) {
        Obj row=ba_catalog::arrayAt(rows.get(),i);
        if(!ba_rating::initialized(row))continue;
        int xp=ba::get<int>(row,"_xpReward");
        if(xp!=500 && xp!=3200 && xp!=4500)continue;
        const int amount=contractCredits(xp);
        if(ba::get<int>(row,"_scReward")==amount)continue;
        ba_rating::show(row,"_scReward","set_ScReward",amount);
        // The compact seasonal row shrinks 640 to an ellipsis beside the
        // icon. Keep the prefab's text size and let it fill the right inset.
        if(!compact || xp==500)continue;
        Root labels(ba_pass::children(row,"TextMeshProUGUI","TMPro"));
        for(size_t j=0;j<ba_catalog::length(labels.get());++j) {
            Obj field=ba_catalog::arrayAt(labels.get(),j);
            if(ba_practice_settings_ui::objectName(field)!="SCText")continue;
            const float size=ba_catalog::unbox<float>(ba::call(field,"get_fontSizeMax"));
            ba_match_loading::setValue(field,"set_enableAutoSizing",false);
            ba_match_loading::setValue(field,"set_fontSize",size);
            ba_match_loading::setValue(field,"set_alignment",0x201);
            ba_match_loading::setValue(field,"set_enableWordWrapping",false);
            ba_match_loading::setValue(field,"set_overflowMode",0);
        }
    }
}
static void menu(Obj root,int& shownDay) {
    if(!ready)return;
    const auto now=utcSeconds();
    current.roll(int(now/86400));
    const bool changed=shownDay!=current.day;
    static uint64_t rewardsAt=0;
    if(rewardsAt!=now){prices(root,true);rewardsAt=now;}
    static uint64_t minute=0;
    if(!changed && minute==now/60)return;
    Root vm(ba_pass::childVM(root,"QuestMainMenuVM"));
    if(!vm.get())return;
    // Both views read ServiceEventInformation every second. The shipped
    // countdown subtracts DateTime.Now (local wall time), so add the UTC
    // intervals to that same clock. Refresh the offset after a DST change.
    Obj events=ba::get<Obj>(vm.get(),"_serviceEventInformation");
    if(events) {
        const auto local=ba_catalog::unbox<int64_t>(ba::invoke(ba::find_class("System","DateTime"),nullptr,"get_Now",0));
        const auto ticks=local&0x3fffffffffffffffLL;
        const auto base=ticks-ticks%10000000;
        const auto timers=refresh(now);
        ba::set<int64_t>(events,"NextDailyQuests",base+timers.today);
        ba::set<int64_t>(events,"NextSeasonalQuests",base+timers.week);
    }
    minute=now/60;
    if(!changed)return;
    Root dialog(ba_pass::childVM(root,"UIQuestsDailyWeeklyDialog"));
    Root mgr(manager(false));
    // Share the rows with the game's full Contracts dialog and its filters.
    Obj account=ba_dedicated_deck::account();
    Obj live=account?ba::get<Obj>(account,"_questManager"):nullptr;
    if(live)for(auto list:{"_dailyQuests","_weeklyQuests"})
        ba::set<Obj>(live,list,ba::get<Obj>(mgr.get(),list));
    else if(account)ba::set<Obj>(account,"_questManager",mgr.get());
    ba::set<Obj>(vm.get(),"_questManager",live?live:mgr.get());
    bindLists(vm.get(),mgr.get());
    if(ba_rating::initialized(dialog.get()))ba::call(dialog.get(),"UpdateQuestLists");
    shownDay=current.day;
    ba::log("Contracts menu: day=%d points=%d",current.day,current.points);
}
static void result(Obj vm) {
    Root mgr(manager(true));
    Root record(ba::make("Uncapped.UI","QuestProgressModel"));
    ba::set<Obj>(record.get(),"DailyQuests",ba::get<Obj>(mgr.get(),"_dailyQuests"));
    ba::set<Obj>(record.get(),"WeeklyQuests",ba::get<Obj>(mgr.get(),"_weeklyQuests"));
    ba::set<Obj>(record.get(),"QuestFilter",filter(mgr.get()));
    ba::set<uint64_t>(record.get(),"MatchTotalXpReward",ba_pass::matchXP+bonus);
    ba_match_loading::setObject(vm,"set_Model",record.get());
}
static std::string earnings() {
    if(!ready || !creditsEarned)return {};
    return "+"+std::to_string(creditsEarned)+" War Credits";
}
static std::string summary() {
    if(!ready)return {};
    return std::to_string(current.balance)+" War Credits\n"+
        (current.owned==fullRoster?"All units owned":"Choose a unit in your deck");
}
}
