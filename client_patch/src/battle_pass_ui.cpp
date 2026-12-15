#pragma once
// Bind the installed Warpath menu and original post-game screens.
namespace ba_pass {
using ba_match_loading::setValue;
using ba_match_loading::setObject;

static Obj children(Obj source,const char* name,const char* ns="Uncapped.UI") {
    require(source,"no UI source");
    Root go(ba::call(source,"get_gameObject"));
    Root type(ba_tables::reflectedType(name,ns));
    return ba::native<Obj(*)(Obj,Obj,bool,Obj)>(0x5089c40)(go.get(),type.get(),false,nullptr);
}
static Obj childVM(Obj source,const char* name) {
    Root found(children(source,name));
    return found.get() && ba_catalog::length(found.get())?ba_catalog::arrayAt(found.get(),0):nullptr;
}
}
#include "contracts_ui.cpp"
namespace ba_pass {
static Obj model(Obj account,int earned=0) {
    const uint64_t previous=progress.xp-earned;
    Root pass(ba::make("Uncapped","BattlePassRuntime"));
    Obj p=pass.get();
    ba::set<Obj>(p,"_accountService",account);
    Root stats(ba::make("Uncapped","StatSourceCollection"));
    Root dict(ba::get<Obj>(stats.get(),"_statSources"));
    int key=2;uint64_t total=progress.xp;
    void* args[]={&key,&total};ba::call(dict.get(),"set_Item",2,args);
    ba::set<Obj>(p,"_statSourceCollection",stats.get());
    ba::set<uint32_t>(p,"<Id>k__BackingField",1);
    ba::set<uint32_t>(p,"<BattlePassId>k__BackingField",1);
    ba::set<uint64_t>(p,"<MaxLevelProgress>k__BackingField",maxXP);
    ba::set<uint32_t>(p,"<CurrentLevel>k__BackingField",progress.level());
    ba::set<uint32_t>(p,"<PreviousLevel>k__BackingField",uint32_t(previous/step));
    ba::set<uint64_t>(p,"<CurrentTotalProgress>k__BackingField",total);
    ba::set<uint64_t>(p,"<PreviousTotalProgress>k__BackingField",previous);
    ba::set<uint64_t>(p,"<CurrentProgressToNextLevel>k__BackingField",total%step);
    ba::set<uint64_t>(p,"<PreviousProgressToNextLevel>k__BackingField",previous%step);
    ba::set<uint64_t>(p,"<TotalProgressToNextLevel>k__BackingField",step);
    ba::set<uint64_t>(p,"<PreviousTotalProgressToNextLevel>k__BackingField",step);
    Root items(ba::get<Obj>(p,"_rewardItems"));
    require(items.get(),"no reward list");
    // The two source tracks reuse grant IDs. Use the unique local level
    // as row identity and retain the original criteria and cosmetic.
    for(int i=1;i<=tiers;++i) {
        Obj def=rewards[i-1].definition->get();
        Root item(ba::make("Uncapped","BattlePassItemRuntime"));
        ba::set<uint32_t>(item.get(),"_id",i);
        ba::set<uint32_t>(item.get(),"<RequiredLevel>k__BackingField",i);
        ba::set<uint64_t>(item.get(),"<RequiredProgress>k__BackingField",i*step);
        ba::set<Obj>(item.get(),"_reward",ba::get<Obj>(def,"_reward"));
        ba::set<Obj>(item.get(),"_criteria",ba::get<Obj>(def,"_criteria"));
        ba::set<int>(item.get(),"_state",i<=progress.level()?2:0);
        const bool acquired=i>int(previous/step) && i<=progress.level();
        ba::set<bool>(item.get(),"_justAcquired",acquired);
        ba::set<bool>(item.get(),"<ClaimAnimationFinished>k__BackingField",!acquired);
        void* addItem[]={item.get()};ba::call(items.get(),"Add",1,addItem);
    }
    return p;
}
// Warpath resolves its thumbnail and large preview via remote inventory.
// Bind the installed cosmetic instead, within this screen's own pooled views.
static void cosmeticIcon(Obj reward,uint32_t id) {
    Obj view=ba::get<Obj>(reward,"_previewUIObject");
    auto type=ba::find_class("Uncapped","CosmeticItemVM");
    if(!view || ba::klass(view)!=type) {
        auto prefab=ba::get<uint32_t>(reward,"_cosmeticItemRewardPrefab");
        void* args[]={&prefab};ba::call(reward,"AssignPreviewUIObject",1,args);
        view=ba::get<Obj>(reward,"_previewUIObject");
        require(view && ba::klass(view)==type,"missing cosmetic reward view");
    }
    Obj old=ba::call(view,"get_Model");
    if(old && ba::get<uint32_t>(old,"Item")==id)return;
    Root data(ba::api<Obj(*)(Obj)>("il2cpp_object_new")(ba::find_class("Uncapped","CosmeticItemModel")));
    ba::set<uint32_t>(data.get(),"Item",id);
    setObject(view,"set_Model",data.get());
}
static void icon(Obj box,uint32_t level) {
    cosmeticIcon(ba::get<Obj>(box,"_rewardItemVM"),rewards.at(level-1).item);
}
static void preview(Obj vm,uint32_t level) {
    Obj viewer=ba::get<Obj>(vm,"_cosmeticItemPreviewVM");
    auto id=rewards.at(level-1).item;
    Root row(ba_public_bots::cosmetics.at(id));
    require(row.get() && viewer,"missing preview cosmetic");
    ba_rating::show(vm,"_previewItemEntitlementType","set_PreviewItemEntitlementType",1);
    void* args[]={row.get()};ba::call(viewer,"PreviewCosmeticItem",1,args);
    if(ba_rating::proof())require(ba::get<uint32_t>(viewer,"_selectedCosmeticItem")==id,"preview binding mismatch");
    ba::log("Battle Pass preview: level=%u cosmetic=%u",level,id);
}
static void labels(Obj screen,bool button,bool results=false) {
    Root fields(children(screen,"TextMeshProUGUI","TMPro"));
    const auto hint=ba_contracts::summary();
    const auto gained=results?ba_contracts::earnings():std::string{};
    for(size_t i=0;i<ba_catalog::length(fields.get());++i) {
        Obj field=ba_catalog::arrayAt(fields.get(),i);
        Root text(ba::call(field,"get_text"));
        if(!text.get())continue;
        auto value=ba_catalog::utf8(text.get());
        const char* replacement=nullptr;
        if(button) {
            if(value=="SEASON 0" || value=="Season 0")replacement="WARPATH";
        } else if(value=="CLOSED BETA" || value=="Closed Beta")replacement=hint.empty()?"LOCAL PASS":"WAR CREDITS";
        else if(!hint.empty() && value.find("All premium Warpath")==0)replacement=hint.c_str();
        else if(value.find("All premium Warpath")==0)
            replacement=progress.level()==tiers?"All rewards earned. Equip them in Cosmetics.":
                progress.all?"All cosmetics available. Matches still earn XP.":"Earn XP in matches. Equip your rewards in Cosmetics.";
        else if(value.find("Season 0 - The North Star")==0)replacement=gained.empty()?"Season 1 - The North Star":gained.c_str();
        if(replacement){Root label(ba::str(replacement));setObject(field,"set_text",label.get());}
    }
}
// Both reward carousels recycle their item views on a page turn.
static Obj bindPage(Obj vm,uint32_t& first,uint32_t target=0) {
    Obj focus=nullptr;
    Root slots(children(vm,"ProgressionRewardItemVM"));
    uint32_t start=0,last=0;
    for(size_t i=0;i<ba_catalog::length(slots.get());++i) {
        Obj box=ba_catalog::arrayAt(slots.get(),i);
        Obj grant=ba::call(box,"get_Model");
        if(!grant || !ba_rating::initialized(box))continue;
        auto pos=ba::get<uint32_t>(grant,"<RequiredLevel>k__BackingField");
        require(pos && pos<=tiers,"unexpected pass level");
        if(!start)start=pos;
        if(first!=start)icon(box,pos);
        if(pos==target)focus=box;
        last=pos;
    }
    if(!start)return nullptr;
    // The beta prefab appends locked teaser cells for levels 21-30.
    // These have no grant definitions, so omit that decorative group.
    if(start!=first && last==tiers) {
        Root transforms(children(vm,"Transform","UnityEngine"));
        for(size_t i=0;i<ba_catalog::length(transforms.get());++i) {
            Obj t=ba_catalog::arrayAt(transforms.get(),i);
            if(ba_practice_settings_ui::objectName(t)=="TempRewardsGrid") {
                Root go(ba::call(t,"get_gameObject"));setValue(go.get(),"SetActive",false);break;
            }
        }
    }
    if(start!=first)ba::log("Battle Pass page: first=%u count=%zu",start,ba_catalog::length(slots.get()));
    first=start;
    return focus;
}
struct Menu {
    int key,contractDay=0;
    ULONGLONG labelAt=0;
    Root pass;
    uint32_t first=0,shown=0;
    explicit Menu(Obj front,int id):key(id),pass(model(ba::get<Obj>(front,"_accountService"))){}
    uint32_t target() const {return progress.level()==tiers?tiers:progress.level()+1;}
    void display(Obj vm) {
        // On reopening a pooled screen the same model can survive while
        // all of its item views have been released. Rebuild those bindings.
        Obj bound=ba::call(vm,"get_Model");
        if(!first || bound!=pass.get()) {
            if(bound==pass.get())ba::call(vm,"RefreshViewModel");
            else setObject(vm,"set_Model",pass.get());
            shown=first=0;
            int index=int(target())-1;
            bool animate=false;
            void* args[]={&index,&animate};ba::call(vm,"SelectItemByLevel",2,args);
        }
        ba_rating::show(vm,"_showLevelPurchaseButton","set_ShowLevelPurchaseButton",false);
        const bool opening=!first;
        Obj focus=bindPage(vm,first,target());
        if(!first)return;
        Obj selected=ba::get<Obj>(vm,"_currentSelectedRewardItem");
        if(opening){
            labels(vm,false);
            if(!selected && focus) {
                ba::call(focus,"OnItemSelected");
                selected=ba::get<Obj>(vm,"_currentSelectedRewardItem");
            }
        }
        auto pos=selected?ba::get<uint32_t>(selected,"<RequiredLevel>k__BackingField"):0;
        if(pos && pos!=shown){preview(vm,pos);shown=pos;}
    }
};
static auto& menuView=*new std::unique_ptr<Menu>();
// Only the isolated profile harness can drive the original Doozy buttons.
static void exercise(Obj main,Obj vm,ULONGLONG now) {
    if(!ba_rating::proof() || !ba::flag(L"-warpath-proof"))return;
    namespace ui=ba_practice_settings_ui;
    static ULONGLONG due=now+2800;
    enum Stage {open,initial,firstTile,afterTiles=firstTile+tiers,back,reopen,again,close,done};
    static int stage=open;
    if(now<due || stage>done)return;
    due=now+550;
    if(stage==open || stage==reopen) {
        require(!vm,"Warpath Back did not close");
        Root transform(ui::findChild(main,"LeftMenus/LeftButtons/BattlepassButton"));
        require(transform.get(),"missing Warpath button");
        Root button(ui::component(transform.get(),"Doozy.Runtime.UIManager.Components","UIButton"));
        require(button.get() && ui::selectable(button.get()),"Warpath unavailable");
        ba::call(button.get(),"Click");due=now+1550;
    } else if(stage==done) {
        require(!vm,"Warpath remained open");ba::log("PASS PROOF done");
    } else {
        require(vm,"Warpath failed to open");
        if(stage==initial || stage==again) {
            require(menuView->shown==menuView->target(),"wrong first selection");
            ba_rating::capture(stage==initial?L"pass":L"passAgain");
            due=now+300;
        } else if(stage==back || stage==close) {
            Root control(ui::findChild(vm,"BackButtonContainer/BackButton"));
            require(control.get(),"missing Back");
            Root button(ui::component(control.get(),"Doozy.Runtime.UIManager.Components","UIButton"));
            require(button.get(),"missing Back button");
            ba::call(button.get(),"Click");due=now+900;
        } else {
            auto level=uint32_t(stage-firstTile+1);
            if(level>1)require(menuView->shown==level-1,"Warpath click failed");
            if(level==4)ba_rating::capture(L"passCore");
            if(level==15)ba_rating::capture(L"passPortrait");
            if(stage==afterTiles) {
                ba_rating::capture(L"passLast");
                stage=back;due=now+400;return;
            }
            Root boxes(children(vm,"ProgressionRewardItemVM"));
            Obj hit=nullptr;
            for(size_t i=0;i<ba_catalog::length(boxes.get());++i) {
                Obj box=ba_catalog::arrayAt(boxes.get(),i);
                Obj grant=ba::call(box,"get_Model");
                if(grant && ba::get<uint32_t>(grant,"<RequiredLevel>k__BackingField")==level)hit=box;
            }
            if(!hit) {
                ba::call(vm,level<menuView->first?"GoToPreviousPage":"GoToNextPage");
                return;
            }
            Root button(ui::component(hit,"Doozy.Runtime.UIManager.Components","UIButton"));
            require(button.get(),"missing track item button");
            Root trigger(ui::component(hit,"Doozy.Runtime.UIManager.Triggers","PointerLeftClickTrigger"));
            require(trigger.get(),"missing left click trigger");
            ba_practice_maps::smokeClick(button.get(),true,trigger.get());
            ba::log("PASS PROOF click=%u",level);
        }
    }
    ++stage;
}
static void menu(Obj front,Obj main,ULONGLONG now) {
    const int key=ba_catalog::unbox<int>(ba::call(main,"GetInstanceID"));
    if(!menuView || menuView->key!=key) {
        Root button(childVM(main,"BattlepassProgressVM"));
        require(button.get(),"no progress button");
        auto m=std::make_unique<Menu>(front,key);
        setObject(button.get(),"set_Model",m->pass.get());
        m->labelAt=now+500;
        menuView=std::move(m);
        ba::log("Battle Pass menu: level=%d",progress.level());
    }
    if(menuView->labelAt && now>=menuView->labelAt) {
        Root button(childVM(main,"BattlepassProgressVM"));
        if(button.get())labels(button.get(),true);
        menuView->labelAt=0;
    }
    Root parent(ba::call(main,"get_transform")),root(ba::call(parent.get(),"get_root"));
    namespace ui=ba_practice_settings_ui;
    Root screen(ui::findChild(root.get(),"UIMenuCanvas/BattlepassMainScreen(Clone)"));
    Obj vm=screen.get()?ui::component(screen.get(),"Uncapped.UI","BattlepassMainScreenVM"):nullptr;
    if(!ba_rating::initialized(vm))vm=nullptr;
    if(vm)menuView->display(vm);
    else menuView->shown=menuView->first=0;
    ba_credits::menu(main,root.get(),now);
    ba_contracts::menu(root.get(),menuView->contractDay);
    ba_ace::menu(front,main,root.get(),now);
    ba_library::menu(front,main,now);
    exercise(main,vm,now);
}
// The post-game controller reads its own ServiceManager when entering
// QuestProgress (match XP) and Battlepass. Only this controller sees the
// presentation models. Leave the real season, profile and match untouched.
struct PostGame {
    Root controller,service,display,match,view,pass;
    ULONGLONG since=0;
    int page=0;
    bool continued=false,labelsReady=false;
    uint32_t shown=0,first=0,animatedLevel=0;
    explicit PostGame(Obj owner,bool custom)
        :controller(owner),service(ba_dedicated_results::require(ba::get<Obj>(owner,"_serviceManager"),"no post-game service")),
         display(ba::call(service.get(),"MemberwiseClone")),
         match(ba_dedicated_results::require(ba::get<Obj>(owner,"_matchData"),"no post-game match")),
         view(custom?ba::call(match.get(),"MemberwiseClone"):nullptr),
         pass(model(ba_dedicated_results::require(ba::get<Obj>(service.get(),"<AccountService>k__BackingField"),"no post-game account"),earnedXP)) {
        Root season(ba::make("Uncapped","SeasonRuntime"));
        ba::set<Obj>(season.get(),"_battlePass",pass.get());
        ba::set<Obj>(display.get(),"<CurrentSeason>k__BackingField",season.get());
        // The original QuestProgressModel requires lists and an active
        // filter even with no live daily/weekly quests. Supply empty ones.
        Root account(ba::call(ba::get<Obj>(display.get(),"<AccountService>k__BackingField"),"MemberwiseClone"));
        Root quests(ba::api<Obj(*)(Obj)>("il2cpp_object_new")(ba::find_class("Uncapped","QuestManager")));
        void* args[]={nullptr};ba::call(quests.get(),".ctor",1,args);
        ba::set<Obj>(account.get(),"_questManager",quests.get());
        ba::set<Obj>(display.get(),"<AccountService>k__BackingField",account.get());
        if(custom) {
            // The beta excluded custom matches. Only the post-game view
            // may show the XP that our local season already awarded.
            Root info(ba::call(ba_dedicated_results::require(ba::get<Obj>(match.get(),"_matchInfo"),"no custom result"),"MemberwiseClone"));
            ba::set<bool>(info.get(),"IsCustomGame",false);
            ba::set<Obj>(view.get(),"_matchInfo",info.get());
        }
    }
    void restore() {
        if(ba::get<Obj>(controller.get(),"_serviceManager")==display.get())
            ba::set<Obj>(controller.get(),"_serviceManager",service.get());
        if(view.get() && ba::get<Obj>(controller.get(),"_matchData")==view.get())
            ba::set<Obj>(controller.get(),"_matchData",match.get());
    }
};
static auto& post=*new std::unique_ptr<PostGame>();
static void closeResult() {
    if(post){post->restore();post.reset();}
}
static bool eligible() {
    return catalog && earnedXP>0 && !shownMatch.empty() &&
        ((ba_practice::state.result && shownMatch==ba_practice::state.match) ||
         (ba_dedicated_results::delivered && shownMatch==ba_dedicated_results::matchId));
}
static bool openResult(Obj controller,bool custom) {
    if(!eligible())return false;
    if(post)return post->controller.get()==controller;
    auto p=std::make_unique<PostGame>(controller,custom);
    try {
        ba::set<Obj>(controller,"_serviceManager",p->display.get());
        if(custom)ba::set<Obj>(controller,"_matchData",p->view.get());
    } catch(...) {p->restore();throw;}
    post=std::move(p);
    ba::log("Battle Pass native results requested: previous=%d current=%d custom=%d",
        progress.xp-earnedXP,progress.xp,custom);
    return true;
}
static void result(ULONGLONG now) {
    auto& p=*post;
    Obj controller=p.controller.get();
    Obj fsm=ba::get<Obj>(controller,"_fsm");
    Obj state=fsm?ba::get<Obj>(fsm,"_currentState"):nullptr;
    if(!state){closeResult();return;}
    const bool xp=state==ba::get<Obj>(controller,"_questProgressState");
    if(!xp && state!=ba::get<Obj>(controller,"_battlepassState"))return;
    const int page=xp?1:2;
    if(page!=p.page) {
        p.page=page;p.since=now;p.continued=p.labelsReady=false;p.shown=0;
        ba::log("Battle Pass native page: %d",page);
    }
    Obj vm=ba::get<Obj>(state,xp?"_questProgressVM":"_postGameBattlepassVM");
    if(!ba_rating::initialized(vm)) {
        if(now-p.since>4000) {
            ba::set<int>(state,"_nextScreen",7);
            ba::log("Battle Pass native page unavailable, returning to menu");
            closeResult();
        }
        return;
    }
    if(!p.labelsReady && now-p.since>=300) {
        labels(vm,false,true);p.labelsReady=true;
        if(xp)ba_contracts::prices(vm);
    }
    if(xp) {
        if(!p.shown) {
            p.shown=1;
            ba_contracts::result(vm);
            ba::log("Battle Pass native XP: match=%llu total=%llu",
                ba::get<uint64_t>(vm,"_matchXp"),ba::get<uint64_t>(vm,"_totalXpGained"));
        }
    } else {
        // Both native screens retain their own model after TransitionIn.
        // Additional rewards must read the original (empty) service data.
        if(!p.first)p.restore();
        // Claim completion refreshes the native tile from the retired
        // inventory. Rebind the installed cosmetic when the bar rolls over.
        const auto level=ba::get<uint32_t>(vm,"_progressBarLevel");
        if(p.animatedLevel!=level){p.animatedLevel=level;p.first=0;}
        bindPage(vm,p.first);
        Obj selected=ba::get<Obj>(vm,"_currentSelectedRewardItem");
        const uint32_t pos=selected?ba::get<uint32_t>(selected,"<RequiredLevel>k__BackingField"):0;
        if(pos && pos<=tiers && p.shown!=pos) {
            preview(vm,pos);p.shown=pos;
            ba::log("Battle Pass native track: model=%d selected=%u level=%u",
                ba::call(vm,"get_Model")==p.pass.get(),pos,ba::get<uint32_t>(vm,"_progressBarLevel"));
        }
    }
    // Continue only a diagnostic flow that drove the preceding result button.
    const bool automated=(ba_practice::state.continued && ba::flag(L"-practice-ai-smoke")) ||
        (ba_dedicated_session::smokeContinueIssued && ba::flag(L"-dedicated-rematch-smoke")) ||
        (ba_community_match::probeStage==6 && (ba::flag(L"-community-match-host-smoke") || ba::flag(L"-community-match-guest-smoke")));
    if(automated && !p.continued && now-p.since>=(xp?2400:ba_rating::proof()?9000:2600)) {
        p.continued=true;
        if(!xp)ba::log("Battle Pass automated check: level=%u progress=%llu glitch=%d claim=%d",
            ba::get<uint32_t>(vm,"_progressBarLevel"),ba::get<uint64_t>(vm,"_currentLevelProgress"),
            ba::get<bool>(vm,"_shouldPlayItemGlitchAnimation"),ba::get<bool>(vm,"_shouldPlayItemClaimAnimation"));
        ba_rating::capture(xp?L"match-xp":L"warpath");
        ba::log("Battle Pass native Continue: page=%d (automated)",page);
        ba::call(vm,"OnContinue");
    }
}
static void updateUI(Obj front) {
    if(!catalog || !ba_local_menu::ready(front) || GetCurrentThreadId()!=ba_dedicated_session::unityThread)return;
    static ULONGLONG next=0;
    const auto now=GetTickCount64();if(now<next)return;
    next=now+90;
    try {
        if(ba_dedicated_session::inMenu()) {
            closeResult();
            if(ba_practice::active() || !ba_dedicated_session::worldIdle(ba::read<Obj>(front,0xd8)))return;
            Obj controller=ba::get<Obj>(ba::owner,"<UIMenuController>k__BackingField");
            Obj main=controller?ba::get<Obj>(controller,"_mainMenu"):nullptr;
            if(main && (menuView || ba_rating::initialized(main)))menu(front,main,now);
            return;
        }
        if(menuView) {
            ba_credits::leave();
            ba_library::leave();
            ba_ace::leaveMenu();
            menuView.reset();
        }
        if(post)result(now);
    } catch(const std::exception& e){ba::log("Battle Pass UI unavailable: %s",e.what());next=now+1500;}
}
}
