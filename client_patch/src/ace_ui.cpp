#pragma once
#include <ctime>
namespace ba_ace {
using ba::Obj;
using ba_local::Root;
using ba_tables::require;
namespace ui=ba_practice_settings_ui;
using ba_match_loading::setObject;
using ba_match_loading::setValue;
static Obj button(Obj source,const char* path) {
    Root child(ui::findChild(source,path));
    return child.get()?ui::component(child.get(),"Doozy.Runtime.UIManager.Components","UIButton"):nullptr;
}
static Obj showDaily(Obj main) {
    require(loginReady,"daily track unavailable");
    Root flow(ba_pass::childVM(main,"UIMainMenuEntryPopupFlow"));
    require(flow.get(),"daily entry not found");
    Root pool(ba::get<Obj>(flow.get(),"_uiPool")),show(ba::get<Obj>(flow.get(),"_showDailyLoginReward"));
    Root services(ba::get<Obj>(ba::owner,"<ServiceManager>k__BackingField"));
    require(pool.get() && show.get() && services.get(),"daily dependencies");
    Root runtime(ba::make("Uncapped","NewPlayerDailyRewardsRuntime"));
    Root items(ba::get<Obj>(runtime.get(),"_rewardItems"));
    require(items.get(),"no items");
    ba::set<uint32_t>(runtime.get(),"<Id>k__BackingField",1);
    for(int i=0;i<days;++i) {
        Root item(ba::make("Uncapped.UI","DailyLoginRewardItemRuntime"));
        ba::set<uint32_t>(item.get(),"_id",i+1);
        ba::set<int>(item.get(),"_state",logins.dates[i]?2:0);
        ba::set<Obj>(item.get(),"_reward",gifts[i].reward->get());
        if(logins.dates[i])ba::set<int64_t>(item.get(),"_lastActioned",621355968000000000LL+864000000000LL*logins.dates[i]);
        ba_local::addItem(items.get(),item.get());
    }
    Root quests(ba_pass::childVM(main,"QuestMainMenuVM"));
    Obj events=quests.get()?ba::get<Obj>(quests.get(),"_serviceEventInformation"):nullptr;
    if(events) {
        const auto local=ba_catalog::unbox<int64_t>(ba::invoke(ba::find_class("System","DateTime"),nullptr,"get_Now",0));
        ba::set<int64_t>(events,"NextDailyLoginReward",logins.count()==days?0:
            (local&0x3fffffffffffffffLL)+ba_contracts::refresh(ba_contracts::utcSeconds()).today);
    }
    ba::set<Obj>(services.get(),"_newPlayerDailyRewardsRuntime",runtime.get());
    void* args[]={pool.get()};return ba::call(show.get(),"Show",1,args);
}
static Obj character(int id) {
    Root character(ba_bot_characters::characters.at(id));
    require(character.get(),"unknown Ace");
    return ba::get<Obj>(character.get(),"AICharacterDefinition");
}
// Use Doozy's normal click event, including its interactable and modal state.
// A managed latch lets the Unity-thread menu tick handle navigation once the
// button's own signal finishes. No native callback outlives the pooled view.
struct Click {
    Root control,event,latch,listener;
    static Obj action(Obj target) {
        auto cls=ba::klass(target);
        auto start=ba::api<Obj(*)(Obj,const char*,int)>("il2cpp_class_get_method_from_name")(cls,"Start",0);
        require(start,"missing latch");
        Root method(ba::api<Obj(*)(Obj,Obj)>("il2cpp_method_get_object")(start,cls));
        Root type(ba_tables::reflectedType("UnityAction","UnityEngine.Events"));
        void* iter=nullptr;
        while(auto fn=ba::api<Obj(*)(Obj,void**)>("il2cpp_class_get_methods")(ba::find_class("System","Delegate"),&iter)) {
            if(strcmp(ba::api<const char*(*)(Obj)>("il2cpp_method_get_name")(fn),"CreateDelegate") ||
               ba::api<uint32_t(*)(Obj)>("il2cpp_method_get_param_count")(fn)!=3)continue;
            auto param=[&](int index){return ba::api<Obj(*)(Obj)>("il2cpp_class_from_type")(
                ba::api<Obj(*)(Obj,uint32_t)>("il2cpp_method_get_param")(fn,index));};
            if(param(1)!=ba::find_class("System","Object") || param(2)!=ba::find_class("System.Reflection","MethodInfo"))continue;
            void* args[]={type.get(),target,method.get()};return ba_local::invokeMethod(fn,nullptr,args);
        }
        throw std::runtime_error("missing click listener factory");
    }
    explicit Click(Obj b):control(b),event(ba::call(b,"get_onLeftClickEvent")),
        latch(ba::make("System.Diagnostics","Stopwatch")),listener(action(latch.get())) {
        require(event.get() && listener.get(),"button event unavailable");
        setObject(event.get(),"AddListener",listener.get());
        ba::call(ba::get<Obj>(b,"Behaviours"),"Connect");
    }
    ~Click(){try{setObject(event.get(),"RemoveListener",listener.get());}catch(...){}}
    bool pressed() {
        if(!ba_tables::boolean(ba::call(latch.get(),"get_IsRunning")))return false;
        ba::call(latch.get(),"Reset");return true;
    }
};
static void visible(Obj target,bool active) {
    Root go(ba::call(target,"get_gameObject"));setValue(go.get(),"SetActive",active);
}
static Obj child(Obj parent,const char* path) {
    Obj tr=ui::findChild(parent,path);require(tr,path);return tr;
}
static void text(Obj source,const char* path,const std::string& value) {
    Root tr(child(source,path));
    Root label(ui::component(tr.get(),"TMPro","TextMeshProUGUI"));
    require(label.get(),path);
    Root localizer(ui::component(tr.get(),"UnityEngine.Localization.Components","LocalizeStringEvent"));
    if(localizer.get())setValue(localizer.get(),"set_enabled",false);
    Root str(ba::str(value.c_str()));setObject(label.get(),"set_text",str.get());
}
static void bindDaily(Obj dialog,bool fresh) {
    Root tiles(ba_pass::children(dialog,"DailyRewardItemVM"));
    require(tiles.get() && ba_catalog::length(tiles.get())==days,"daily tiles");
    visible(child(dialog,"GameObject/Dialog/DialogMain/Vertical/Content/VerticalLayout/DescriptionInfo/ClosedBetaTextContainer"),false);
    for(int i=0;i<days;++i) {
        Obj tile=ba_catalog::arrayAt(tiles.get(),i);
        const auto day=ba::get<uint32_t>(tile,"_dayCount");
        require(day>=1 && day<=days,"daily tile index");
        const auto item=gifts[day-1].item;
        Root row(ba_public_bots::cosmetics.at(item)),def(ba::call(row.get(),"get_Definition"));
        setValue(tile,"set_CosmeticType",ba::get<uint32_t>(def.get(),"Label"));
        setObject(tile,"set_CosmeticName",ba::get<Obj>(def.get(),"_localizedName"));
        setValue(tile,"set_IsJustAcquired",fresh && day==static_cast<uint32_t>(logins.count()));
        ba_pass::cosmeticIcon(ba::get<Obj>(tile,"_rewardVM"),item);
    }
    setValue(dialog,"set_HasNextReward",logins.count()<days);
    // The original timer re-enables its container even at zero. Replace
    // the localized countdown on the final day, including pooled reopens.
    if(logins.count()==days) {
        text(dialog,"GameObject/Dialog/DialogMain/Vertical/Content/VerticalLayout/DescriptionInfo/RewardText","All seven daily rewards claimed.");
        Root countdown(child(dialog,"GameObject/Dialog/DialogMain/Vertical/Content/VerticalLayout/NextRewardAvailableContainer"));
        visible(child(countdown.get(),"NextAvailableText"),false);
        Root backdrop(ui::component(countdown.get(),"UnityEngine.UI","Graphic"));
        if(backdrop.get())setValue(backdrop.get(),"set_enabled",false);
    }
}
static void travel() {
    Root controller(ba::get<Obj>(ba::owner,"<UIMenuController>k__BackingField"));
    Root graph(ba::get<Obj>(controller.get(),"_menuFlowGraph")),link(ba::make("Uncapped.UI","UILink"));
    require(graph.get(),"missing menu flow");
    ba::set<int>(link.get(),"PrefabKey",13);
    ba::native<void(*)(Obj,Obj,Obj)>(0x3d52440)(graph.get(),link.get(),nullptr);
}
static void profileModel(Obj screen,Obj front) {
    require(ba_rating::load() && profileReady,"profile data unavailable");
    Root vm(ba::get<Obj>(screen,"_playerProfileVM"));
    // Only the managed IPlayerProfile accessors are used. Never modify
    // the shared example ScriptableObject or its season and badge arrays.
    Root data(ba::api<Obj(*)(Obj)>("il2cpp_object_new")(ba::find_class("Uncapped.UI","MockPlayerProfile")));
    ba::set<int>(data.get(),"<TotalWins>k__BackingField",profile.wins);
    ba::set<int>(data.get(),"<TotalSeasonLevels>k__BackingField",ba_pass::progress.level());
    int i=0;
    for(auto field:{"<Stats1v1>k__BackingField","<Stats2v2>k__BackingField","<Stats2v2Arranged>k__BackingField"}) {
        Root stats(ba::make("Uncapped.UI","MockSeasonStats"));
        ba::set<int>(stats.get(),"<GameMode>k__BackingField",i++);
        ba::set<int>(stats.get(),"<Rating>k__BackingField",ba_rating::profile.player);
        ba::set<int>(stats.get(),"<League>k__BackingField",ba_ai_ladder::league(ba_rating::profile.player));
        ba::set<int>(stats.get(),"<Season>k__BackingField",1);
        ba::set<Obj>(data.get(),field,stats.get());
    }
    Root seasons(ba::api<Obj(*)(Obj,uintptr_t)>("il2cpp_array_new")(ba::find_class("Uncapped.UI","ISeasonStats"),0));
    ba::set<Obj>(data.get(),"<PreviousSeasonStats>k__BackingField",seasons.get());
    auto cls=ba::find_class("Uncapped.UI","PlayerProfileModel");
    Root model(ba::api<Obj(*)(Obj)>("il2cpp_object_new")(cls));
    void* args[]={ba_dedicated_deck::selected(ba::get<Obj>(front,"_accountService")),data.get()};
    ba::invoke(cls,model.get(),".ctor",2,args);
    setObject(vm.get(),"set_Model",model.get());
    Root identity(ba::get<Obj>(front,"_playerGameHandle")),named(ba::get<Obj>(identity.get(),"playerHandleWithName_"));
    setObject(vm.get(),"set_PlayerName",ba::get<Obj>(named.get(),ba::get<bool>(front,"_nameRestrictedRegion")?"filteredName_":"playerName_"));
    visible(child(screen,"SummaryTabContainer/SeasonBadgesGrid"),false);
    visible(child(screen,"TopSection/HighestCurrentSeasonStats/Rank"),false);
    text(screen,"SummaryTabContainer/HighestAllTimeSeasonStats/HighestRankStat/HighestRankName","Matches Played");
    text(screen,"SummaryTabContainer/HighestAllTimeSeasonStats/HighestRankStat/HighestRankValueFormatted",std::to_string(profile.games));
    text(screen,"SummaryTabContainer/RanksLabelContainer/RanksLabel","Shared Rating");
    text(screen,"SummaryTabContainer/SeasonBadgesLabelContainer/SeasonBadgesLabel","Aces");
    ba::log("Player profile: games=%d wins=%d rating=%d",profile.games,profile.wins,ba_rating::profile.player);
}
namespace decks=ba_dedicated_deck;
namespace looks=ba_cosmetics;
static void picture(Obj screen,const char* path,uint32_t id) {
    Root tr(child(screen,path)),vm(ui::component(tr.get(),"Uncapped","CosmeticItemVM"));
    require(vm.get(),"profile cosmetic slot");
    Root model(ba::api<Obj(*)(Obj)>("il2cpp_object_new")(ba::find_class("Uncapped","CosmeticItemModel")));
    ba::set<uint32_t>(model.get(),"Item",id);setObject(vm.get(),"set_Model",model.get());
}
static uint32_t item(const looks::Pairs& slots,uint32_t id) {
    for(auto& pair:slots)if(pair.first==id)return pair.second;
    throw std::runtime_error("missing Ace slot");
}
struct Choices {
    Root owner;
    std::array<std::unique_ptr<Click>,10> buttons;
    int selected=0;
    bool canWear=false,canUse=false;
    explicit Choices(Obj s):owner(s) {
        using ba_match_loading::Vec2;
        Root parent(child(s,"SummaryTabContainer"));
        Root original(child(parent.get(),"CustomizeSeasonBadgesButton"));
        for(int i=0;i<10;++i) {
            const std::string key="ResurrectionAce"+std::to_string(i);
            Root found(ui::findChild(parent.get(),key.c_str()));
            bool world=false;void* args[]={original.get(),parent.get(),&world};
            Root tr(found.get()?found.get():ba::invoke(ba::find_class("UnityEngine","Object"),nullptr,"Internal_CloneSingleWithParent",3,args));
            require(tr.get(),"profile button copy");
            if(!found.get()) {
                Root name(ba::str(key.c_str()));setObject(tr.get(),"set_name",name.get());
                const bool half=i==7 || i==8;
                setValue(tr.get(),"set_sizeDelta",Vec2{half?238.f:490.f,54.f});
                setValue(tr.get(),"set_anchoredPosition",Vec2{i==8?1582.f:1330.f,-45.f-64.f*(i==9?8:(std::min)(i,7))});
            }
            Root b(ui::component(tr.get(),"Doozy.Runtime.UIManager.Components","UIButton"));
            Root audio(ui::component(tr.get(),"Uncapped.UI","UIButtonAudioComponent"));
            require(b.get() && audio.get(),"profile action");
            // The screen's lifecycle owner has already injected the prefab
            // by the time we clone its inactive button. Initialize the copy
            // before it can receive hover, press or click events.
            if(!ba::get<Obj>(audio.get(),"_audioManager") || !ba::get<Obj>(audio.get(),"_selectable")) {
                Root controller(ba::get<Obj>(ba::owner,"<UIMenuController>k__BackingField"));
                Root dependencies(ba::get<Obj>(controller.get(),"_menuDependencies"));
                require(dependencies.get(),"profile menu dependencies");
                setObject(audio.get(),"Uncapped.UI.IInjectMenuDependencies.Inject",dependencies.get());
                ba::call(audio.get(),"Uncapped.Lifecycle.ICreateHandler.Create");
                require(ba::get<Obj>(audio.get(),"_audioManager") && ba::get<Obj>(audio.get(),"_selectable")==b.get(),
                    "profile button audio initialization");
            }
            visible(tr.get(),true);
            buttons[i]=std::make_unique<Click>(b.get());
        }
    }
    void label(int i,const std::string& value,bool enabled=true) {
        Obj b=buttons[i]->control.get();
        text(b,"Label_Loc",value);setValue(b,"set_interactable",enabled);
    }
    looks::Pairs outfit() const {
        auto out=looks::accepted;
        if(selected) {
            Root c(character(selected));
            const auto items=looks::saved(ba::get<Obj>(c.get(),"Cosmetics"));
            for(auto& pair:out)if(pair.first>=5 && pair.first<=7)
                for(size_t j=0;j<items.size();j+=2)if(items[j]==pair.first)pair.second=items[j+1];
        }
        return out;
    }
    Obj signature() const {
        Root c(character(selected)),deck(ba::make("Uncapped","Deck"));
        Obj source=ba::get<Obj>(c.get(),"Deck");
        require(source,"missing signature deck");
        setObject(deck.get(),"CopyFromDeck",source);
        Root data(decks::staticData(decks::account()));
        void* args[]={data.get(),decks::account()};
        ba::call(deck.get(),"AutoAssignAbilities",2,args);
        return deck.get();
    }
    void refresh() {
        Obj screen=owner.get();
        require(looks::persistenceReady && decks::account(),"no profile inventory");
        auto out=outfit();
        auto portrait=item(out,6),banner=item(out,7);
        picture(screen,"TopSection/Portriat_Generic/Avatar",portrait);
        picture(screen,"TopSection/BannerMask/GenericBannerItem",banner);
        for(int i=1;i<=7;++i)label(i-1,(selected==i?"<color=#67DAFF>":"")+ba_bot_characters::name(i)+(selected==i?"</color>":""));
        canWear=canUse=false;
        Root deck(selected?signature():decks::selected(decks::account()));
        Root vm(ba::get<Obj>(screen,"_playerProfileVM"));
        setObject(ba::get<Obj>(vm.get(),"_deckVM"),"set_Model",deck.get());
        text(screen,"SummaryTabContainer/MostPlayedDeckLabelContainer/MostPlayedDeckLabel",selected?"Signature Deck":"Selected Unit Deck");
        if(selected) {
            int tier=0;
            for(auto id:{portrait,banner,item(out,5)})if(!ba_pass::available(id))
                for(int i=0;i<ba_pass::tiers;++i)if(ba_pass::rewards[i].item==id)tier=(std::max)(tier,i+1);
            canWear=!tier && out!=looks::accepted;
            label(7,tier?"Pass Lv. "+std::to_string(tier):canWear?"Equip Ace":"Equipped",canWear);
            Root data(decks::staticData(decks::account()));
            const bool playable=decks::usable(deck.get(),data.get(),decks::account());
            Obj current=decks::selected(decks::account());
            Obj a=ba::get<Obj>(current,"_units"),b=ba::get<Obj>(deck.get(),"_units");
            require(a && b && ba_catalog::length(a)==8 && ba_catalog::length(b)==8,"profile deck size");
            bool same=true;
            for(int j=0;j<8;++j)if(ba::read<uint32_t>(a,0x20+4*j)!=ba::read<uint32_t>(b,0x20+4*j))same=false;
            canUse=playable && !same;
            label(8,same?"Deck Selected":canUse?"Use Deck":"Deck Locked",canUse);
            ba::log("Ace preview: id=%d portrait=%u banner=%u paint=%u tier=%d playable=%d",selected,portrait,banner,item(out,5),tier,playable);
        } else {
            label(7,"Equip Ace",false);label(8,"Use Deck",false);
        }
        label(9,"Daily Rewards    "+std::to_string(logins.count())+" / 7",loginReady);
    }
    int update() {
        for(int i=0;i<10;++i)if(buttons[i]->pressed()) {
            if(i<7){selected=selected==i+1?0:i+1;refresh();}
            else if(i==7 && canWear) {
                auto out=outfit();
                for(auto& slot:out)require(ba_pass::available(slot.second),"cosmetic locked");
                looks::apply(out);looks::observe();refresh();
                ba::log("Ace equipped: id=%d",selected);
            } else if(i==8 && canUse) {
                Root deck(signature()),data(decks::staticData(decks::account()));
                require(decks::usable(deck.get(),data.get(),decks::account()),"deck locked");
                setObject(decks::selected(decks::account()),"CopyFromDeck",deck.get());
                decks::savedSelection.reset();
                label(8,"Deck Selected",false);canUse=false;
                ba::log("Ace deck selected: id=%d",selected);
            } else if(i==9)return 1;
        }
        return 0;
    }
};
static void history(Obj screen) {
    Root tab(child(screen,"MatchHistoryTabContainer"));
    visible(child(tab.get(),"EmptyMatchesContainer"),profile.recent.empty());
    visible(child(tab.get(),"Scrollbar Vertical"),profile.recent.size()>3);
    Root container(child(tab.get(),"MatchHistoryListContainer"));
    visible(container.get(),false);
    if(profile.recent.empty()) {
        text(tab.get(),"EmptyMatchesContainer/NoGamesText","Complete a match to see it here.");
        return;
    }
    Root list(child(container.get(),"MatchHistoryViewport/MatchHistoryList"));
    for(int i=0;i<5;++i) {
        std::string key="ProfileMatchHistory_MatchItem";
        if(i)key+=" ("+std::to_string(i)+")";
        Root row(child(list.get(),key.c_str()));
        visible(row.get(),size_t(i)<profile.recent.size());
        if(size_t(i)>=profile.recent.size())continue;
        const auto& game=profile.recent[i];
        Root info(child(row.get(),"MatchInfoContainer"));
        visible(child(row.get(),"SelectedBorder"),false);
        text(info.get(),"GameModeContainer/GameModeText",game.players==2?"1 v 1":game.mode==5?"2 v AI":"2 v 2");
        text(info.get(),"VSContainer/VSText","VS");
        std::time_t end=static_cast<std::time_t>(game.end);std::tm utc{};char str[80]{};
        require(!gmtime_s(&utc,&end),"history date");
        std::strftime(str,sizeof str,"%d %b %Y   %H:%M UTC",&utc);
        auto elapsed=game.frames/20;
        text(info.get(),"DateContainer/DateText",std::string(game.won?"Victory":"Defeat")+"   "+std::to_string(elapsed/60)+
            (elapsed%60<10?":0":":")+std::to_string(elapsed%60)+"\n"+str);
        for(int side=0;side<2;++side) {
            Root team(child(info.get(),side?"Team2Container":"Team1Container"));
            if(!side) {
                visible(child(team.get(),"RatingWinContainer/RatingContainer"),false);
                visible(child(team.get(),"RatingWinContainer/WinIcon"),game.won);
            }
            visible(child(team.get(),"Player2Deck"),game.players==4);
            for(int j=0;j<game.players/2;++j) {
                const auto& seat=game.seats[side*game.players/2+j];
                Root card(child(team.get(),j?"Player2Deck":"Player1Deck"));
                visible(child(card.get(),"Player/PlayerContextMenu"),false);
                text(card.get(),"Player/PlayerInfo/PlayerName",side?(game.players==2?"Opponent":j?"Opponent 2":"Opponent 1"):j?"Ally":"You");
                auto art=[&](const char* path,uint32_t id,uint32_t fallback,uint32_t kind) {
                    if(looks::contains(looks::itemIds,id)) {
                        Root entry(ba_public_bots::cosmetics.at(id)),def(ba::call(entry.get(),"get_Definition"));
                        if(ba::get<uint32_t>(def.get(),"Label")==kind){picture(card.get(),path,id);return;}
                    }
                    picture(card.get(),path,fallback);
                };
                art("Player/PlayerBannerItem",seat.banner,65,3);
                art("Player/PlayerPortraitItem/Avatar",seat.portrait,66,2);
                Root grid(child(card.get(),"Deck")),vm(ui::component(grid.get(),"Uncapped.UI","DeckVM"));
                require(vm.get(),"history deck");
                Root deck(ba::make("Uncapped","Deck"));
                for(int slot=0;slot<8;++slot) {
                    auto id=seat.units[slot];void* args[]={&slot,&id};
                    ba::call(deck.get(),"set_Item",2,args);
                }
                setObject(vm.get(),"set_Model",deck.get());
            }
        }
    }
    visible(container.get(),true);
}
static auto& open=*new std::unique_ptr<Click>();
static auto& disabledPortrait=*new std::unique_ptr<Root>();
static auto& choices=*new std::unique_ptr<Choices>();
static auto& dialogue=*new std::unique_ptr<Root>();
// The game pools the main menu and disables ProfileButton on reuse.
// Its instance ID survives a match, but the binding belongs to one visit.
static void leaveMenu() {
    dialogue.reset();
    choices.reset();
    open.reset();
    disabledPortrait.reset();
}
static void present(Obj main) {
    if(dialogue || !loginReady)return;
    Root dialog(showDaily(main));require(dialog.get(),"missing daily dialog");
    dialogue=std::make_unique<Root>(dialog.get());
    const auto fresh=newDay;
    newDay=false;
    bindDaily(dialog.get(),fresh);
    ba::log("Daily rewards opened: day=%d new=%d",logins.count(),fresh);
}
static void run(Obj front,Obj main,Obj root,ULONGLONG now) {
    static int generation=0;
    const int key=ba_pass::menuView->key;
    Obj bound=open?open->control.get():disabledPortrait?disabledPortrait->get():nullptr;
    if(!bound || generation!=key || !ba_practice_maps::alive(bound)) {
        leaveMenu();
        generation=key;
        Root b(button(main,"LeftMenus/ProfileButton"));require(b.get(),"profile button");
        setValue(b.get(),"set_interactable",profileViewEnabled);
        if(profileViewEnabled)open=std::make_unique<Click>(b.get());
        else disabledPortrait=std::make_unique<Root>(b.get());
        ba::log("Profile view: enabled=%d listener=%d selectable=%d",profileViewEnabled,int(bool(open)),ui::selectable(b.get()));
    } else if(disabledPortrait && ui::selectable(bound)) {
        // A pooled menu may enable its controls again after another screen.
        setValue(bound,"set_interactable",false);
    }
    if(dialogue) {
        if(ba_practice_maps::alive(dialogue->get()) && ba_rating::initialized(dialogue->get()))return;
        dialogue.reset();
    }
    // No click listener, profile navigation or binding when the view is off.
    if(!open && !newDay)return;
    const bool click=open && open->pressed();
    Root tr(open?ui::findChild(root,"UIMenuCanvas/PlayerProfileScreen(Clone)"):nullptr);
    Root screen(tr.get()?ui::component(tr.get(),"Uncapped.UI","UISelfPlayerProfile"):nullptr);
    if(!open || !ba_rating::initialized(screen.get())) {
        choices.reset();
        if(click) {travel();return;}
        static const auto began=now;
        static const bool automated=ba::flag(L"-practice-ai-smoke") || ba::flag(L"-public-queue-smoke") ||
            ba::flag(L"-dedicated-rematch-smoke") || ba::flag(L"-community-match-host-smoke") ||
            ba::flag(L"-community-match-guest-smoke") || ba::flag(L"-native-quit-smoke");
        if(newDay && now-began>=900 && (!automated || (ba_rating::proof() && ba::flag(L"-ace-proof"))) &&
           (open?ui::selectable(open->control.get()):ui::active(main)) && ba_client::nativeIdle(front) &&
           ba::get<int>(front,"_matchmakingStatus")!=5) {
            Root popup(ba::get<Obj>(ba::owner,"<UIPopupController>k__BackingField"));
            Root stack(ba::get<Obj>(ba::owner,"<NavigationStack>k__BackingField"));
            if(popup.get() && stack.get() && !ba_native_quit::navCount(stack.get()) &&
               !ba::get<Obj>(popup.get(),"_simpleDialogObject") && !ba::get<Obj>(popup.get(),"_spinnerDialogObject"))
                present(main);
        }
        return;
    }
    if(!choices) {
        if(!ba_bot_characters::ready())return;
        profileModel(screen.get(),front);
        auto view=std::make_unique<Choices>(screen.get());
        view->refresh();
        choices=std::move(view);
        history(screen.get());
    } else if(choices->update())present(main);
}
static void tap(Obj b,const char* part="Background") {
    require(b,"missing profile control");
    Root tr(child(b,part)),face(ui::component(tr.get(),"UnityEngine.UI","Graphic"));
    Root t(ui::component(b,"Doozy.Runtime.UIManager.Triggers","PointerLeftClickTrigger"));
    require(t.get() && face.get(),"no button trigger");
    ba_practice_maps::smokeClick(b,true,t.get(),face.get());
}
// Only enabled in a private muted practice fixture with a separate profile.
static void selectTab(const char* path) {
    require(choices!=nullptr,"profile tabs unavailable");
    Root tr(child(choices->owner.get(),path));
    Root toggle(ui::component(tr.get(),"Doozy.Runtime.UIManager.Components","UIToggle"));
    require(toggle.get(),"no profile toggle");
    setValue(toggle.get(),"set_isOn",true);
}
static void exercise(ULONGLONG now) {
    if(!ba::flag(L"-ace-proof"))return;
    static int step=0;
    static ULONGLONG due=now+2600;
    if(now<due || step>=17)return;
    due=now+1250;
    auto close=[](){
        if(dialogue)tap(button(dialogue->get(),"GameObject/Dialog/DialogMain/Vertical/Buttons/CancelButton"));
    };
    if(step>=4 && step<16)require(choices!=nullptr,"profile unavailable during test");
    // Cover all seven previews before testing locked and usable actions.
    static const int previewOrder[]={2,3,5,6,7};
    static size_t preview=0;
    if(step==4 && preview<std::size(previewOrder)) {
        if(preview)require(choices->selected==previewOrder[preview-1],"Ace preview did not change");
        tap(choices->buttons[previewOrder[preview]-1]->control.get());
        ++preview;due=now+550;return;
    }
    if(step==4)require(choices->selected==7,"last Ace preview did not change");
    if(step==5)require(choices->selected==4,"fourth Ace preview did not change");
    if(step==7)require(choices->selected==1,"first Ace preview did not change");
    switch(++step) {
        case 1:ba_rating::capture(L"daily");break;
        case 2:close();break;
        case 3:require(open!=nullptr,"missing profile control");tap(open->control.get(),"Portrait_Generic");break;
        case 4:require(choices!=nullptr,"profile click failed");ba_rating::capture(L"profile");break;
        case 5:tap(choices->buttons[3]->control.get());break;
        case 6:ba_rating::capture(L"locked");break;
        case 7:tap(choices->buttons[0]->control.get());break;
        case 8:if(choices->canWear)tap(choices->buttons[7]->control.get());break;
        case 9:if(choices->canUse)tap(choices->buttons[8]->control.get());break;
        case 10:ba_rating::capture(L"worn");break;
        case 11:tap(choices->buttons[9]->control.get());break;
        case 12:require(dialogue!=nullptr,"reopen failed");ba_rating::capture(L"review");break;
        case 13:close();break;
        case 14:selectTab("TopSection/ProfileTabsContainer/MatchHistoryTab");break;
        case 15:ba_rating::capture(L"history");break;
        case 16:ba::call(button(choices->owner.get(),"BackButton"),"Click");break;
        case 17:require(!choices,"profile back failed");ba_rating::capture(L"back");ba::log("ACE PROBE done");break;
    }
}
static void exerciseReturn(Obj main,ULONGLONG now) {
    if(!ba_practice::completed || ba_practice::active() || !ba::flag(L"-ace-return-proof"))return;
    static int step=0;
    static ULONGLONG due=now+1400;
    if(now<due || step>=7)return;
    due=now+1200;
    switch(++step) {
        case 1:{
            Root current(button(main,"LeftMenus/ProfileButton"));
            require(open && open->control.get()==current.get(),"stale profile control");
            require(ui::selectable(current.get()),"disabled post-match profile control");
            tap(current.get(),"Portrait_Generic");break;
        }
        case 2:
            // The pooled screen remembers the tab selected before the match.
            require(choices!=nullptr,"post-match profile click failed");
            selectTab("TopSection/ProfileTabsContainer/SummaryTab");break;
        case 3:
            require(choices!=nullptr,"post-match summary unavailable");
            ba_rating::capture(L"return-profile");tap(choices->buttons[2]->control.get());break;
        case 4:
            require(choices && choices->selected==3,"post-match preview failed");
            selectTab("TopSection/ProfileTabsContainer/MatchHistoryTab");break;
        case 5:ba_rating::capture(L"return-history");break;
        case 6:require(choices!=nullptr,"lost post-match profile");
            ba::call(button(choices->owner.get(),"BackButton"),"Click");break;
        case 7:require(!choices,"post-match profile back failed");ba::log("ACE RETURN done");break;
    }
}
static void menu(Obj front,Obj main,Obj root,ULONGLONG now) {
    static ULONGLONG retry=0;
    if(now<retry)return;
    try {
        run(front,main,root,now);
        if(profileViewEnabled && ba_rating::proof()) {
            exercise(now);
            exerciseReturn(main,now);
        }
    } catch(const std::exception& e) {
        ba::log("Player profile UI unavailable: %s",e.what());
        retry=now+3500;
    }
}
}
