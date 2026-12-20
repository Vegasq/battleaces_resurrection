#pragma once
#include <map>
// Explicit owned-client diagnostics only. Invoke original UI callbacks and read
// the authored footer; do not write settings, create game state, or fake status.
namespace ba_settings_status_smoke {
using ba::Obj;using ba_local::Root;
namespace ui=ba_practice_settings_ui;
static unsigned stage=0,generation=0;
static ULONGLONG due=0,deadline=0;
static bool finished=false;
static auto& retired=*new std::unique_ptr<Root>();
static auto& controller=*new std::unique_ptr<Root>();
static auto& show=*new std::unique_ptr<Root>();
static std::wstring capturePath;
static bool matchMode(){return ba::flag(L"-settings-status-smoke-match");}
static bool offlineMode(){return ba::flag(L"-settings-status-smoke-offline");}
static void next(unsigned value,unsigned delay=500) {stage=value;due=GetTickCount64()+delay;deadline=GetTickCount64()+30000;}
static Obj screen() {
    if(!matchMode())return ui::settingsScreen();
    if(!show)return nullptr;
    Obj value=ba::get<Obj>(show->get(),"_uiObject");
    if(!value || !ba::get<bool>(value,"_isInitialized") || !ui::active(value))return nullptr;
    ui::require(ui::exact(value,"Uncapped.UI","UIOptionsMenu") && ui::row && ui::row->screen.get()==value,
        "status smoke acquired in-match Settings ownership differs");
    return value;
}
static bool openMatch(Obj front) {
    if(ba_client::worldOwner!=ba_client::Owner::Remote || ba_dedicated_session::inMenu())return false;
    Root server(ba::read<Obj>(front,0xd8)),sim(ba::read<Obj>(server.get(),0x140));
    if(!sim.get() || !ba::read<bool>(sim.get(),0x1a0) || ba::read<int>(sim.get(),0xac)<40)return false;
    Root type(ui::reflectedType("Uncapped","ConcedeFlowUIController"));void* args[]={type.get()};
    Root values(ba::invoke(ba::find_class("UnityEngine","Resources"),nullptr,"FindObjectsOfTypeAll",1,args));
    for(size_t i=0;i<ui::arrayCount(values.get(),64);++i) {
        Obj value=ui::arrayItem(values.get(),i);
        if(ba::get<Obj>(value,"_simulation")!=sim.get() || !ui::active(value))continue;
        ui::require(!controller,"status smoke ambiguous in-match controller");controller=std::make_unique<Root>(value);
    }
    if(!controller)return false;
    ui::require(ba::get<Obj>(controller->get(),"_signalRouter")==ba::read<Obj>(ba::owner,0x238),
        "status smoke in-match signal owner differs");
    // Original build37822 TryShowOptionsConcedeView, also used by replay smoke.
    ba::native<void(*)(Obj,Obj)>(0x3b44490)(controller->get(),nullptr);
    ba::log("SETTINGS STATUS SMOKE original in-match options opened: remoteWorld=1 nativeCallback=1");return true;
}
static bool clickMatchSettings() {
    ui::require(controller!=nullptr,"status smoke controller missing");
    Root source(ba::get<Obj>(controller->get(),"_showOptionsComponent"));
    Root path(ui::findChild(controller->get(),"OptionsSelector/VerticalButtons/ShowOptionsMenuButton"));
    ui::require(ui::exact(source.get(),"Uncapped.UI","ShowUIObjectComponent") && path.get() &&
        ui::component(path.get(),"Uncapped.UI","ShowUIObjectComponent")==source.get(),"status smoke in-match Settings hierarchy differs");
    Root button(ui::component(path.get(),"Doozy.Runtime.UIManager.Components","UIButton"));
    Root id(ba::get<Obj>(button.get(),"Id"));
    ui::require(ui::exact(button.get(),"Doozy.Runtime.UIManager.Components","UIButton") && id.get() &&
        !ba::get<bool>(id.get(),"Custom") && ba_catalog::utf8(ba::get<Obj>(id.get(),"Category"))=="Game" &&
        ba_catalog::utf8(ba::get<Obj>(id.get(),"Name"))=="ShowOptionsMenu","status smoke in-match button ID differs");
    if(!ui::selectable(button.get()))return false;
    Root input(ui::component(path.get(),"Uncapped","BindUISelectableToInputAction"));
    Root event(ba::get<Obj>(input.get(),"ClickEvent")),group(ba::get<Obj>(event.get(),"m_PersistentCalls"));
    Root calls(ba::get<Obj>(group.get(),"m_Calls"));
    ui::require(calls.get() && ba_local::count(calls.get())==2,"status smoke in-match click binding count differs");
    for(int i=0;i<2;++i) {
        Root call(ui::item(calls.get(),i));
        ui::require(ba::get<Obj>(call.get(),"m_Target")== (i?ba::get<Obj>(controller->get(),"_optionsConcedeView"):source.get()) &&
            ba_catalog::utf8(ba::get<Obj>(call.get(),"m_MethodName"))==(i?"Hide":"Show") &&
            ba::get<int>(call.get(),"m_CallState")!=0,"status smoke in-match click binding target differs");
    }
    show=std::make_unique<Root>(source.get());
    // Unlike MainMenu's Doozy signal route, this button's native input binder
    // owns the Show/Hide callback chain. UIButton.Click alone does not invoke
    // it. Dispatch its verified existing UnityEvent without replacing handlers.
    ba::call(event.get(),"Invoke");
    ba::log("SETTINGS STATUS SMOKE original in-match Settings ClickEvent: bindingTargetsVerified=1 serializedCallbacks=1 mouseInput=0");return true;
}
static void verify(const char* phase,bool online) {
    const auto& value=ba_settings_status_ui::view;Obj current=screen();
    ui::require(current && ui::row && value && !ba_settings_status_ui::failed &&
        value->screen.get()==current && value->generation==ui::releases && ui::active(value->text.get()),
        "status smoke footer missing or wrong owner");
    Root text(ba::call(value->text.get(),"get_text"));const auto actual=ba_catalog::utf8(text.get());
    ui::require(actual==ba_settings_status_ui::label() && actual.find("Resurrection "+ba_settings_connection::buildLabel())!=std::string::npos &&
        ba_settings_connection::statusLine().rfind(online?"Online":"Offline",0)==0 && actual.find("Server: ")!=std::string::npos,
        "status smoke expected footer state differs");
    Root raycast(ba::call(value->text.get(),"get_raycastTarget")),rich(ba::call(value->text.get(),"get_richText"));
    ui::require(!ba_match_loading::boolean(raycast.get()) && !ba_match_loading::boolean(rich.get()),"status smoke footer input/markup policy differs");
    Root parent(ba::call(ba::call(value->object.get(),"get_transform"),"get_parent"));
    ui::require(parent.get()==ui::findChild(current,"GameObject"),"status smoke footer is outside native Settings panel");
    Root children(ba::call(parent.get(),"get_childCount"));unsigned matches=0;
    const int count=ui::integer(children.get());ui::require(count>=1 && count<=64,"status smoke panel child bound");
    for(int i=0;i<count;++i) {
        void* args[]={&i};Root child(ba::call(parent.get(),"GetChild",1,args)),name(ba::call(child.get(),"get_name"));
        if(ba_catalog::utf8(name.get())=="BattleAcesResurrectionSettingsStatus")++matches;
    }
    ui::require(matches==1,"status smoke duplicate footer child");
    ba::log("SETTINGS STATUS SMOKE readback: phase=%s online=%d active=1 ownedLabels=1 raycast=0 richText=0 text=%s",
        phase,online,ba_catalog::quote(actual).c_str());
}
static void capture(const char* phase) {
    const std::string suffix="settings-status-"+std::to_string(GetCurrentProcessId())+"-"+phase+".png";
    capturePath=ba_export::moduleDirectory()+L"investigation\\runtime\\"+std::wstring(suffix.begin(),suffix.end());
    ui::require(GetFileAttributesW(capturePath.c_str())==INVALID_FILE_ATTRIBUTES && GetLastError()==ERROR_FILE_NOT_FOUND,
        "status smoke capture path already exists");
    Root name(ba::api<Obj(*)(const wchar_t*,int32_t)>("il2cpp_string_new_utf16")(capturePath.data(),static_cast<int32_t>(capturePath.size())));
    void* args[]={name.get()};ba::invoke(ba::find_class("UnityEngine","ScreenCapture"),nullptr,"CaptureScreenshot",1,args);
    ba::log("SETTINGS STATUS SMOKE capture scheduled: phase=%s engineFile=1",phase);
}
static bool captured() {
    WIN32_FILE_ATTRIBUTE_DATA data{};
    if(!GetFileAttributesExW(capturePath.c_str(),GetFileExInfoStandard,&data))return false;
    ui::require(!(data.dwFileAttributes&(FILE_ATTRIBUTE_DIRECTORY|FILE_ATTRIBUTE_REPARSE_POINT)) && !data.nFileSizeHigh,
        "status smoke invalid capture file");
    return data.nFileSizeLow>1024;
}
static bool close() {
    Obj current=screen();if(!current)return false;
    Root path(ui::findChild(current,"GameObject/Bottom Buttons/BackButton"));
    Root button(ui::component(path.get(),"Doozy.Runtime.UIManager.Components","UIButton"));ui::checkButton(button.get(),"Back");
    if(!ui::selectable(button.get()))return false;
    ui::require(ba_settings_status_ui::view!=nullptr,"status smoke footer missing before close");
    retired=std::make_unique<Root>(ba_settings_status_ui::view->object.get());generation=ui::releases;
    ba::native<void(*)(Obj,Obj)>(0x89fe30)(button.get(),nullptr);return true;
}
static bool released() {
    if(ui::releases==generation || ba_settings_status_ui::view || ui::row)return false;
    if(retired && ba::read<Obj>(retired->get(),0x10))return false;
    retired.reset();ba::log("SETTINGS STATUS SMOKE released: nativeOwnerReleased=1 ownedChildDestroyed=1");return true;
}
// Use only the authored tutorial deck and its actual production abilities.
static std::map<uint32_t,uint32_t> tutorialKeys;
static void prepareTutorial(Obj data){
    using ba_bootstrap::item;
    if(ba::flag(L"-tutorial-expand-smoke") && ba::flag(L"-tutorial-menu-smoke") &&
       ba::argument(L"-local-profile=","").rfind("checktutorial_",0)==0){
        Obj cfg=ba::get<Obj>(data,"gameConfig_");
        Obj a=item(ba::get<Obj>(cfg,"armies_"),0);
        Obj units=ba::get<Obj>(ba::get<Obj>(a,"deck_"),"units_");
        Obj abilities=ba::get<Obj>(cfg,"abilities_");
        tutorialKeys.clear();
        for(int i=0;i<ba_local::count(abilities);++i){
            Obj ab=item(abilities,i),create=ba::call(ab,"get_CreateUnitFromDeckAbility");
            if(!create)continue;
            int slot=ba::get<int>(create,"deckSlot_");
            if(slot>=0 && slot<ba_local::count(units))
                tutorialKeys[ba_lan_smoke::unitAt(units,slot)]=ba::get<uint32_t>(ab,"key_");
        }
    }
}
static void tutorialActions(){
    Obj services=ba::read<Obj>(ba::owner,0x38),server=ba::read<Obj>(services,0x18);
    Obj sim=ba::read<Obj>(server,0x140);if(!sim || !ba::read<bool>(sim,0x1a0))return;
    Obj player=ba::read<Obj>(sim,0x90);if(!player || ba::read<int>(sim,0xac)<60)return;
    int army=ba::read<int>(player,0x38);ui::require(army==0,"tutorial local army");
    Root type(ui::reflectedType("Uncapped.ObjectiveFramework","ObjectiveController"));
    void* args[]={type.get()};
    Root list(ba::invoke(ba::find_class("UnityEngine","Resources"),nullptr,"FindObjectsOfTypeAll",1,args));
    for(size_t i=0;i<ui::arrayCount(list.get(),128);++i){
        Obj entry=ui::arrayItem(list.get(),i);
        Root owner(ba::get<Obj>(entry,"_objectiveOwner"));
        if(!owner.get() || !ba::get<bool>(entry,"_loadingFinished") ||
            ba::get<Obj>(owner.get(),"_objectiveController")!=entry)continue;
        Root objective(ba::get<Obj>(owner.get(),"_activeObjective"));
        if(!objective.get())continue;
        auto label=ui::objectName(objective.get());
        static std::string prior;
        due=GetTickCount64()+500;
        Root conditions(ba::get<Obj>(objective.get(),"Conditions"));
        ui::require(conditions.get() && !strcmp(ba_dedicated_session::className(conditions.get()),"Condition[]"),"tutorial conditions");
        auto condition=[&](const char* name)->Obj{
            for(size_t j=0;j<ui::arrayCount(conditions.get(),16);++j){
                Obj cond=ui::arrayItem(conditions.get(),j);
                if(cond && !strcmp(ba_dedicated_session::className(cond),name))return cond;
            }
            return nullptr;
        };
        auto has=[&](const char* part){return label.find(part)!=std::string::npos;};
        const bool expansion=has("_Expand_") && has("_2_Build");
        const bool missionTwo=ba_client::tutorialMode==100;
        Obj pair=missionTwo?condition("TwoUnitTypesProduced"):nullptr;
        Obj show=missionTwo?condition("ShowIntelligenceBar"):nullptr;
        Obj hover=missionTwo?condition("MouseoverIntelligenceBarUnit"):nullptr;
        Obj release=missionTwo?condition("WaitIntelligenceBarRelease"):nullptr;
        Obj intel=show?show:hover?hover:release;
        const bool produce=(pair || condition("UnitTypeProduced")) && !expansion && label!="2_Expand_2_Built";
        const bool tech=condition("TechUpCondition")!=nullptr;
        static unsigned attempts=0;
        static auto& alternate=*new std::unique_ptr<Root>();
        static uint64_t lease=0;
        if(lease!=ba_client::worldLease){
            alternate.reset();prior.clear();lease=ba_client::worldLease;
        }
        if(label!=prior){
            deadline=due+90000;attempts=0;prior=label;
            ba::log("Tutorial smoke objective=%s frame=%d",label.c_str(),ba::read<int>(sim,0xac));
        }else if(!intel && !produce && !tech && !expansion && !condition("SetRallyPointCondition") &&
            !condition("CastAbilityOnMapCondition") && !has("_SelectAll") && !has("_SelectHQ"))return;
        ++attempts;
        if(intel){
            // Private input driver only. Exercise the HUD on the active simulation
            // without sending keyboard or pointer events to the user's desktop.
            Root bar(ba::get<Obj>(intel,"_intelligenceBar"));
            if(!bar.get())return;
            ui::require(ui::exact(bar.get(),"Uncapped.UI","UIIntelligenceBar") &&
                ba::get<Obj>(bar.get(),"_simulation")==sim,"tutorial intel HUD ownership");
            if(release && ba::get<bool>(bar.get(),"<IsMouseHover>k__BackingField")){
                uint64_t empty=0;void* params[]={&empty};
                ba::call(bar.get(),"OnEndHoverPlayerDeckUnit",1,params);
            }
            ba::set<bool>(bar.get(),"_showDecks",!release);
            if(hover){
                const int side=ba::get<int>(hover,"ArmyId");
                const uint32_t id=ba::get<uint32_t>(hover,"UnitType");
                Root data(ba::get<Obj>(sim,"_staticGameData"));
                ui::require(data.get() && (side==0 || side==1) && id,"tutorial hover target");
                Root entity(ba::native<Obj(*)(Obj,uint32_t,Obj)>(0x3e720b0)(data.get(),id,nullptr));
                ui::require(entity.get() && ba::read<uint32_t>(entity.get(),0x10)==id,"tutorial hover config");
                struct {Obj config;int armyId;int padding;} signal{entity.get(),side,0};
                void* params[]={&signal};
                ba::call(bar.get(),"OnStartHoverPlayerDeckUnit",1,params);
            }
        }else if(produce){
            uint32_t unit=75;
            if(missionTwo){
                if(pair){
                    Obj changed=ba::get<Obj>(sim,"FrameUpdatedEvent");
                    Root listeners(ba::call(changed,"GetInvocationList"));
                    Obj tracker=nullptr;
                    for(size_t n=0;n<ba_catalog::length(listeners.get());++n){
                        Obj target=ba::call(ba_catalog::arrayAt(listeners.get(),n),"get_Target");
                        if(target && ba::klass(target)==ba::find_class("Uncapped.Systems","ConditionStatsTrackingSystem")){
                            tracker=target;break;
                        }
                    }
                    ui::require(tracker,"tutorial production tracker");
                    auto missing=[&](bool first){
                        uint32_t id=ba::get<uint32_t>(pair,first?"UnitType1":"UnitType2");
                        Obj filter=ba::get<Obj>(pair,first?"_filter1":"_filter2");
                        void* args[]={&army,&id,filter,pair};
                        int produced=ba_catalog::unbox<int>(ba::call(tracker,"UnitProduced",4,args));
                        int needed=ba::get<int>(pair,first?"RequiredCountNumber1":"RequiredCountNumber2");
                        if(attempts%6==1)ba::log("Tutorial smoke counts unit=%u produced=%d required=%d",id,produced,needed);
                        return produced<needed?id:0u;
                    };
                    uint32_t first=missing(true),second=missing(false);
                    unit=first?first:second;
                    if(!unit)return;
                }else unit=ba::get<uint32_t>(condition("UnitTypeProduced"),"UnitType");
            }else if(has("4_Tech") || has("5_Attack"))unit=76;
            else if(has("6_Build") || has("7_Attack"))unit=74;
            else if(!has("3a_") && !has("3b_"))unit=attempts%3==0?74:attempts%3==1?76:75;
            auto key=tutorialKeys.at(unit);
            Root game(ba::get<Obj>(ba::owner,"<PlayerGameInstance>k__BackingField"));
            Root data(ba::get<Obj>(sim,"_staticGameData"));
            Root ability(ba::native<Obj(*)(Obj,uint32_t,Obj)>(0x3e722d0)(data.get(),key,nullptr));
            ui::require(game.get() && ability.get() && ba::read<Obj>(game.get(),0x10)==sim &&
                !strcmp(ba_dedicated_session::className(ability.get()),"CreateUnitFromDeckAbilityConfig"),"tutorial production ability");
            alignas(8) unsigned char empty[24]={};bool met=false;
            bool queued=ba::native<bool(*)(Obj,Obj,Obj,bool*,const void*,Obj)>(0x3b15510)
                (game.get(),player,ability.get(),&met,empty,nullptr);
            if(attempts==1 || attempts%10==0)ba::log("Tutorial smoke production unit=%u queued=%d met=%d",unit,queued,met);
        }else if(auto rally=condition("SetRallyPointCondition")){
            Root target(ba::get<Obj>(rally,"MapTarget"));ui::require(target.get(),"tutorial rally target");
            // The game compares the previous and current rally positions.
            // If the first order did not move it, briefly rally at this
            // mission's earlier expansion or attack marker before retrying.
            Obj destination=attempts%3==2 && alternate?alternate->get():target.get();
            ui::require(!alternate || alternate->get()!=target.get(),"tutorial needs a distinct rally point");
            void* params[]={&army,destination};ba::call(owner.get(),"SetRallyPoint",2,params);
            due+=800;
        }else if(tech){
            Root ability(ba::get<Obj>(condition("TechUpCondition"),"UpgradeAbility"));
            ui::require(ability.get(),"tutorial tech ability");
            void* params[]={&army,ability.get()};ba::call(owner.get(),"ArmyTechUp",2,params);
            due+=4500;
        }else if(auto attack=condition("CastAbilityOnMapCondition")){
            Root target(ba::get<Obj>(attack,"MapTarget"));ui::require(target.get(),"tutorial attack target");
            if(missionTwo && !alternate)alternate=std::make_unique<Root>(target.get());
            void* params[]={target.get(),&army,&army};ba::call(owner.get(),"AttackMove",3,params);due+=3000;
        }else if(has("_SelectAll")){
            Root selector(ba::get<Obj>(ba::owner,"<UnitSelector>k__BackingField"));
            int group=0;void* params[]={&group};ba::call(selector.get(),"ActuateControlGroup",1,params);
        }else if(label=="2_Expand_2_Built" || expansion){
            void* params[]={&army};ba::call(owner.get(),"BuildExpansion",1,params);
        }else if(auto pan=condition("CameraMoveCondition")){
            Root marker(ba::get<Obj>(pan,"MapMarker"));ui::require(marker.get(),"missing tutorial marker");
            if(!alternate)alternate=std::make_unique<Root>(marker.get());
            void* params[]={marker.get()};ba::call(owner.get(),"PanCamera",1,params);
        }else if(label.find("_SelectHQ")!=std::string::npos){
            Root selector(ba::get<Obj>(ba::owner,"<UnitSelector>k__BackingField"));
            ba::call(selector.get(),"OnSelectHQ");
        }
        return;
    }
    Root data(ba::call(ba::owner,"get_MatchDataManager"));
    Obj info=ba::get<Obj>(data.get(),"_matchInfo");
    Root state(ba::read<Obj>(ba::owner,ba_client::tutorialMode==100?0x300:0x2f8));
    ba::log("Tutorial smoke waiting: mode=%d completed=%d ui=%d success=%d sent=%d",
        info?ba::get<int>(info,"GameMode"):-1,info && ba::get<bool>(info,"MatchCompleted"),
        ba::read<bool>(state.get(),ba_client::tutorialMode==100?0x22:0x40),ba::read<bool>(state.get(),ba_client::tutorialMode==100?0x23:0x41),ba::read<bool>(state.get(),ba_client::tutorialMode==100?0x25:0x42));
    due=GetTickCount64()+1000;
}
static void update(Obj front) {
    const bool online=ba::flag(L"-public-tutorial-first-smoke") && ba::flag(L"-public-queue-smoke") &&
        ba::flag(L"-tutorial-menu-return-smoke") && !ba::flag(L"-play-offline");
    if(ba::flag(L"-tutorial-menu-smoke") && ba::unified() && (ba::flag(L"-play-offline") || online) &&
        ba::argument(L"-local-profile=","").rfind("checktutorial_",0)==0 && !finished) {
        try {
            const auto now=GetTickCount64();
            if(!deadline){next(0,3000);return;}
            if(now<due)return;
            Obj machine=ba::read<Obj>(ba::owner,0x2b0);
            Obj second=ba::read<Obj>(ba::owner,0x300);
            if(stage==4 && machine && second && ba::get<Obj>(machine,"_currentState")==second &&
               ba_client::tutorialMode!=100){
                static bool requested=false;
                ui::require(now<deadline+90000,"second tutorial intro timeout");
                due=now+500;
                if(requested)return;
                Root type(ui::reflectedType("Uncapped","TutorialBotMatchScreenVM"));
                void* args[]={type.get()};
                Root values(ba::invoke(ba::find_class("UnityEngine","Resources"),nullptr,"FindObjectsOfTypeAll",1,args));
                for(size_t i=0;i<ui::arrayCount(values.get(),32);++i){
                    Obj view=ui::arrayItem(values.get(),i);
                    if(!ba_rating::initialized(view) || !ui::active(view))continue;
                    requested=true;ba::call(view,"OnContinue");
                    ba::log("Tutorial smoke native second mission Continue");next(4,10000);deadline=now+120000;break;
                }
                return;
            }
            if(stage==4 && !ba_client::tutorialWorld() && ba_dedicated_session::inMenu()){
                if(online && (!ba_community_native::installed || !ba_client::deckReady()))return;
                returned=true;finished=true;
                ba::log("Tutorial smoke completed and returned: online=%d",online);
                return;
            }
            if(stage==4 && ba_client::tutorialWorld() && ba_client::tutorialDelivered==ba_client::worldLease){
                static ULONGLONG endDeadline=0;
                static uint64_t lastLease=0;
                if(lastLease!=ba_client::worldLease){
                    lastLease=ba_client::worldLease;endDeadline=now+75000;
                }
                ui::require(now<endDeadline,"tutorial result timeout");
                due=now+1000;
                Obj server=ba::read<Obj>(front,0xd8);
                if(!server || !ba_dedicated_session::worldIdle(server))return;
                Root state(ba::read<Obj>(ba::owner,ba_client::tutorialMode==100?0x300:0x2f8));
                Obj post=ba::get<Obj>(ba::owner,"<UIPostGameController>k__BackingField");
                Obj fsm=post?ba::get<Obj>(post,"_fsm"):nullptr;
                Obj result=post?ba::get<Obj>(post,"_matchResultState"):nullptr;
                Obj current=fsm?ba::get<Obj>(fsm,"_currentState"):nullptr;
                ba::log("Tutorial smoke postgame=%s ui=%d success=%d sent=%d",
                    current?ba_dedicated_session::className(current):"none",ba::read<bool>(state.get(),ba_client::tutorialMode==100?0x22:0x40),
                    ba::read<bool>(state.get(),ba_client::tutorialMode==100?0x23:0x41),ba::read<bool>(state.get(),ba_client::tutorialMode==100?0x25:0x42));
                if(!result || current!=result)return;
                Obj vm=ba::get<Obj>(result,"_matchResultVM"),nav=vm?ba::get<Obj>(vm,"_navigationStack"):nullptr;
                static uint64_t continued=0;
                Obj list=nav?ba::get<Obj>(nav,"_navigationStack"):nullptr;
                int count=list?ba_local::count(list):-1;
                Obj top=count>0?ui::item(list,count-1):nullptr;
                ba::log("Tutorial result navigation: vm=%d nav=%d count=%d top=%s",
                    vm!=nullptr,nav!=nullptr,count,top?ba_dedicated_session::className(top):"none");
                if(top && ui::exact(top,"Uncapped.UI","ModalConfirmVM")){
                    Obj model=ba::get<Obj>(top,"_model");
                    if(model)ba::log("Tutorial dialog title=%.100s body=%.160s",
                        ba_catalog::localized(ba::get<Obj>(model,"Title")).c_str(),
                        ba_catalog::localized(ba::get<Obj>(model,"Body")).c_str());
                }
                if(continued!=ba_client::worldLease && count==0){
                    continued=ba_client::worldLease;ba::call(vm,"OnContinue");
                    ba::log("Tutorial smoke native result Continue");
                }
                return;
            }
            ui::require(now<deadline,"tutorial smoke deadline");
            if(online && stage==0){
                if(!ba_community_native::installed || !ba_client::deckReady() || !ba_client::nativeIdle(front))return;
                if(generation){
                    returned=true;finished=true;
                    ba::log("Tutorial smoke returned with authenticated deck");return;
                }
                ba::log("Tutorial smoke starting with authenticated deck");
            }
            if(stage==0) {
                if(ba_local_menu::ready(front) && ba_dedicated_session::inMenu() && ui::openSettings())next(1,1000);
            }else if(stage==1) {
                if(screen() && ui::selectGeneral(screen(),true))next(2,1000);
            }else if(stage==2 && screen()) {
                ba::call(screen(),"OnPlayFTUEButtonClicked");
                ba::log("Tutorial smoke General callback invoked");
                if(ba::flag(L"-tutorial-expand-smoke")){next(4,12000);deadline=now+120000;}
                else if(ba::flag(L"-tutorial-menu-return-smoke") && generation==0)next(3,18000);
                else finished=true;
            }else if(stage==4 && ba_client::tutorialWorld() && ba_local::ready.load()){
                tutorialActions();
            }else if(stage==3 && ba_client::tutorialWorld() && ba_local::ready.load()) {
                Obj state=ba::read<Obj>(ba::owner,0x2f8);
                Root signal(ba::make("Uncapped.UI.Signals","DisconnectQuitGameSignal"));
                void* args[]={signal.get()};ba::call(state,"OnDisconnectQuitGame",1,args);
                ba::log("Tutorial smoke invoked native disconnect quit");
                ++generation;next(0,3000);
            }
        }catch(const std::exception& error){finished=true;ba::log("Tutorial smoke failed stage=%u reason=%s",stage,error.what());}
        return;
    }
    if(!ba::flag(L"-settings-status-smoke") || finished)return;
    try {
        ui::require(ui::unityThread() && ba::unified(),"status smoke requires owned unified Unity client");
        const auto now=GetTickCount64();if(!deadline){next(0,2500);deadline=now+90000;return;}
        if(now<due)return;ui::require(now<deadline,"status smoke stage deadline");
        ui::require(!ba_settings_status_ui::failed,"status renderer failed");
        if(stage==0) {
            if(matchMode()){if(openMatch(front))next(10);}
            else if(ba_local_menu::ready(front) && ba_dedicated_session::inMenu() && ui::openSettings())next(1);
        }else if(stage==10) {if(clickMatchSettings())next(1);}
        else if(stage==1) {
            if(!screen() || !ba_settings_status_ui::view)return;
            verify("initial",!offlineMode());capture("initial");next(2);
        }else if(stage==2) {
            if(!captured() || !ui::selectGeneral(screen(),true))return;next(3);
        }else if(stage==3) {
            verify("general",!offlineMode());capture("general");next(4);
        }else if(stage==4) {if(captured() && close())next(5);}
        else if(stage==5) {
            if(!released())return;
            if(matchMode()){finished=true;controller.reset();show.reset();ba::log("SETTINGS STATUS SMOKE passed: scope=in-match online=1 released=1 nativeCallbacks=1");}
            else if(ui::openSettings())next(6);
        }else if(stage==6) {
            if(!screen() || !ui::selectGeneral(screen(),true))return;next(7);
        }else if(stage==7) {
            verify("reopened",!offlineMode());capture("reopened");
            ba::log("SETTINGS STATUS SMOKE ready for owned disconnect: offlineMode=%d",offlineMode());next(8);
        }else if(stage==8) {
            if(!captured())return;
            if(!offlineMode() && ba_settings_connection::statusLine().rfind("Offline",0)!=0)return;
            verify("offline",false);capture("offline");next(9);
        }else if(stage==9) {if(captured() && close())next(11);}
        else if(stage==11 && released()) {
            finished=true;ba::log("SETTINGS STATUS SMOKE passed: scope=menu onlineDrop=%d reopen=1 released=1 nativeCallbacks=1",!offlineMode());
        }
    }catch(const std::exception& error) {finished=true;ba::log("SETTINGS STATUS SMOKE failed: stage=%u reason=%s",stage,error.what());}
}
}
