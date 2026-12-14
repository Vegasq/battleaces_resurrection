#pragma once
namespace ba_rating {
using ba::Obj;using ba_local::Root;
static auto& rewards=*new ba_tables::Asset("ProvingGroundsDefinition","5c8bb51ed9a574f49ae92cb489df0b0e");
static void prepareRewards() {
    static bool unavailable=false;
    if(!unavailable && !rewards.get())try {rewards.ready();}
    catch(const std::exception& e){unavailable=true;ba::log("Proving Grounds asset unavailable: %s",e.what());}
}
template<class T> static void show(Obj vm,const char* field,const char* setter,T value) {
    if(ba::get<T>(vm,field)!=value) {void* args[]={&value};ba::call(vm,setter,1,args);}
}
static bool initialized(Obj vm) {
    return vm && ba::get<bool>(vm,"_isInitialized") && ba::native<bool(*)(Obj,Obj)>(0x5084710)(vm,nullptr);
}
static void capture(const wchar_t* key) {
    if(!proof())return;
    ba_local_menu::captureDiagnostic(ba_export::moduleDirectory()+L"investigation\\runtime\\ladder-"+
        std::to_wstring(GetCurrentProcessId())+L"-"+key+L".png");
}
static void alignCoopRating(Obj main,Obj button) {
    // The shipped 2vAI label is offset 150 units into the next card.
    // Match the sibling's anchors and pivot in their shared prefab layout.
    static int aligned=0;
    Root instance(ba::call(button,"GetInstanceID"));
    const int id=ba_catalog::unbox<int>(instance.get());
    if(id==aligned)return;
    Root path(ba::str("RatingRankContainer/LeagueRankContainer/CurrentModeRating"));
    auto rating=[&](Obj owner) {
        Root tr(ba::call(owner,"get_transform"));
        void* args[]={path.get()};return ba::call(tr.get(),"Find",1,args);
    };
    Obj solo=ba::get<Obj>(main,"_1v1Button");
    if(!solo)return;
    Root source(rating(solo)),target(rating(button));
    if(!source.get() || !target.get())return;
    for(const char* field:{"anchorMin","anchorMax","pivot","anchoredPosition"}) {
        Root value(ba::call(source.get(),(std::string("get_")+field).c_str()));
        void* args[]={ba::api<void*(*)(Obj)>("il2cpp_object_unbox")(value.get())};
        ba::call(target.get(),(std::string("set_")+field).c_str(),1,args);
    }
    aligned=id;
}
static void seriesMenu(Obj main);
static void teamLock(Obj button,bool locked) {
    // The feature padlock and its localized message are a separate child
    // from the matchmaking queue/party lock bound to LockedReason.
    if(locked) {
        show(button,"_interactable","set_Interactable",false);
        locked=!ba_catalog::unbox<bool>(ba::call(button,"get_IsLocked"));
    }
    Root tr(ba::call(button,"get_transform")),path(ba::str("FeatureLockedContainer"));
    void* args[]={path.get()};
    Root child(ba::call(tr.get(),"Find",1,args));
    if(!child.get())return;
    Root go(ba::call(child.get(),"get_gameObject"));
    if(ba_catalog::unbox<bool>(ba::call(go.get(),"get_activeSelf"))!=locked) {
        void* toggle[]={&locked};ba::call(go.get(),"SetActive",1,toggle);
    }
}
static void refreshTeamLocks() {
    if(!loaded || !provingProfile(profile,1) || !ba::owner)return;
    try {
        Obj controller=ba::get<Obj>(ba::owner,"<UIMenuController>k__BackingField");
        Obj main=controller?ba::get<Obj>(controller,"_mainMenu"):nullptr;
        if(!initialized(main))return;
        for(const char* name:{"_2v2Button","_2vAIButton"}) {
            Obj button=ba::get<Obj>(main,name);
            if(initialized(button))teamLock(button,true);
        }
    } catch(const std::exception& e){ba::log("Proving Grounds lock update failed: %s",e.what());}
}
static void menu() {
    Root controller(ba::get<Obj>(ba::owner,"<UIMenuController>k__BackingField"));
    if(!controller.get() || !load())return;
    Root main(ba::get<Obj>(controller.get(),"_mainMenu"));
    if(!initialized(main.get()))return;
    ba_dedicated_deck::refreshRoster();
    static int lastWins=-1;
    int buttons=0;
    for(const char* name:{"_1v1Button","_2v2Button","_2vAIButton","_playButton"}) {
        Root button(ba::get<Obj>(main.get(),name));
        if(!initialized(button.get()))continue;
        Root model(ba::call(button.get(),"get_Model"));
        if(!model.get())continue;
        const int mode=ba::get<int>(model.get(),"<GameMode>k__BackingField");
        if(mode!=1 && mode!=2 && mode!=5)continue;
        // Recalculate the original deck, party and queue restrictions on
        // graduation. Never force-enable an otherwise unavailable button.
        if(lastWins!=profile.wins)ba::call(button.get(),"RefreshViewModel");
        if(mode==2 || mode==5) {
            const bool locked=playRoute(profile,mode)==PlayRoute::TeamLocked;
            if(locked || lastWins!=profile.wins)teamLock(button.get(),locked);
        }
        if(lastWins!=profile.wins && proof())
            ba::log("PG button mode=%d lock=%d interactable=%d",mode,ba::get<int>(button.get(),"_lockedReason"),
                ba_catalog::unbox<bool>(ba::call(button.get(),"get_Interactable")));
        show(button.get(),"_rating","set_Rating",profile.player);
        show(button.get(),"_league","set_League",league(profile.player));
        show(button.get(),"_showRatingAndLeague","set_ShowRatingAndLeague",true);++buttons;
        if(mode==5)alignCoopRating(main.get(),button.get());
    }
    static int previous=-1;
    if(buttons && previous!=profile.player) {
        previous=profile.player;
        ba::log("Native ladder menu: buttons=%d rating=%d league=%d wins=%d",buttons,profile.player,league(profile.player),profile.wins);
    }
    if(buttons)lastWins=profile.wins;
    seriesMenu(main.get());
    static ULONGLONG due=0;
    if(proof() && buttons && !due)due=GetTickCount64()+2450;
    if(due && GetTickCount64()>=due){due=UINT64_MAX;capture(L"menu");}
}
static void resultScreen(Obj vm) {
    if(!initialized(vm))return;
    const int change=result.after-result.before;
    show(vm,"_rating","set_Rating",result.after);
    show(vm,"_league","set_League",league(result.after));
    show(vm,"_ratingChange","set_RatingChange",std::abs(change));
    show(vm,"_ratingChangeType","set_RatingChangeType",change>0?0:change<0?2:1);
    show(vm,"_showRating","set_ShowRating",true);
    show(vm,"_showRatingChange","set_ShowRatingChange",true);
    Root players(ba::get<Obj>(vm,"_players"));
    if(!players.get())return;
    int cards=0;const auto count=ba_catalog::length(players.get());
    if(count>4)return;
    for(size_t i=0;i<count;++i) {
        Root card(ba::read<Obj>(players.get(),0x20+i*sizeof(Obj)));
        if(!initialized(card.get()) || ba::get<bool>(card.get(),"_isReplay"))continue;
        Root model(ba::call(card.get(),"get_Model"));
        if(!model.get())continue;
        const auto id=ba::get<uint64_t>(model.get(),"SteamId");
        int rating;
        if(result.localAI)rating=ba::get<bool>(model.get(),"IsAi")?result.players.ratings[1]:result.after;
        else {
            if(!id || id>static_cast<uint64_t>(result.players.count))continue;
            rating=result.players.ratings[id-1];
        }
        show(card.get(),"_playerRating","set_PlayerRating",rating);
        show(card.get(),"_playerLeague","set_PlayerLeague",league(rating));
        show(card.get(),"_canShowLeagueAndRating","set_CanShowLeagueAndRating",true);++cards;
    }
    static std::string last;static ULONGLONG due=0;
    if(last!=result.id && cards) {
        last=result.id;due=GetTickCount64()+1750;
        ba::log("Native ladder result: match=%s rating=%d change=%d cards=%d",last.c_str(),result.after,change,cards);
    }
    if(due && GetTickCount64()>=due){due=0;capture(L"result");}
}
// A private runtime supplies only presentation data to the shipped post-game
// controller. Keep the menu's original runtime rooted and restore it at exit.
struct RewardView {
    Root service,original,local;
    ULONGLONG started=GetTickCount64(),visible=0;
    bool continued=false,labels=false;
    RewardView(Obj owner,Obj previous,Obj replacement):service(owner),original(previous),local(replacement){}
};
static auto& rewardView=*new std::unique_ptr<RewardView>();
static void restore() {
    if(!rewardView)return;
    Obj service=rewardView->service.get();
    if(ba::get<Obj>(service,"_provingGrounds")==rewardView->local.get())
        ba::set<Obj>(service,"_provingGrounds",rewardView->original.get());
    rewardView.reset();
}
static Obj seriesModel(Obj original,int wins,bool postgame) {
    Root local(ba::make("Uncapped","ProvingGroundsRuntime"));
    const int previous=postgame?wins-1:wins;
    // Release still needs the live bot controller even on early Continue.
    const char* bot="<BotMatchController>k__BackingField";
    ba::set<Obj>(local.get(),bot,ba::get<Obj>(original,bot));
    Root stats(ba::make("Uncapped","StatSourceCollection"));
    Root dict(ba::get<Obj>(stats.get(),"_statSources"));
    int key=0;uint64_t total=wins;
    void* args[]={&key,&total};ba::call(dict.get(),"set_Item",2,args);
    ba::set<Obj>(local.get(),"_statSourceCollection",stats.get());
    ba::set<uint64_t>(local.get(),"<MaxLevelProgress>k__BackingField",graduation);
    ba::set<uint32_t>(local.get(),"<CurrentLevel>k__BackingField",wins);
    ba::set<uint32_t>(local.get(),"<PreviousLevel>k__BackingField",previous);
    ba::set<uint64_t>(local.get(),"<CurrentTotalProgress>k__BackingField",wins);
    ba::set<uint64_t>(local.get(),"<PreviousTotalProgress>k__BackingField",previous);
    ba::set<uint64_t>(local.get(),"<CurrentProgressToNextLevel>k__BackingField",postgame?0:wins);
    ba::set<uint64_t>(local.get(),"<TotalProgressToNextLevel>k__BackingField",postgame?1:graduation);
    ba::set<uint64_t>(local.get(),"<PreviousProgressToNextLevel>k__BackingField",postgame?0:wins);
    ba::set<uint64_t>(local.get(),"<PreviousTotalProgressToNextLevel>k__BackingField",postgame?1:graduation);
    Root items(ba::get<Obj>(local.get(),"_rewardItems"));
    Root definitions(ba::get<Obj>(rewards.get(),"_items"));
    ba_tables::require(items.get() && definitions.get() && ba_catalog::length(definitions.get())==6,"unexpected reward definitions");
    for(int i=1;i<=(postgame?6:graduation);++i) {
        Root def(ba::read<Obj>(definitions.get(),0x20+(i-1)*sizeof(Obj)));
        Root item(ba::make("Uncapped.UI","ProgressionRewardItemRuntime"));
        ba::set<uint32_t>(item.get(),"_id",ba::get<uint32_t>(def.get(),"_id"));
        ba::set<uint32_t>(item.get(),"<RequiredLevel>k__BackingField",i);
        ba::set<uint64_t>(item.get(),"<RequiredProgress>k__BackingField",i>graduation?graduation:i);
        ba::set<Obj>(item.get(),"_reward",ba::get<Obj>(def.get(),"_reward"));
        ba::set<Obj>(item.get(),"_criteria",ba::get<Obj>(def.get(),"_criteria"));
        ba::set<int>(item.get(),"_state",i<=wins?2:0);
        ba::set<bool>(item.get(),"_justAcquired",postgame && i==wins);
        if(!postgame)ba::set<bool>(item.get(),"<ClaimAnimationFinished>k__BackingField",true);
        void* add[]={item.get()};ba::call(items.get(),"Add",1,add);
    }
    return local.get();
}
static bool openReward(Obj controller,Obj info) {
    const int wins=result.provingWins;
    if(wins<1 || wins>graduation || !result.localAI || result.id!=ba_practice::state.match ||
       ba_practice::state.mode!=1 || rewardView || !rewards.get())return false;
    Root service(ba::get<Obj>(controller,"_serviceManager"));
    Root old(ba::get<Obj>(service.get(),"_provingGrounds"));
    Root local(seriesModel(old.get(),wins,true));
    rewardView=std::make_unique<RewardView>(service.get(),old.get(),local.get());
    ba::set<int>(info,"ProvingGroundsRewardScreen",2);
    ba::set<Obj>(service.get(),"_provingGrounds",local.get());
    ba::log("Proving Grounds native reward requested: wins=%d previous=%d",wins,wins-1);
    return true;
}
// The original presenter looks up blueprints via inventory. The installed
// UnitTable carries the same entitlement -> unit link for both views.
static uint32_t blueprint(Obj item) {
    if(!item)return 0;
    Root reward(ba::get<Obj>(item,"_reward"));
    if(!reward.get() || ba::get<int>(reward.get(),"_rewardType")!=0)return 0;
    Root entries(ba::get<Obj>(reward.get(),"_items"));
    if(!entries.get() || !ba_catalog::length(entries.get()))return 0;
    const auto key=ba::get<uint32_t>(ba_catalog::arrayAt(entries.get(),0),"_id");
    Root units(ba_catalog::table("UnitTable"));
    Root rows(ba::call(units.get(),"get_Elements"));
    for(size_t i=0;i<ba_catalog::length(rows.get());++i) {
        Obj row=ba_catalog::arrayAt(rows.get(),i);
        Obj def=row?ba::get<Obj>(row,"_unitDefinition"):nullptr;
        if(!def || !key || ba::get<uint32_t>(def,"EntitlementKey")!=key)continue;
        return ba_catalog::unbox<uint32_t>(ba::call(row,"get_ID"));
    }
    return 0;
}
static void preview(Obj vm) {
    auto unit=blueprint(ba::get<Obj>(vm,"_rewardItem"));
    if(!unit)return;
    show(vm,"_rewardItemEntitlementType","set_RewardItemEntitlementType",2);
    Root viewer(ba::get<Obj>(vm,"_unitPreviewVM"));
    void* args[]={&unit};ba::call(viewer.get(),"PreviewUnit",1,args);
    ba::log("Proving Grounds blueprint: unit=%u",unit);
}
static void seriesProgress(Obj vm,int wins) {
    // The original view counts one win per individual reward. Show progress
    // across the whole series using its own bar, labels and animation.
    Root bar(ba::get<Obj>(vm,"_levelProgressBar"));
    if(!initialized(bar.get()))return;
    Root model(ba::call(bar.get(),"get_Model"));
    if(!model.get() || ba::klass(model.get())!=ba::find_class("Uncapped.UI","ProgressBarModel"))return;
    ba::set<float>(model.get(),"ProgressStartValue",0.f);
    ba::set<float>(model.get(),"ProgressEndValue",float(graduation));
    ba::set<float>(model.get(),"PreviousValue",float(wins-1));
    ba::set<float>(model.get(),"CurrentValue",float(wins));
    ba::set<uint64_t>(vm,"_previousRequiredWins",graduation);
    show(vm,"_requiredWins","set_RequiredWins",uint64_t(graduation));
    show(vm,"_currentWins","set_CurrentWins",uint64_t(wins));
    ba::call(bar.get(),"RefreshViewModel");
}
// Keep translations and unrelated views intact. Replace only the obsolete
// English closed-beta promises within this instance of the reward screen.
static void rewardLabels(Obj screen,bool menu=false) {
    Root go(ba::native<Obj(*)(Obj,Obj)>(0x6ec1a0)(screen,nullptr));
    if(!go.get())return;
    Root type(ba_tables::reflectedType("TextMeshProUGUI","TMPro"));
    Root children(ba::native<Obj(*)(Obj,Obj,bool,Obj)>(0x5089c40)(go.get(),type.get(),true,nullptr));
    if(!children.get() || ba_catalog::length(children.get())>256)return;
    int updated=0;
    for(size_t i=0;i<ba_catalog::length(children.get());++i) {
        Obj field=ba_catalog::arrayAt(children.get(),i);
        if(!field)continue;
        Root text(ba::call(field,"get_text"));
        if(!text.get())continue;
        std::string value=ba_catalog::utf8(text.get());
        const char* replacement=nullptr;
        if(value=="CLOSED BETA" || value=="Closed Beta")replacement="LOCAL LADDER";
        else if(value.find("During this ")==0 && value.find("Closed Beta")!=std::string::npos)
            replacement=profile.wins==graduation?"All units are available. Replay Proving Grounds from Play options.":
                profile.fixed?"Choose Auto in Play options to resume Proving Grounds.":
                "Select 1v1 to play your next opponent. Five wins unlock all units and team modes.";
        else if(menu && value=="1 Wins")replacement="1 Win";
        else if(menu && (value=="Next Reward" || value=="NEXT REWARD") && profile.wins==graduation)
            replacement="REWARDS";
        else if(value=="FEATURES:" || value=="Features:")replacement=menu?"FIFTH WIN":"SERIES COMPLETE";
        else if(value.find("Contracts")!=std::string::npos && value.find("XP")!=std::string::npos)
            replacement=menu?"Unlock all units and face opponents matched to your rating.":
                "All units unlocked! Your next solo opponent will be chosen by MMR.";
        if(replacement) {
            Root label(ba::str(replacement));void* args[]={label.get()};
            ba::call(field,"set_text",1,args);++updated;
        }
    }
    ba::log("Proving Grounds local labels: %d",updated);
}
static void rewardScreen(Obj controller,Obj current) {
    if(!rewardView)return;
    const auto now=GetTickCount64();
    auto& view=*rewardView;
    const auto state=ba::get<Obj>(controller,"_provingGroundsState");
    if(!state || state!=current) {
        if(view.visible || now-view.started>6000)restore();
        return;
    }
    Obj screen=ba::get<Obj>(state,"_provingGroundsResultVM");
    Obj vm=screen?ba::get<Obj>(screen,"_matchResultVM"):nullptr;
    if(!initialized(vm)) {
        if(now-view.started>4000) {
            ba::set<int>(state,"_nextScreen",7);
            ba::log("Proving Grounds unavailable, returning to menu");restore();
        }
        return;
    }
    if(!view.visible) {
        view.visible=now;
        // The view has retained the isolated runtime. Menu cleanup must
        // always use its original owner and original bot settings.
        if(ba::get<Obj>(view.service.get(),"_provingGrounds")==view.local.get())
            ba::set<Obj>(view.service.get(),"_provingGrounds",view.original.get());
        ba::log("Proving Grounds native reward visible: wins=%d local=%d item=%d acquired=%d",result.provingWins,
            ba::get<Obj>(vm,"_provingGrounds")==view.local.get(),ba::get<Obj>(vm,"_rewardItem")!=nullptr,ba::get<bool>(vm,"_justAcquired"));
        preview(vm);
        seriesProgress(vm,result.provingWins);
    }
    if(!view.labels && now-view.visible>=300) {
        view.labels=true;rewardLabels(screen);
    }
    if(proof() && now-view.visible>=3500 && !view.continued) {
        view.continued=true;capture(L"reward");ba::call(vm,"OnContinue");
        ba::log("LADDER PROOF native reward Continue (automated)");
    }
}
static void updateUI(Obj front) {
    if(!ba_local_menu::ready(front) || GetCurrentThreadId()!=ba_dedicated_session::unityThread)return;
    static ULONGLONG next=0;
    const auto now=GetTickCount64();if(now<next)return;
    next=now+200;
    try {
        if(ba_practice::active() && provingProfile(ba_practice::state.ladder,ba_practice::state.mode))
            prepareRewards();
        if(ba_dedicated_session::inMenu()) {
            restore();
            if(proof() && ba::flag(L"-grounds-picker")) {
                static ULONGLONG shot=0;
                static bool opened=false;
                if(!shot && ba_practice::editDeckButton())shot=now+1900;
                if(shot && now>=shot) {
                    shot=UINT64_MAX;
                    if(!opened) {
                        capture(L"picker");
                        Root button(ba_practice::editDeckButton());
                        Root tr(ba::call(button.get(),"get_transform")),root(ba::call(tr.get(),"get_root"));
                        Root go(ba::call(root.get(),"get_gameObject")),type(ba_tables::reflectedType("UnitDeckSlotVM","Uncapped.UI"));
                        Root slots(ba::native<Obj(*)(Obj,Obj,bool,Obj)>(0x5089c40)(go.get(),type.get(),false,nullptr));
                        ba_tables::require(ba_catalog::length(slots.get())>=8,"no native unit slots");
                        ba::call(ba_catalog::arrayAt(slots.get(),0),"OnSelectSlot");
                        opened=true;shot=now+2100;
                    } else {capture(L"units");ba::log("PG PROOF done");}
                }
            }
            if(!ba_practice::active() && ba_dedicated_session::worldIdle(ba::read<Obj>(front,0xd8)))menu();
            return;
        }
        seriesMenu(nullptr);
        if(result.id.empty() || (result.localAI?(!ba_practice::state.result || result.id!=ba_practice::state.match):
           (!ba_dedicated_results::delivered || result.id!=ba_dedicated_results::matchId)))return;
        Obj controller=ba::get<Obj>(ba::owner,"<UIPostGameController>k__BackingField");
        Obj fsm=controller?ba::get<Obj>(controller,"_fsm"):nullptr;
        Obj current=fsm?ba::get<Obj>(fsm,"_currentState"):nullptr;
        if(!current)return;
        rewardScreen(controller,current);
        if(current==ba::get<Obj>(controller,"_matchResultState"))
            resultScreen(ba::get<Obj>(current,"_matchResultVM"));
    } catch(const std::exception& e) {
        ba::log("Ladder UI unavailable: %s",e.what());next=now+1500;
    }
}
}
