#pragma once
// Bind the installed Warpath screen and show a local XP summary alongside
// match results. Both views follow the original menu lifecycle.
namespace ba_pass {
using ba_match_loading::Vec2;
using ba_match_loading::Color;
using ba_match_loading::setValue;
using ba_match_loading::setObject;
using ba_match_loading::add;

struct Surface {
    std::vector<std::unique_ptr<Root>> nodes;
    Root font;
    explicit Surface():font(ba::invoke(ba::find_class("TMPro","TMP_Settings"),nullptr,"get_defaultFontAsset",0)){}
    Obj box(Obj parent,Vec2 anchor,Vec2 pos,Vec2 size,Color color) {
        Obj go=ba_match_loading::makeObject("Warpath",nodes);
        Root rect(ba_practice_maps::rectangle(go,parent,anchor,anchor,
                                              {.5f,.5f},pos,size));
        Root bg(add(go,"UnityEngine.UI","Image"));
        setValue(bg.get(),"set_color",color);
        setValue(bg.get(),"set_raycastTarget",false);
        return rect.get();
    }
    void text(Obj parent,const std::string& value,float x,float y,float w,float h,float pt,int alignment=513) {
        Obj go=ba_match_loading::makeObject("WarpathLabel",nodes);
        Root rect(ba_practice_maps::rectangle(go,parent,{.5f,.5f},{.5f,.5f},{.5f,.5f},{x,y},{w,h}));
        Root tmp(add(go,"TMPro","TextMeshProUGUI"));
        setObject(tmp.get(),"set_font",font.get());
        setValue(tmp.get(),"set_raycastTarget",false);
        setValue(tmp.get(),"set_alignment",alignment);
        setValue(tmp.get(),"set_fontSize",pt);
        setValue(tmp.get(),"set_enableAutoSizing",true);
        setValue(tmp.get(),"set_fontSizeMin",pt*.7f);
        setValue(tmp.get(),"set_fontSizeMax",pt);
        Root caption(ba::str(value.c_str()));setObject(tmp.get(),"set_text",caption.get());
    }
    void bar(Obj parent,float y,float width) {
        const float fraction=progress.xp==maxXP?1.f:float(progress.xp%step)/step;
        box(parent,{.5f,.5f},{0,y},{width,6},{.10f,.19f,.28f,1});
        if(fraction>0)box(parent,{.5f,.5f},{(fraction-1)*width/2,y},{fraction*width,6},{.20f,.80f,1,1});
    }
    void clear() {
        if(!nodes.empty())ba_practice_maps::destroy(nodes.front()->get());
        nodes.clear();
    }
};

static std::string meter() {
    return progress.xp==maxXP?"COMPLETE":std::to_string(progress.xp%step)+" / 5500 XP";
}
static std::string level() {return "LEVEL "+std::to_string(progress.level())+" / 20";}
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
static Obj model(Obj front) {
    Root pass(ba::make("Uncapped","BattlePassRuntime"));
    Obj p=pass.get();
    ba::set<Obj>(p,"_accountService",ba::get<Obj>(front,"_accountService"));
    Root stats(ba::make("Uncapped","StatSourceCollection"));
    Root dict(ba::get<Obj>(stats.get(),"_statSources"));
    int key=2;uint64_t total=progress.xp;
    void* args[]={&key,&total};ba::call(dict.get(),"set_Item",2,args);
    ba::set<Obj>(p,"_statSourceCollection",stats.get());
    ba::set<uint32_t>(p,"<Id>k__BackingField",1);
    ba::set<uint32_t>(p,"<BattlePassId>k__BackingField",1);
    ba::set<uint64_t>(p,"<MaxLevelProgress>k__BackingField",maxXP);
    ba::set<uint32_t>(p,"<CurrentLevel>k__BackingField",progress.level());
    ba::set<uint32_t>(p,"<PreviousLevel>k__BackingField",progress.level());
    ba::set<uint64_t>(p,"<CurrentTotalProgress>k__BackingField",total);
    ba::set<uint64_t>(p,"<PreviousTotalProgress>k__BackingField",total);
    ba::set<uint64_t>(p,"<CurrentProgressToNextLevel>k__BackingField",total%step);
    ba::set<uint64_t>(p,"<PreviousProgressToNextLevel>k__BackingField",total%step);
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
        ba::set<bool>(item.get(),"<ClaimAnimationFinished>k__BackingField",true);
        void* addItem[]={item.get()};ba::call(items.get(),"Add",1,addItem);
    }
    return p;
}
static auto& summary=*new std::unique_ptr<Surface>();
static std::string resultId;
// Warpath resolves its thumbnail and large preview via remote inventory.
// Bind the installed cosmetic instead, within this screen's own pooled views.
static void icon(Obj box,uint32_t level) {
    Obj reward=ba::get<Obj>(box,"_rewardItemVM");
    Obj view=ba::get<Obj>(reward,"_previewUIObject");
    auto type=ba::find_class("Uncapped","CosmeticItemVM");
    if(!view || ba::klass(view)!=type) {
        auto prefab=ba::get<uint32_t>(reward,"_cosmeticItemRewardPrefab");
        void* args[]={&prefab};ba::call(reward,"AssignPreviewUIObject",1,args);
        view=ba::get<Obj>(reward,"_previewUIObject");
        require(view && ba::klass(view)==type,"missing cosmetic reward view");
    }
    auto id=rewards.at(level-1).item;
    Obj old=ba::call(view,"get_Model");
    if(old && ba::get<uint32_t>(old,"Item")==id)return;
    Root data(ba::api<Obj(*)(Obj)>("il2cpp_object_new")(ba::find_class("Uncapped","CosmeticItemModel")));
    ba::set<uint32_t>(data.get(),"Item",id);
    setObject(view,"set_Model",data.get());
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
static void labels(Obj screen,bool button) {
    Root fields(children(screen,"TextMeshProUGUI","TMPro"));
    for(size_t i=0;i<ba_catalog::length(fields.get());++i) {
        Obj field=ba_catalog::arrayAt(fields.get(),i);
        Root text(ba::call(field,"get_text"));
        if(!text.get())continue;
        auto value=ba_catalog::utf8(text.get());
        const char* replacement=nullptr;
        if(button) {
            if(value=="SEASON 0" || value=="Season 0")replacement="WARPATH";
        } else if(value=="CLOSED BETA" || value=="Closed Beta")replacement="LOCAL PASS";
        else if(value.find("All premium Warpath")==0)
            replacement=progress.all?"All cosmetics available. Matches still earn XP.":"Earn XP in matches. Equip your rewards in Cosmetics.";
        else if(value.find("Season 0 - The North Star")==0)replacement="Season 1 - The North Star";
        if(replacement){Root label(ba::str(replacement));setObject(field,"set_text",label.get());}
    }
}
struct Menu {
    int key;
    ULONGLONG labelAt=0;
    Root pass;
    uint32_t first=0,shown=0;
    explicit Menu(Obj front,int id):key(id),pass(model(front)){}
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
        Root slots(children(vm,"ProgressionRewardItemVM"));
        uint32_t start=0,last=0;
        Obj focus=nullptr;
        for(size_t i=0;i<ba_catalog::length(slots.get());++i) {
            Obj box=ba_catalog::arrayAt(slots.get(),i);
            Obj grant=ba::call(box,"get_Model");
            if(!grant || !ba_rating::initialized(box))continue;
            auto pos=ba::get<uint32_t>(grant,"<RequiredLevel>k__BackingField");
            require(pos && pos<=tiers,"unexpected pass level");
            if(!start)start=pos;
            if(first!=start)icon(box,pos);
            if(pos==target())focus=box;
            last=pos;
        }
        if(!start)return;
        Obj selected=ba::get<Obj>(vm,"_currentSelectedRewardItem");
        if(!first){
            labels(vm,false);
            if(!selected && focus) {
                ba::call(focus,"OnItemSelected");
                selected=ba::get<Obj>(vm,"_currentSelectedRewardItem");
            }
        }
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
    exercise(main,vm,now);
}
static void result(Obj vm) {
    if(resultId==shownMatch)return;
    auto s=std::make_unique<Surface>();
    Root parent(ba::call(vm,"get_transform"));
    const int n=progress.level();
    const bool gained=(progress.xp-earnedXP)/step<n;
    const std::string title="<color=#FFCC44>BATTLE PASS</color>";
    const std::string points="<color=#69E49B>+"+std::to_string(earnedXP)+" XP</color>";
    const std::string status=gained?"<color=#69E49B>EARNED</color>":
        n==tiers?"":"<color=#68DCFF>NEXT</color>";
    const std::string item=gained?rewards[n-1].label:n==tiers?"All 20 rewards earned":rewards[n].label;
    const Color bg{.03f,.075f,.13f,.96f};
    if(shownMode==1) {
        Root card(s->box(parent.get(),{.5f,.24f},{},{800,114},bg));
        s->text(card.get(),title+"     "+level(),0,29,740,36,22);
        s->text(card.get(),points+"      "+meter(),0,29,740,34,21,516);
        s->bar(card.get(),0,740);
        s->text(card.get(),status+"     "+item,0,-28,740,38,22,514);
    } else {
        // The second row of team decks extends to just above Continue.
        Root card(s->box(parent.get(),{.5f,.29f},{},{406,184},bg));
        s->text(card.get(),title+"     "+level(),0,61,370,32,21,514);
        s->text(card.get(),points+"     "+meter(),0,27,370,31,20,514);
        s->bar(card.get(),0,350);
        s->text(card.get(),status,0,-25,350,28,17,514);
        s->text(card.get(),item,0,-55,376,34,21,514);
    }
    resultId=shownMatch;summary=std::move(s);
    ba::log("Battle Pass summary: tier=%d new=%d",n,gained);
}
static void updateUI(Obj front) {
    if(!catalog || !ba_local_menu::ready(front) || GetCurrentThreadId()!=ba_dedicated_session::unityThread)return;
    static ULONGLONG next=0;
    static bool failed=false;
    const auto now=GetTickCount64();if(failed || now<next)return;
    next=now+90;
    try {
        if(ba_dedicated_session::inMenu()) {
            if(summary){summary->clear();summary.reset();}
            if(ba_practice::active() || !ba_dedicated_session::worldIdle(ba::read<Obj>(front,0xd8)))return;
            Obj controller=ba::get<Obj>(ba::owner,"<UIMenuController>k__BackingField");
            Obj main=controller?ba::get<Obj>(controller,"_mainMenu"):nullptr;
            if(main && (menuView || ba_rating::initialized(main)))menu(front,main,now);
            return;
        }
        menuView.reset();
        if(shownMatch.empty() || !((ba_practice::state.result && shownMatch==ba_practice::state.match) ||
            (ba_dedicated_results::delivered && shownMatch==ba_dedicated_results::matchId)))return;
        Obj controller=ba::get<Obj>(ba::owner,"<UIPostGameController>k__BackingField");
        Obj fsm=controller?ba::get<Obj>(controller,"_fsm"):nullptr;
        Obj current=fsm?ba::get<Obj>(fsm,"_currentState"):nullptr;
        if(current && current==ba::get<Obj>(controller,"_matchResultState")) {
            Obj vm=ba::get<Obj>(current,"_matchResultVM");
            if(ba_rating::initialized(vm))result(vm);
        }
    } catch(const std::exception& e){ba::log("Battle Pass UI unavailable: %s",e.what());failed=true;}
}
}
