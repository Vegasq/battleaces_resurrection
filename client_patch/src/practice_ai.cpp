#pragma once
#include "ai_ladder_profile.hpp"
// Local AI coordinator, deliberately separate from dedicated match seats.
// Original-build evidence: docs/try-deck-ai-native.txt. Opt-in until qualified.
namespace ba_practice {
using ba::Obj;using ba_local::Root;
namespace wire=ba_community_wire;
enum class Phase {Idle,Reserving,Building,Loading,Running,Result,Returning,Failed};
struct Bot {
    uint32_t army=1,profile=18,difficulty=18,portrait=0,banner=0;
    std::string name="Practice AI";
    std::unique_ptr<Root> identity,deck,ai,process;
    bool requested=false,joinPending=false,ready=false,joined=false;
    ULONGLONG requestedAt=0;
};
struct State {
    Phase phase=Phase::Idle;
    ba_match_loading::Ticket loadingTicket=0;
    ba_match_search::Ticket searchTicket=0;
    std::unique_ptr<Root> front,controller,human,humanDeck,encoded,completionInfo,completionUI;
    ba_cosmetics::FrozenLoadout humanCosmetics;
    bool inheritedHumanDeck=false;
    bool humanCosmeticsProven=false;
    bool humanInGameIdentity=false,humanResultIdentity=false,humanResultCaptured=false;
    std::vector<Bot> bots;
    std::string match;
    uint32_t request=0;
    int mode=4;
    ba_ai_ladder::Match ladder{};
    ba_practice_maps::Map map=ba_practice_maps::Map::Standard;
    uint64_t worldLease=0;
    bool reserved=false,buildStarted=false,aiStarted=false,loopStarted=false,result=false;
    bool cancelRequested=false,builderReturned=false;
    bool conceded=false,continued=false,modalReleased=false;
    bool humanReady=false,humanJoined=false;
    bool inGameIdentity=false,resultIdentity=false;
    ULONGLONG identityWait=0;
    ULONGLONG humanResultCaptureAt=0;
    ULONGLONG began=0,diagnostic=0,completionAt=0;
};
static auto& state=*new State();
// The original table loader retains its asset for application lifetime, matching
// the other StaticTables preloads. Do not unload it between practice matches.
static auto& characterReference=*new std::unique_ptr<Root>();
static auto& characterTask=*new std::unique_ptr<Root>();
static bool characterLoaded=false;
static unsigned generations=0,completed=0,cancelledSearches=0;
static bool active(){return state.phase!=Phase::Idle;}
static Obj need(Obj value,const char* message){if(!value)throw std::runtime_error(message);return value;}
static void require(bool value,const char* message){if(!value)throw std::runtime_error(message);}
static void root(std::unique_ptr<Root>& target,Obj value){target=std::make_unique<Root>(need(value,"practice root missing"));}
static size_t participants(){
    return (state.mode==2 || state.mode==5 || state.map==ba_practice_maps::Map::Desert)?4u:2u;
}
static Bot* botForService(Obj ai) {
    if(!ai)return nullptr;
    for(auto& bot:state.bots)if(bot.ai && bot.ai->get()==ai)return &bot;
    return nullptr;
}
static Bot* botForIdentity(Obj identity) {
    if(!identity)return nullptr;
    for(auto& bot:state.bots)if(bot.identity && bot.identity->get()==identity)return &bot;
    return nullptr;
}
static bool botsReady(bool joined) {
    if(state.bots.size()!=participants()-1)return false;
    for(const auto& bot:state.bots)if(!bot.requested || !bot.ai || !bot.process || !bot.ready || bot.joinPending || (joined && !bot.joined))return false;
    return true;
}
static Obj server(){return state.front?ba::read<Obj>(state.front->get(),0xd8):nullptr;}
static Obj manager(){return need(ba::get<Obj>(ba::owner,"<AIManager>k__BackingField"),"practice AI manager missing");}
static Obj table(const char* name) {
    Obj tableClass=ba::find_class("Uncapped",name);
    Root type(ba::api<Obj(*)(Obj)>("il2cpp_type_get_object")(ba::api<Obj(*)(Obj)>("il2cpp_class_get_type")(tableClass)));
    void* tableArgs[]={type.get()};return ba::invoke(ba::find_class("Uncapped","StaticTables"),nullptr,"GetTable",1,tableArgs);
}
static void arraySet(Obj array,size_t index,Obj value) {
    ba::api<void(*)(Obj,void**,Obj)>("il2cpp_gc_wbarrier_set_field")(array,reinterpret_cast<void**>(static_cast<char*>(array)+0x20+index*sizeof(Obj)),value);
}
static bool boolean(Obj value){return *ba::api<bool*(*)(Obj)>("il2cpp_object_unbox")(need(value,"practice boolean result missing"));}
static bool characterTableReady() {
    if(characterLoaded)return true;
    if(!characterTask && table("AICharacterTable")){characterLoaded=true;return true;}
    if(!characterTask) {
        Obj cls=ba::find_class("Uncapped","StaticTables");
        Obj method=ba::api<Obj(*)(Obj,const char*,int)>("il2cpp_class_get_method_from_name")(cls,"LoadTableAsync",1);
        Root reflected(ba::api<Obj(*)(Obj,Obj)>("il2cpp_method_get_object")(method,cls));
        Root types(ba::api<Obj(*)(Obj,uintptr_t)>("il2cpp_array_new")(ba::find_class("System","Type"),2));
        size_t index=0;
        for(const char* name:{"AICharacter","AICharacterTable"}) {
            Root type(ba::api<Obj(*)(Obj)>("il2cpp_type_get_object")(ba::api<Obj(*)(Obj)>("il2cpp_class_get_type")(ba::find_class("Uncapped",name))));
            arraySet(types.get(),index++,type.get());
        }
        void* genericArgs[]={types.get()};Root closed(ba::call(reflected.get(),"MakeGenericMethod",1,genericArgs));
        Obj referenceClass=ba::find_class("UnityEngine.AddressableAssets","AssetReference");
        ba::api<void(*)(Obj)>("il2cpp_runtime_class_init")(referenceClass);
        Root reference(ba::api<Obj(*)(Obj)>("il2cpp_object_new")(referenceClass));
        Root guid(ba::str("524d3ead68bbbbc48bdbc8a383e4c934"));void* ctorArgs[]={guid.get()};
        ba::invoke(referenceClass,reference.get(),".ctor",1,ctorArgs);root(characterReference,reference.get());
        Root parameters(ba::api<Obj(*)(Obj,uintptr_t)>("il2cpp_array_new")(ba::find_class("System","Object"),1));
        arraySet(parameters.get(),0,reference.get());void* invokeArgs[]={nullptr,parameters.get()};
        root(characterTask,ba::call(closed.get(),"Invoke",2,invokeArgs));
        ba::log("Practice requested original async AICharacterTable load from installed asset");
    }
    Root done(ba::call(characterTask->get(),"get_IsCompleted"));
    require(GetTickCount64()-state.began<30000,"practice AI table load deadline");
    if(!boolean(done.get()))return false;
    Root faulted(ba::call(characterTask->get(),"get_IsFaulted")),cancelled(ba::call(characterTask->get(),"get_IsCanceled"));
    if(boolean(faulted.get())) {
        Root error(ba::call(characterTask->get(),"get_Exception"));
        ba::log("Practice AI table load failed: %s",ba_catalog::utf8(ba::call(error.get(),"ToString")).c_str());
        throw std::runtime_error("practice original table loader failed");
    }
    require(!boolean(cancelled.get()) && table("AICharacterTable"),"practice loader completed without table");
    Root elementType(ba::api<Obj(*)(Obj)>("il2cpp_type_get_object")(ba::api<Obj(*)(Obj)>("il2cpp_class_get_type")(ba::find_class("Uncapped","AICharacter"))));
    void* mappingArgs[]={elementType.get()};Root mapped(ba::invoke(ba::find_class("Uncapped","StaticTables"),nullptr,"GetElementTableType",1,mappingArgs));
    require(mapped.get() && ba_catalog::utf8(ba::call(mapped.get(),"get_Name"))=="AICharacterTable","practice table mapping missing");
    characterLoaded=true;ba::log("Practice original AICharacterTable load/registration completed");return true;
}
static Obj tableElement(const char* name,uint32_t id) {
    Root loaded(need(table(name),"practice AI table not loaded"));
    Obj method=ba::api<Obj(*)(Obj,const char*,int)>("il2cpp_class_get_method_from_name")(ba::find_class("Uncapped","IIntTable"),"GetElementByID",1);
    method=ba::api<Obj(*)(Obj,Obj)>("il2cpp_object_get_virtual_method")(loaded.get(),method);
    void* args[]={&id};return ba_local::invokeMethod(method,loaded.get(),args);
}
struct Strength {int64_t resources,damage,health;};
static Strength authoredStrength(uint32_t difficulty) {
    Root profile(tableElement("AIProfileTable",difficulty));
    require(profile.get() && ba::get<bool>(profile.get(),"Enable") && ba::get<int>(profile.get(),"GameMode")==4,"difficulty modifier profile mismatch");
    Root definition(need(ba::get<Obj>(profile.get(),"AIConfigDefinition"),"difficulty definition missing"));
    Root rows(need(ba::get<Obj>(definition.get(),"_cheatModifiersByRating"),"difficulty rating row missing"));
    require(ba::api<uintptr_t(*)(Obj)>("il2cpp_array_length")(rows.get())==1,"difficulty requires one authored rating row");
    Root row(need(ba::read<Obj>(rows.get(),0x20),"difficulty row missing"));
    Root authored(need(ba::get<Obj>(row.get(),"CheatModifier"),"difficulty strength missing"));
    Root strength(need(ba::call(authored.get(),"ToProto"),"difficulty fixed-point conversion failed"));
    const int64_t unity=INT64_C(4294967296);
    const int64_t resources=ba::get<int64_t>(strength.get(),"resourceMultiplier_");
    const int64_t damage=ba::get<int64_t>(strength.get(),"armyDamageMultiplier_");
    const int64_t health=ba::get<int64_t>(strength.get(),"armyHealthMultiplier_");
    for(int64_t value:{resources,damage,health})require(value>0 && value<=4*unity,"difficulty strength outside supported bounds");
    return {resources,damage,health};
}
static Strength matchStrength() {
    if(state.mode==4)return authoredStrength(state.bots.front().difficulty);
    const auto easy=authoredStrength(17),normal=authoredStrength(18),hard=authoredStrength(19);
    const auto interpolate=[&](int64_t Strength::*field) {
        return ba_ai_ladder::strength(state.ladder.opponent,easy.*field,normal.*field,hard.*field);
    };
    return {interpolate(&Strength::resources),interpolate(&Strength::damage),interpolate(&Strength::health)};
}
static void applyDifficultyModifiers(Obj config,const Bot& selectedBot,Strength values) {
    const int64_t unity=ba_ai_ladder::q32;
    const auto [resources,damage,health]=values;
    Root armies(ba::get<Obj>(config,"armies_"));
    require(ba_local::count(armies.get())==static_cast<int>(participants()),"difficulty army count changed");
    Root bot(ba_bootstrap::item(armies.get(),selectedBot.army));
    require(ba::get<uint32_t>(bot.get(),"armyId_")==selectedBot.army,"difficulty bot army mismatch");
    if(resources==unity && damage==unity && health==unity) {
        ba::log("Practice difficulty modifiers: selected=%s resourceQ=%lld damageQ=%lld healthQ=%lld baselineUnchanged=1 humanUnchanged=1",
            ba_practice_settings::name(selectedBot.difficulty),resources,damage,health);return;
    }
    Root existing(ba::get<Obj>(bot.get(),"modifiers_"));
    Root modifiers(existing.get()?ba::call(existing.get(),"Clone"):ba::make("GamePb","ArmyModifiers"));
    const int64_t baseline=existing.get()?ba::get<int64_t>(existing.get(),"resourcingMultiplier_"):unity;
    require(baseline>0 && baseline<=16*unity,"difficulty baseline resource multiplier outside supported bounds");
    // Positive Q32 product without float rounding or an overflowing 64-bit product.
    const uint64_t a=static_cast<uint64_t>(baseline),b=static_cast<uint64_t>(resources),mask=UINT64_C(0xffffffff);
    const uint64_t product=((a>>32)*(b>>32)<<32)+(a>>32)*(b&mask)+(a&mask)*(b>>32)+(((a&mask)*(b&mask))>>32);
    ba::set<int64_t>(modifiers.get(),"resourcingMultiplier_",static_cast<int64_t>(product));
    std::vector<uint32_t> used;
    auto collect=[&used](Obj list) {
        const int count=ba_local::count(need(list,"difficulty modifier collection missing"));
        require(count>=0 && count<=16384,"difficulty modifier collection capacity");
        for(int i=0;i<count;++i)used.push_back(ba::get<uint32_t>(ba_bootstrap::item(list,i),"key_"));
    };
    collect(ba::get<Obj>(config,"modifiers_"));
    for(int i=0;i<ba_local::count(armies.get());++i) {
        Obj original=ba::get<Obj>(ba_bootstrap::item(armies.get(),i),"modifiers_");
        if(original)collect(ba::get<Obj>(original,"armyBuffs_"));
    }
    uint32_t key=0xbaac0001;
    while(std::find(used.begin(),used.end(),key)!=used.end())++key;
    require(key!=0 && key!=UINT32_MAX,"difficulty modifier key exhausted");
    Root buff(ba::make("GamePb","ModifierConfig"));ba::set<uint32_t>(buff.get(),"key_",key);
    for(const auto& entry:std::array<std::pair<int,int64_t>,2>{{{1,damage},{4,health}}}) {
        Root attribute(ba::make("GamePb","EntityAttribute"));
        ba::set<int>(attribute.get(),"type_",entry.first);ba::set<int64_t>(attribute.get(),"value_",entry.second);
        Root modifier(ba::make("GamePb","EntityAttributeModifier"));
        ba::set<int>(modifier.get(),"modifierType_",1);ba::set<Obj>(modifier.get(),"attribute_",attribute.get());
        ba_local::addItem(ba::get<Obj>(buff.get(),"modifiers_"),modifier.get());
    }
    ba_local::addItem(ba::get<Obj>(modifiers.get(),"armyBuffs_"),buff.get());
    ba::set<Obj>(bot.get(),"modifiers_",modifiers.get());
    ba::log("Practice difficulty modifiers: selected=%s resourceQ=%lld damageQ=%lld healthQ=%lld effectiveResourceQ=%llu buffKey=%u humanUnchanged=1",
        ba_practice_settings::name(selectedBot.difficulty),resources,damage,health,product,key);
    ba::log("Local AI strength applied: army=%u profile=%u resourceQ=%lld damageQ=%lld healthQ=%lld",selectedBot.army,selectedBot.difficulty,resources,damage,health);
    if(ba::flag(L"-practice-ai-smoke"))ba::log("Practice bot army modifiers: %s",ba_catalog::utf8(ba::call(modifiers.get(),"ToString")).c_str());
}
static Obj aiDeck() {
    const auto profileId=state.bots.front().profile;
    Root profile(tableElement("AIProfileTable",profileId));
    require(profile.get() && ba::get<bool>(profile.get(),"Enable") && ba::get<int>(profile.get(),"GameMode")==4,"practice shipped AI profile mismatch");
    Obj config=need(ba::get<Obj>(profile.get(),"AIConfigDefinition"),"practice AI config missing");
    Obj decks=need(ba::get<Obj>(config,"_decks"),"practice authored AI decks missing");
    require(ba::api<uintptr_t(*)(Obj)>("il2cpp_array_length")(decks)>0,"practice AI deck list empty");
    Obj choice=need(ba::read<Obj>(decks,0x20),"practice first authored AI deck missing");
    require(ba::get<int>(choice,"Type")==1,"practice first deck is not a shipped character choice");
    const auto characterId=ba::read<uint32_t>(choice,0x20);
    Root character(tableElement("AICharacterTable",characterId));
    Obj definition=need(ba::get<Obj>(need(character.get(),"practice AI character missing"),"AICharacterDefinition"),"practice AI character definition missing");
    Root shared(ba::get<Obj>(definition,"Deck"));Root copy(ba::make("Uncapped","Deck"));
    void* copyArgs[]={need(shared.get(),"practice authored AI deck missing")};ba::call(copy.get(),"CopyFromDeck",1,copyArgs);
    ba::log("Practice AI policy: profile=%u first shipped character=%u; shared definition copied; offlineDifficulty=%d",profileId,characterId,ba::localMenu()?1:0);
    return ba_dedicated_deck::proto(copy.get());
}
static void fail(const char* where,const std::exception& error) {
    ba_local::ready.store(false);ba_local::accepting.store(false);
    state.phase=Phase::Failed;
    try{ba_match_search::release(state.searchTicket,"local match failed");}catch(const std::exception& e){ba::log("Native search failure cleanup: %s",e.what());}
    ba_match_loading::error(state.loadingTicket,state.mode==4?"Practice could not start.":"AI match could not start.");
    state.loadingTicket=0;
    ba::log("Practice stopped in %s: %s; retaining native objects until safe cleanup",where,error.what());
}
static uint64_t humanId() {
    return ba::get<uint64_t>(ba::get<Obj>(ba::get<Obj>(state.human->get(),"playerHandleWithName_"),"playerHandle_"),"steamId_");
}
static void startMode(Obj front,Obj controller,int mode,ba_match_search::Ticket inheritedSearch=0,
                      Obj frozenDeck=nullptr,const ba_cosmetics::FrozenLoadout* frozenAppearance=nullptr) {
    require(mode==4 || ((mode==1 || mode==2 || mode==5) && ba::unified()),"unsupported local AI mode");
    if(!ba::localMenu() && !ba::flag(L"-practice-ai-experimental")) {ba::log("Try Deck vs AI is not enabled in this build's normal launcher");return;}
    if(active()){ba::log("Practice already pending or active; duplicate start ignored");return;}
    if(ba_public::active()){ba::log("Practice start ignored while public search owns the intent; cancel search first");return;}
    if(ba::localMenu())
        require(ba_local_menu::ready(front),"local practice menu is not ready");
    else require(ba::community() && ba_community_native::owns(front) && ba_community_native::installed &&
        ba_community::online && !ba_lan::stopped,"practice requires a healthy community presence");
    require(ba_dedicated_session::inMenu() && ba_dedicated_session::worldIdle(ba::read<Obj>(front,0xd8)) &&
        !ba_dedicated_session::joined && ba_community_native::authority.phase==wire::None &&
        ba_community_native::requests.empty() && ba_community_invites::operations.empty() &&
        !ba::get<Obj>(front,"_party") && ba_lan::bootstrap.empty(),"leave multiplayer before starting practice");
    require(static_cast<bool>(frozenDeck)==static_cast<bool>(frozenAppearance),"local public frozen intent incomplete");
    require(frozenDeck || ba_dedicated_deck::canReady(front),"practice selected deck is not valid");
    const auto map=mode==4?ba_practice_maps::selected():ba_practice_maps::Map::Standard;
    if(ba::unified())ba_client::prepareLocal(front);
    state.mode=mode;
    state.map=map;
    if(mode!=4) {
        try {
            // Use the same session snapshot that selected the route and roster.
            state.ladder=ba_rating::load()?ba_rating::profile:ba_ai_ladder::read(ba_native_settings::prepareSession());
        }
        catch(const std::exception& e) {
            // Continue unranked without overwriting an unreadable save.
            ba::log("AI ladder unavailable, using fixed practice: %s",e.what());
            state.ladder=ba_ai_ladder::match(ba_ai_ladder::initial,ba_ai_ladder::initial);
        }
        ba::log("AI ladder pairing: player=%d opponent=%d fixed=%d mode=%d",state.ladder.player,state.ladder.opponent,state.ladder.fixed,mode);
    }
    state.bots.reserve(participants()-1);
    for(uint32_t army=1;army<participants();++army) {
        Bot bot;bot.army=army;
        // Keep the nearest named preset for diagnostics. The match uses the exact rating.
        bot.difficulty=mode!=4?17+(state.ladder.opponent+500)/1000:ba::localMenu()?ba_practice_settings::selection():
            ba_practice_settings::profile(ba::argument(L"-practice-ai-profile=","17"));
        // Easy uses working Normal tactics plus Easy's authored strength.
        bot.profile=ba::localMenu() && bot.difficulty==17?18:bot.difficulty;
        if(state.map==ba_practice_maps::Map::Desert)bot.name+=" "+std::to_string(army);
        state.bots.push_back(std::move(bot));
    }
    root(state.front,front);root(state.controller,controller);
    root(state.human,ba::get<Obj>(front,"_playerGameHandle"));
    state.inheritedHumanDeck=frozenDeck!=nullptr;
    if(!frozenDeck && completed && ba::flag(L"-human-cosmetics-smoke"))ba_cosmetics::practiceRematchSmoke(front);
    root(state.humanDeck,frozenDeck?ba::call(frozenDeck,"Clone"):ba_dedicated_deck::selectedProto(front));
    try {
        state.humanCosmetics=frozenAppearance?*frozenAppearance:ba_cosmetics::freezeHuman(front,state.humanDeck->get());
        ba_cosmetics::validateHumanDeck(state.humanDeck->get(),state.humanCosmetics);
        ba_cosmetics::wireLoadout(state.humanDeck->get(),state.humanCosmetics);
    }
    catch(...) {state=State{};throw;} // No world/lease exists yet; a rejected freeze must allow retry.
    unsigned char random[16];require(BCryptGenRandom(nullptr,random,sizeof(random),BCRYPT_USE_SYSTEM_PREFERRED_RNG)>=0,"practice match identity generation failed");
    static const char hex[]="0123456789abcdef";state.match.clear();
    for(unsigned char byte:random){state.match+=hex[byte>>4];state.match+=hex[byte&15];}++generations;
    state.began=GetTickCount64();
    if(ba::unified())state.worldLease=ba_client::acquireLocal(front);
    if(ba::localMenu())state.phase=Phase::Building;
    else {
        state.phase=Phase::Reserving;
        state.request=ba_community::send(wire::practice(ba_community::nextRequest(),true));
    }
    const auto pg=ba_ai_ladder::provingProfile(state.ladder,mode);
    if(mode==4) {
        state.loadingTicket=ba_match_loading::begin(ba_match_loading::Source::Practice,state.match,ba_match_loading::Stage::Preparing);
    } else {
        // This ticket owns the original Searching panel, Cancel and joining
        // signal only. The Proving Grounds opponent is already selected locally.
        try{state.searchTicket=inheritedSearch?inheritedSearch:ba_match_search::begin(front,mode);}
        catch(...){state.cancelRequested=true;throw;}
        if(pg)ba::log("Proving Grounds direct 1v1: wins=%d profile=%u offline=%d nativePanel=1",state.ladder.wins,pg,ba::flag(L"-play-offline"));
    }
    ba::log("Practice requested: match=%s mode=%d selectedDeckSnapshot=1 standalone=%d",state.match.c_str(),state.mode,ba::localMenu()?1:0);
    const auto& first=state.bots.front();
    if(mode==4)ba::log("Practice difficulty snapshot: selected=%s modifierProfile=%u tuningProfile=%u",ba_practice_settings::name(first.difficulty),first.difficulty,first.profile);
    else ba::log("Public AI difficulty snapshot: selected=%s modifierProfile=%u practiceSelectionUnchanged=1 authoredTacticsPending=1",
        ba_practice_settings::name(first.difficulty),first.difficulty);
}
static void start(Obj front,Obj controller){startMode(front,controller,4);}
static void startPublic(Obj front,Obj controller,int mode){startMode(front,controller,mode);}
static bool cancelPublic(Obj front) {
    if(!active() || state.mode==4 || !state.front || state.front->get()!=front)return false;
    // The UI callback only retires intent. Native objects and panel are released
    // on a later front update, after the original callback has returned.
    if(state.phase==Phase::Building && ba_match_search::requestCancel(front))state.cancelRequested=true;
    return true; // A late public Cancel must never reach legacy lobby readiness.
}
static bool acknowledge(Obj front,const wire::Ack& ack) {
    if(ack.kind!=wire::Practice)return false;
    require(active() && state.front && state.front->get()==front && ack.request==state.request,"unexpected practice acknowledgement");
    state.request=0;
    if(state.phase==Phase::Reserving) {
        if(!ack.success){
            ba_match_loading::error(state.loadingTicket,"Practice is unavailable. Leave multiplayer and try again.");
            ba::log("Practice reservation rejected: %s",ack.reason.c_str());state=State{};return true;
        }
        state.reserved=true;state.phase=Phase::Building;
    } else {
        require(state.phase==Phase::Returning && ack.success,"practice availability return rejected");
        ++completed;ba::log("Practice returned: completed=%u mode=4 seat=%d presenceRetained=1",completed,ba::lanSlot());
        state=State{};
    }
    return true;
}
static void build() {
    require(state.phase==Phase::Building && !state.buildStarted,"practice duplicate map builder");
    require(ba::localMenu() || !ba_lan::stopped,"practice presence lost before creation");
    if(state.mode==4) {if(!characterTableReady())return;}
    else {
        if(!ba_public_bots::ready(state.mode))return;
        const auto humanName=ba_catalog::utf8(ba::get<Obj>(ba::get<Obj>(state.human->get(),"playerHandleWithName_"),"playerName_"));
        std::vector<std::string> names{humanName};
        for(auto& bot:state.bots) {
            const auto pg=ba_ai_ladder::provingProfile(state.ladder,state.mode);
            if(pg)ba_rating::prepareRewards();
            auto selected=ba_public_bots::choose(state.mode,names,bot.army%2==0,pg);
            bot.profile=selected.profile;bot.portrait=selected.portrait;bot.banner=selected.banner;
            bot.name=std::move(selected.name);bot.deck=std::move(selected.deck);names.push_back(bot.name);
            ba::log("Local AI roster frozen: army=%u alliance=%u profile=%u difficulty=%u name=%s",bot.army,bot.army%2,bot.profile,bot.difficulty,bot.name.c_str());
        }
    }
    state.buildStarted=true;
    Obj method=ba::api<Obj(*)(Obj,const char*,int)>("il2cpp_class_get_method_from_name")(ba::find_class("Uncapped.UI","IGameSettingController"),"GetConfigForMode",1);
    method=ba::api<Obj(*)(Obj,Obj)>("il2cpp_object_get_virtual_method")(state.controller->get(),method);
    int mode=state.mode;void* modeArgs[]={&mode};Root config(ba_local::invokeMethod(method,state.controller->get(),modeArgs));
    need(config.get(),"practice mode config unavailable");
    if(state.mode==4) {
        root(state.bots.front().deck,aiDeck());
        for(size_t i=1;i<state.bots.size();++i)
            root(state.bots[i].deck,ba::call(state.bots.front().deck->get(),"Clone"));
    }
    Root chosenConfig(ba_practice_maps::configure(config.get(),state.controller->get(),state.map));
    Root list(ba::api<Obj(*)(Obj,uintptr_t)>("il2cpp_array_new")(ba::find_class("GamePb","ArmyConfig"),state.bots.size()));
    for(auto& bot:state.bots) {
        root(bot.identity,ba_lan_bootstrap::playerLan(bot.army));ba::set<uint32_t>(bot.identity->get(),"aiProfileId_",bot.profile);
        Obj named=ba::get<Obj>(bot.identity->get(),"playerHandleWithName_");
        ba::set<Obj>(named,"playerName_",ba::str(bot.name.c_str()));ba::set<Obj>(named,"filteredName_",ba::str(bot.name.c_str()));
        require(humanId()!=bot.army+1,"practice human and AI identity collision");
        Root army(ba::make("GamePb","ArmyConfig"));ba::set<uint32_t>(army.get(),"armyId_",bot.army);ba::set<uint32_t>(army.get(),"allianceId_",bot.army%2);
        ba::set<Obj>(army.get(),"deck_",bot.deck->get());ba_local::addItem(ba::get<Obj>(army.get(),"players_"),bot.identity->get());
        if(state.mode!=4){ba::set<uint32_t>(army.get(),"portraitId_",bot.portrait);ba::set<uint32_t>(army.get(),"bannerId_",bot.banner);}
        arraySet(list.get(),bot.army-1,army.get());
    }
    if(ba_bootstrap::frontRoot)ba::api<void(*)(uint32_t)>("il2cpp_gchandle_free")(ba_bootstrap::frontRoot);
    ba_bootstrap::frontRoot=ba::api<uint32_t(*)(Obj,bool)>("il2cpp_gchandle_new")(state.front->get(),false);
    ba_bootstrap::bootstrapThread=GetCurrentThreadId();ba_bootstrap::creating=true;ba_bootstrap::awaitingWorld=false;
    void* args[]={chosenConfig.get(),list.get()};ba::call(state.front->get(),"CreateDebugAIGame",2,args);
    ba::log("Practice original CreateDebugAIGame requested: selectedHumanDeckSnapshot=1");
}
static void consume(Obj front,Obj request,Obj data) {
    require(state.phase==Phase::Building && state.buildStarted && front==state.front->get(),"practice create callback ownership");
    require(ba::get<Obj>(request,"gameData_")==data,"practice request data changed");
    state.builderReturned=true;
    if(state.searchTicket && state.mode==1 && ba_match_search::diagnostic() && cancelledSearches==1)
        ba_match_search::clickCancel(state.searchTicket);
    if(state.cancelRequested || ba_match_search::cancelled(state.searchTicket)) {
        state.cancelRequested=true;
        ba::log("Public map callback discarded: ticket=%llu cancelled=1 worldCreated=0",static_cast<unsigned long long>(state.searchTicket));return;
    }
    Obj config=need(ba::get<Obj>(data,"gameConfig_"),"practice static config missing");
    require(ba::get<int>(config,"gameMode_")==state.mode,"local AI builder changed mode");
    ba_practice_maps::repairStarts(data,config,state.map);
    if(ba::localMenu()) {
        const auto strength=matchStrength();
        for(const auto& bot:state.bots)applyDifficultyModifiers(config,bot,strength);
    }
    Obj armies=ba::get<Obj>(config,"armies_");
    require(ba_local::count(armies)==static_cast<int>(participants()),"local AI primary map army count mismatch");
    for(size_t index=0;index<participants();++index) {
        Obj army=ba_bootstrap::item(armies,static_cast<int>(index));
        require(ba::get<uint32_t>(army,"armyId_")==static_cast<uint32_t>(index),"practice army order mismatch");
        require(ba::get<uint32_t>(army,"allianceId_")==index%2,"local AI authored alliance mismatch");
        const Bot* bot=index?&state.bots[index-1]:nullptr;
        Obj players=ba::get<Obj>(army,"players_");ba::call(players,"Clear");
        ba_local::addItem(players,bot?bot->identity->get():state.human->get());
        ba::set<Obj>(army,"deck_",bot?bot->deck->get():state.humanDeck->get());
        if(!bot)ba_cosmetics::applyHumanRoles(army,state.humanCosmetics);
        if(bot && state.mode!=4){ba::set<uint32_t>(army,"portraitId_",bot->portrait);ba::set<uint32_t>(army,"bannerId_",bot->banner);}
        if(ba::flag(L"-practice-ai-smoke"))
            ba::log("Practice army snapshot: %s",ba_catalog::utf8(ba::call(army,"ToString")).substr(0,16384).c_str());
    }
    Obj local=need(ba::get<Obj>(front,"<ClientConfig>k__BackingField"),"practice client config missing");
    for(const auto& entry:std::array<std::pair<const char*,const char*>,3>{{
        {"versionBuild_","clientBuild_"},{"versionConfig_","gameApiVersion_"},{"dllProfile_","dllProfile_"}}})
        ba::set<Obj>(config,entry.first,ba::get<Obj>(local,entry.second));
    ba::set<Obj>(server(),"<ClientConfig>k__BackingField",local);
    if(ba::flag(L"-practice-ai-smoke"))ba_lan_smoke::prepare(data,0);
    root(state.encoded,ba_bootstrap::encodeGameData(data));state.phase=Phase::Loading;
    if(state.searchTicket) {
        require(ba_match_search::found(state.searchTicket),"stale public start after cancellation");
        // Proving Grounds uses the native JoiningGameSignal and its map
        // loading screen without the additional ratings canvas.
        if(!ba_ai_ladder::provingProfile(state.ladder,state.mode)) {
            state.loadingTicket=ba_match_loading::begin(ba_match_loading::Source::Practice,state.match,ba_match_loading::Stage::Preparing);
            ba_match_loading::showRatings(state.loadingTicket,state.ladder.player,state.ladder.opponent,state.ladder.fixed);
        }
    }
    ba_match_loading::advance(state.loadingTicket,ba_match_loading::Stage::Loading);
    ba::log("Practice map ready: mode=%d armies=%zu humanProfile=0 aiProfile=%u selectedHumanDeck=1 primaryMap=%d map=%s",
        state.mode,participants(),state.bots.front().profile,state.map==ba_practice_maps::Map::Standard,ba_practice_maps::name(state.map));
    ba_bootstrap::beginJoined(front,state.encoded->get(),state.human->get(),false,state.match.c_str());
}
static bool assetsReady(Obj gameServer) {
    require(state.phase==Phase::Loading && gameServer==server(),"practice asset readiness ownership");
    return state.humanReady;
}
static void worldReady(Obj gameServer) {
    require(state.phase==Phase::Loading && gameServer==server(),"practice world readiness ownership");
    require(state.humanReady,"practice human ready signal missing");state.phase=Phase::Running;
    ba_match_search::release(state.searchTicket,"native world ready");
    ba_match_loading::advance(state.loadingTicket,ba_match_loading::Stage::Starting);
    ba::log("Practice world ready: humanWorld=%llu aiWorld=%llu",ba::read<uint64_t>(ba::read<Obj>(gameServer,0x140),0x1a8),ba::get<uint64_t>(manager(),"_aiWorld"));
}
static void captureAIJoin(Obj ai,Obj connection,bool spectator) {
    Bot* found=botForIdentity(ba::get<Obj>(ai,"_playerGameHandle"));
    require(found && found->requested && state.aiStarted && state.phase==Phase::Running && !found->ai && !spectator &&
        GetCurrentThreadId()==ba_dedicated_session::unityThread && ai!=server() &&
        !ba::read<Obj>(ai,0x140),"practice AI join ownership");
    auto& bot=*found;
    require(ba_catalog::utf8(ba::get<Obj>(ba::get<Obj>(connection,"gameHandle_"),"gameName_"))==state.match,"practice AI join identity");
    root(bot.ai,ai);Root cloned(ba::call(connection,"Clone"));
    ba::set<Obj>(ai,"_currentConnectionInfo",cloned.get());
    Obj selector=need(ba::get<Obj>(ai,"_deckSelector"),"practice AI selector missing");
    require(ba::klass(selector)==ba::find_class("Uncapped","LocalAIDeckSelector"),"practice AI selector ownership mismatch");
    void* fromArgs[]={bot.deck->get()};Root deck(ba::invoke(ba::find_class("Uncapped","Deck"),nullptr,"FromProto",1,fromArgs));
    void* selectArgs[]={deck.get()};ba::call(selector,"set_SelectedDeck",1,selectArgs);
    ba_local::attachPeer(ai);bot.joinPending=true;
    ba::log("Practice AI join captured: separateService=1 sharedWorld=1 networkJoin=0 army=%u",bot.army);
}
static void addAI() {
    require(!state.aiStarted,"practice AI already requested");state.aiStarted=true;
    require(ba_local::count(ba::get<Obj>(manager(),"_aiPlayers"))==0,"practice AI manager is not empty");
    Obj sim=ba::read<Obj>(server(),0x140);
    require(sim && ba::get<Obj>(manager(),"_playerSimulation")==sim,"practice AI manager simulation mismatch");
    // RequestAIWithProfile -> OnAddAI reads the obsolete transport's address
    // and port. Its AddLocalAI callee accepts the connection explicitly.
    // Preserve the original DLL type3/profile identity and native AI lifecycle.
    Root address(ba::str("offline")),port(ba::str("0")),name(ba::str(state.match.c_str()));
    for(auto& bot:state.bots) {
        uint32_t army=bot.army,sequence=bot.army;int type=3;
        void* args[]={bot.identity->get(),address.get(),port.get(),name.get(),sim,nullptr,nullptr,&type,&army,&sequence};
        require(!bot.requested,"local AI duplicate request");bot.requested=true;bot.requestedAt=GetTickCount64();
        Root process(ba::call(manager(),"AddLocalAI",10,args));need(process.get(),"practice native AI process not created");
        root(bot.process,process.get());
        ba::log("Practice native AI requested: profile=%u army=%u processes=%d",bot.profile,army,ba_local::count(ba::get<Obj>(manager(),"_aiPlayers")));
    }
}
static void deliverAIJoin(Bot& bot) {
    require(bot.ai && bot.joinPending && bot.process,"practice AI response without request");
    Obj players=ba::get<Obj>(manager(),"_aiPlayers");Obj selected=nullptr;
    for(int index=0;index<ba_local::count(players);++index) {
        Obj process=ba_bootstrap::item(players,index),game=ba::get<Obj>(process,"_game");
        Obj services=game?ba::get<Obj>(game,"_serverManager"):nullptr;
        if(services && ba::get<Obj>(services,"<GameServer>k__BackingField")==bot.ai->get()) {
            require(!selected && ba::get<Obj>(game,"_playerSimReference")==ba::read<Obj>(server(),0x140) &&
                ba::get<uint32_t>(process,"_requestedAsArmyId")==bot.army,"practice AI process membership mismatch");selected=process;
        }
    }
    require(selected && selected==bot.process->get(),"practice AI joining process disappeared or changed");
    Obj ai=bot.ai->get();require(!ba::read<Obj>(ai,0x140),"practice AI tried to own simulation");
    ba::set<Obj>(ai,"<ClientConfig>k__BackingField",ba::get<Obj>(server(),"<ClientConfig>k__BackingField"));
    Obj conn=ba::get<Obj>(ai,"_currentConnectionInfo"),handle=ba::get<Obj>(conn,"gameHandle_");
    Root response(ba::make("GamePb","JoinedGame"));
    ba::set<Obj>(response.get(),"gameHandle_",handle);ba::set<Obj>(response.get(),"playerHandle_",bot.identity->get());
    ba::set<Obj>(response.get(),"gameDataEncoded_",state.encoded->get());ba::set<Obj>(response.get(),"gameConnectionInfo_",conn);
    ba::set<int>(response.get(),"serverState_",0);
    int error=0;void* args[]={&error,response.get()};ba::call(ai,"ProcessJoinedGame",2,args);
    require(bot.ready,"practice AI ready signal missing");
    Root started(ba::make("GamePb","GameStarted"));ba::set<Obj>(started.get(),"gameHandle_",handle);
    ba::set<int>(started.get(),"serverState_",1);void* startArgs[]={started.get()};ba::call(ai,"ProcessGameStarted",1,startArgs);
    bot.joinPending=false;
    ba::log("Practice AI JoinedGame delivered: nativeJoinArmy=1 simulationOwner=0 army=%u",bot.army);
}
static bool signalReady(Obj gameServer) {
    if(!active())return false;
    if(gameServer==server()) {
        require(!state.humanReady,"practice duplicate human readiness");state.humanReady=true;
        ba::log("Practice native human asset-ready callback received");return true;
    }
    if(auto* bot=botForService(gameServer)) {
        require(!bot->ready,"practice duplicate AI readiness");bot->ready=true;
        ba::log("Practice native AI ready callback received army=%u",bot->army);return true;
    }
    return false;
}
static void input(Obj gameServer,Obj action) {
    Bot* bot=botForService(gameServer);
    require(bot || gameServer==server(),"practice input from unrelated service");
    Root join(ba::call(action,"get_JoinArmy"));if(!join.get())return;
    bool& joined=bot?bot->joined:state.humanJoined;
    require(!joined,"practice duplicate JoinArmy");
    const uint32_t army=ba::get<uint32_t>(join.get(),"armyId_"),expected=bot?bot->army:0;
    require(army==31 || army==expected,"practice JoinArmy assigned wrong army");
    Obj deck=need(ba::get<Obj>(join.get(),"deck_"),"practice native JoinArmy deck missing");
    Obj frozen=bot?bot->deck->get():state.humanDeck->get();
    if(ba::flag(L"-practice-ai-smoke"))
        ba::log("Practice original JoinArmy: %s",ba_catalog::utf8(ba::call(join.get(),"ToString")).substr(0,16384).c_str());
    for(const char* field:{"units_","activeAbilityGroups_"}) {
        if(!bot && state.inheritedHumanDeck)continue; // Validated at the original public Play intent.
        Obj actual=ba::get<Obj>(deck,field),wanted=ba::get<Obj>(frozen,field);
        require(ba_local::count(actual)==ba_local::count(wanted),"practice native deck length differs from snapshot");
        for(int i=0;i<ba_local::count(wanted);++i)
            require(ba_lan_bootstrap::uintAt(actual,i)==ba_lan_bootstrap::uintAt(wanted,i),"practice native deck differs from snapshot");
    }
    ba::set<uint32_t>(join.get(),"armyId_",expected);ba::set<Obj>(join.get(),"deck_",frozen);joined=true;
    if(!bot)ba_cosmetics::applyHumanRoles(join.get(),state.humanCosmetics);
    // The shipped JoinArmy serializer omits these fields. Carry the immutable
    // public bot identity through the actual simulation input as well as config.
    if(bot && state.mode!=4){ba::set<uint32_t>(join.get(),"portraitId_",bot->portrait);ba::set<uint32_t>(join.get(),"bannerId_",bot->banner);}
    if(bot && ba::flag(L"-public-ai-smoke"))ba::log("Public AI frozen JoinArmy: %s",ba_catalog::utf8(ba::call(join.get(),"ToString")).c_str());
    ba::log("Practice native JoinArmy validated: army=%u selectedUnits=8 abilities=4 exactSnapshot=1",expected);
}
static Obj completionListener(Obj gameServer,Obj data) {
    Root event(ba::get<Obj>(gameServer,"OnEndOfGameResponse"));if(!event.get())return nullptr;
    Root listeners(ba::call(event.get(),"GetInvocationList"));
    const auto count=ba::api<uintptr_t(*)(Obj)>("il2cpp_array_length")(listeners.get());
    require(count<=128,"practice completion listener capacity");Obj found=nullptr;
    for(size_t i=0;i<count;++i) {
        Obj entry=ba::read<Obj>(listeners.get(),0x20+i*sizeof(Obj));Root target(ba::call(entry,"get_Target"));
        if(!target.get() || ba::klass(target.get())!=ba::find_class("Uncapped.UI","UIGameCompletedContent"))continue;
        Root method(ba::call(entry,"get_Method"));
        require(ba_catalog::utf8(ba::call(method.get(),"get_Name"))=="HandleEndOfGameResponse","practice unexpected completion handler");
        require(!found && ba::get<bool>(target.get(),"_isInitialized") &&
            ba::get<Obj>(target.get(),"_simulation")==ba::read<Obj>(gameServer,0x140) &&
            ba::get<Obj>(target.get(),"_serviceManager")==ba::get<Obj>(ba::owner,"<ServiceManager>k__BackingField") &&
            ba::get<Obj>(target.get(),"_matchData")==data && !ba::get<bool>(target.get(),"_endGameResponseReceived") &&
            ba::get<int>(target.get(),"_shutdownReason")==0,"practice stale/duplicate completion content");
        found=target.get();
    }
    return found;
}
static int smokeFrames() {
    static const int frames=[](){
        const auto value=ba::argument(L"-practice-ai-smoke-frames=");if(value.empty())return 1200;
        size_t consumed=0;int result=std::stoi(value,&consumed);
        require(consumed==value.size() && result>=1200 && result<=3600,"practice smoke frame limit invalid");return result;
    }();return frames;
}
static bool visibleProfile(Obj component) {
    if(!component || !ba::read<Obj>(component,0x10) || !ba::get<bool>(component,"_isInitialized") ||
       !ba::native<bool(*)(Obj,Obj)>(0x5084710)(component,nullptr))return false;
    Root go(ba::native<Obj(*)(Obj,Obj)>(0x6ec1a0)(component,nullptr));
    return go.get() && ba::native<bool(*)(Obj,Obj)>(0x508a650)(go.get(),nullptr);
}
static bool armyProfileView(Obj view,Obj model,uint32_t army) {
    // The original in-game model does not populate SteamId/IsAi/IsAlias. Bind
    // through the live owner and its local-army model and first allied child.
    Root type(ba_tables::reflectedType("InGamePlayerProfileDataVM","Uncapped.UI"));void* args[]={type.get()};
    Root owners(ba::invoke(ba::find_class("UnityEngine","Resources"),nullptr,"FindObjectsOfTypeAll",1,args));
    const auto count=ba_catalog::length(owners.get());require(count<=128,"human profile owner capacity");
    Root simulation(ba::read<Obj>(server(),0x140)),player(ba::get<Obj>(simulation.get(),"_localPlayer"));
    const auto localArmy=ba::get<uint32_t>(player.get(),"ArmyID");require(localArmy==0,"local AI profile local army changed");
    Root buffer(ba::get<Obj>(simulation.get(),"_simPlayers")),players(ba::get<Obj>(buffer.get(),"_players"));
    const auto playerCount=ba_local::count(players.get());
    require(playerCount>0 && playerCount<=4 && army<static_cast<uint32_t>(playerCount) &&
        ba_bootstrap::item(players.get(),localArmy)==player.get() &&
        ba::get<uint32_t>(ba_bootstrap::item(players.get(),army),"ArmyID")==army,"profile source army-index invariant changed");
    for(size_t i=0;i<count;++i) {
        Obj owner=ba_catalog::arrayAt(owners.get(),i);
        if(!visibleProfile(owner) || ba::get<Obj>(owner,"_simulation")!=simulation.get())continue;
        Root set(ba::call(owner,"get_IsModelSet"));if(!boolean(set.get()))continue;
        Root data(ba::call(owner,"get_Model")),models(ba::get<Obj>(data.get(),"_matchPlayerProfileModels"));
        Root allied(ba::read<Obj>(owner,army%2?0x60:0x58));
        require(models.get() && ba_catalog::length(models.get())==static_cast<size_t>(playerCount) &&
            allied.get() && ba_catalog::length(allied.get())>=1 && ba_catalog::length(allied.get())<=2,"human profile owner arrays invalid");
        if(ba_catalog::arrayAt(models.get(),army)!=model)continue;
        if(army==localArmy)return ba_catalog::arrayAt(allied.get(),0)==view;
        for(size_t j=0;j<ba_catalog::length(allied.get());++j)if(ba_catalog::arrayAt(allied.get(),j)==view)return true;
    }
    return false;
}
static bool humanCameraReady() {
    if(!ba::flag(L"-human-cosmetics-focus-hq"))return true;
    require(ba::offlinePractice() && ba::flag(L"-practice-ai-smoke") && ba::flag(L"-human-cosmetics-smoke") &&
        ba_native_settings::session && ba_native_settings::session->profile().rfind("cosmeticstest_",0)==0 &&
        ba_dedicated_session::unityThread==GetCurrentThreadId(),"camera focus requires an owned offline Unity-thread cosmetic diagnostic");
    static std::string match;static ULONGLONG deadline=0,due=0;
    static auto& focusedHQ=*new std::unique_ptr<Root>();
    const auto now=GetTickCount64();
    if(match!=state.match){match=state.match;deadline=now+15000;due=0;focusedHQ.reset();}
    require(now<deadline,"owned local HQ focus/capture deadline");
    Root game(ba::get<Obj>(ba::owner,"<PlayerGameInstance>k__BackingField"));
    Root selector(ba::get<Obj>(ba::owner,"<UnitSelector>k__BackingField")),controller(ba::get<Obj>(ba::owner,"<CameraController>k__BackingField"));
    Root simulation(ba::get<Obj>(game.get(),"<Simulation>k__BackingField")),units(ba::get<Obj>(game.get(),"<UnitManager>k__BackingField"));
    require(selector.get() && controller.get() && ba::read<Obj>(selector.get(),0x10) && ba::read<Obj>(controller.get(),0x10) && simulation.get() && units.get() &&
        ba::klass(selector.get())==ba::find_class("Uncapped","UnitSelector") &&
        ba::klass(controller.get())==ba::find_class("Uncapped","CameraController") &&
        ba::klass(units.get())==ba::find_class("Uncapped","UnitManager") &&
        simulation.get()==ba::read<Obj>(server(),0x140),"local HQ focus world/class owner mismatch");
    Root camera(ba::get<Obj>(controller.get(),"Camera"));
    require(camera.get() && ba::read<Obj>(camera.get(),0x10) &&
        ba::read<Obj>(selector.get(),0x138)==simulation.get() && ba::read<Obj>(controller.get(),0xb0)==simulation.get() &&
        ba::read<Obj>(units.get(),0x40)==simulation.get() && ba::read<Obj>(selector.get(),0x40)==units.get() &&
        ba::read<Obj>(controller.get(),0xb8)==units.get() && ba::read<Obj>(selector.get(),0x20)==controller.get() &&
        ba::read<Obj>(controller.get(),0xe0)==selector.get() && ba::read<Obj>(selector.get(),0xc0)==camera.get(),
        "local HQ focus camera/selector graph mismatch");
    Root player(ba::read<Obj>(simulation.get(),0x90)),set(ba::read<Obj>(units.get(),0x10));
    require(player.get() && ba::read<uint32_t>(player.get(),0x38)==0,"local HQ focus army changed");
    if(!set.get() || !ba::read<Obj>(set.get(),0x18) || !ba::read<Obj>(simulation.get(),0x148) ||
        !ba::native<bool(*)(Obj,Obj)>(0x3e9b8a0)(controller.get(),nullptr))return false;
    uint32_t army=0;Obj headquarters=nullptr;void* arguments[]={&army,&headquarters};
    Root found(ba::call(units.get(),"TryGetArmyHeadQuarters",2,arguments)),hq(headquarters);
    if(!boolean(found.get()) || !hq.get() || !ba::read<Obj>(hq.get(),0x10))return false;
    if(!due) {
        focusedHQ=std::make_unique<Root>(hq.get());
        ba::call(selector.get(),"OnFocusOnHQ"); // Resolve the true zero-argument original overload.
        due=now+200;ba::log("HUMAN COSMETICS original HQ focus: match=%s army=0 ownedGraph=1 presentedHQ=1 cameraPermission=1 callbacks=1",match.c_str());
        return false;
    }
    require(focusedHQ && focusedHQ->get()==hq.get(),"local HQ changed before the diagnostic capture");
    if(now<due)return false;
    Root transform(ba::call(hq.get(),"get_transform")),position(ba::call(transform.get(),"get_position"));
    require(ba::klass(position.get())==ba::find_class("UnityEngine","Vector3"),"local HQ position type changed");
    void* projectArgs[]={ba::api<void*(*)(Obj)>("il2cpp_object_unbox")(position.get())};
    Root projected(ba::call(camera.get(),"WorldToScreenPoint",1,projectArgs));
    require(ba::klass(projected.get())==ba::find_class("UnityEngine","Vector3"),"local HQ projection type changed");
    struct Point{float x,y,z;};const auto point=ba_catalog::unbox<Point>(projected.get());
    Root width(ba::invoke(ba::find_class("UnityEngine","Screen"),nullptr,"get_width",0));
    Root height(ba::invoke(ba::find_class("UnityEngine","Screen"),nullptr,"get_height",0));
    const auto w=ba_catalog::unbox<int>(width.get()),h=ba_catalog::unbox<int>(height.get());
    require(w>0 && h>0,"local HQ capture dimensions unavailable");
    if(!(point.z>0 && point.x>=w*.1f && point.x<=w*.9f && point.y>=h*.1f && point.y<=h*.9f))return false;
    ba::log("HUMAN COSMETICS HQ projected for capture: match=%s x=%.2f y=%.2f z=%.2f width=%d height=%d",match.c_str(),point.x,point.y,point.z,w,h);
    return true;
}
static void humanProfileCapture(bool result) {
    ba_cosmetics::captureHumanProfile(state.match,result);
}
static bool publicIdentity(bool result,bool human=false) {
    // Observation only. Never refresh/change native models to make this pass.
    Root type(ba_tables::reflectedType(result?"MatchPlayerProfileVM":"InGamePlayerProfileVM","Uncapped.UI"));
    void* args[]={type.get()};Root views(ba::invoke(ba::find_class("UnityEngine","Resources"),nullptr,"FindObjectsOfTypeAll",1,args));
    require(views.get()!=nullptr,"public identity view inventory missing");
    const auto count=ba::api<uintptr_t(*)(Obj)>("il2cpp_array_length")(views.get());
    require(count<=1024,"public identity view capacity");std::vector<uint32_t> matched;
    auto child=[&](Obj vm,uint32_t expected) {
        if(!visibleProfile(vm))return 0u;
        Root set(ba::call(vm,"get_IsModelSet"));if(!boolean(set.get()))return 0u;
        Root model(ba::call(vm,"get_Model"));
        require(model.get() && ba::get<uint32_t>(model.get(),"Item")==expected,"public cosmetic child binding mismatch");
        return 1u;
    };
    for(size_t i=0;i<count;++i) {
        Obj vm=ba::read<Obj>(views.get(),0x20+i*sizeof(Obj));if(!visibleProfile(vm))continue;
        Root set(ba::call(vm,"get_IsModelSet"));if(!boolean(set.get()))continue;
        Root model(ba::call(vm,"get_Model"));if(!model.get())continue;
        const auto id=ba::get<uint64_t>(model.get(),"SteamId");Bot* selected=nullptr;Bot humanView;
        if(human) {
            if(result?id!=humanId():!armyProfileView(vm,model.get(),0))continue;
            humanView.army=0;humanView.portrait=state.humanCosmetics.portrait;humanView.banner=state.humanCosmetics.banner;
            humanView.name=ba_catalog::utf8(ba::get<Obj>(ba::get<Obj>(state.human->get(),"playerHandleWithName_"),"playerName_"));selected=&humanView;
        } else for(auto& bot:state.bots)if(result?id==bot.army+1:armyProfileView(vm,model.get(),bot.army))selected=&bot;
        if(!selected || ba::get<int>(model.get(),"GameMode")!=state.mode ||
           ba::get<uint32_t>(model.get(),"AllianceId")!=selected->army%2)continue;
        const auto& bot=*selected;
        if(result)require(ba::get<Obj>(vm,"_frontServer")==state.front->get(),"public result view belongs to another front");
        else require(ba::get<Obj>(vm,"_simulation")==ba::read<Obj>(server(),0x140),"public in-game view belongs to another world");
        const bool alias=ba::get<bool>(model.get(),"IsAlias");
        const auto expected=bot.name+(result && alias?" (Alias)":"");
        require((!result || ba::get<bool>(model.get(),"IsAi")==!human) && ba_catalog::utf8(ba::get<Obj>(model.get(),"PlayerName"))==bot.name &&
            ba_catalog::utf8(ba::call(vm,"get_PlayerName"))==expected,"public native UI name/AI binding mismatch");
        const auto portrait=ba::get<uint32_t>(model.get(),"Portrait"),banner=ba::get<uint32_t>(model.get(),"Banner");
        if(portrait!=bot.portrait || banner!=bot.banner)
            ba::log("Public AI cosmetic mismatch: phase=%s actualPortrait=%u expectedPortrait=%u actualBanner=%u expectedBanner=%u",
                result?"result":"in-game",portrait,bot.portrait,banner,bot.banner);
        require(portrait==bot.portrait && banner==bot.banner,"public native profile cosmetic mismatch");
        unsigned portraits=0,banners=0;
        if(result) {
            Root ai(ba::call(vm,"get_IsAI"));require(boolean(ai.get())==!human,"native result VM AI flag mismatch");
            for(const char* field:{"_portraits","_banners"}) {
                Obj array=ba::get<Obj>(vm,field);require(array!=nullptr,"public result cosmetic child array missing");
                const auto n=ba::api<uintptr_t(*)(Obj)>("il2cpp_array_length")(array);require(n<=32,"public result cosmetic child capacity");
                for(size_t j=0;j<n;++j) {
                    Obj value=ba::read<Obj>(array,0x20+j*sizeof(Obj));
                    if(field[1]=='p')portraits+=child(value,bot.portrait);else banners+=child(value,bot.banner);
                }
            }
        } else {
            portraits=child(ba::get<Obj>(vm,"_portraitCosmeticVM"),bot.portrait);
            banners=child(ba::get<Obj>(vm,"_bannerCosmeticVM"),bot.banner);
        }
        if(!portraits || !banners)continue;
        if(std::find(matched.begin(),matched.end(),bot.army)==matched.end())matched.push_back(bot.army);
        if(human && !result){if(!humanCameraReady())return false;humanProfileCapture(false);}
        ba::log("%s identity binding: phase=%s name=%s modelAi=%d portrait=%u banner=%u portraitChildren=%u bannerChildren=%u live=1 currentMatch=1 army=%u",
            human?"HUMAN COSMETICS":"Public AI",result?"result":"in-game",expected.c_str(),ba::get<bool>(model.get(),"IsAi")?1:0,bot.portrait,bot.banner,portraits,banners,bot.army);
    }
    return matched.size()==(human?1u:state.bots.size());
}
static bool gameUpdate(Obj gameServer,Obj method) {
    if(!active())return false;
    if(gameServer!=server())return botForService(gameServer)!=nullptr;
    if(state.phase==Phase::Failed)return true;
    try {
        if(state.phase==Phase::Loading)require(GetTickCount64()-state.began<60000,"practice world/assets readiness deadline");
        ba_bootstrap::poll(gameServer);
        if(state.phase==Phase::Running) {
            if(!state.aiStarted)addAI();
            else for(auto& bot:state.bots)if(bot.joinPending)deliverAIJoin(bot);
            for(const auto& bot:state.bots)if(!bot.joined)require(GetTickCount64()-bot.requestedAt<30000,"practice AI joining deadline");
            if(!state.loopStarted && botsReady(false)) {
                require(ba_local::peerCount==state.bots.size(),"local AI producer count mismatch");
                OfflineSetLocalReady(true);require(ba_local::ready.load(),"local AI readiness failed");state.loopStarted=true;
                ba::log("Local AI all ready: bots=%zu sharedSimulation=1 producers=%zu",state.bots.size(),ba_local::peerCount+1);
            }
            if(ba::flag(L"-practice-ai-smoke") && ba::flag(L"-lan-smoke"))
                ba_lan_smoke::enqueue(gameServer,ba_local::lastSubmittedFrame+1);
            OfflineGameUpdate(gameServer,method);
            if(ba_local::failed.load())throw std::runtime_error("practice input loop failed");
            // World creation precedes the AI join and native UI loading. Keep
            // feedback until both players can run and the original FSM is InGame.
            if(state.loadingTicket && state.humanReady && state.humanJoined && botsReady(true) &&
               ba_local::ready.load() && ba_dedicated::loadingInGame()) {
                ba::log("Match loading readiness: source=%s ticket=%llu nativeInGame=1 botReady=1 joinDelivered=1 localReady=1 humanJoined=1 botJoined=1 match=%s",
                    state.mode==4?"practice":"public",static_cast<unsigned long long>(state.loadingTicket),state.match.c_str());
                ba_match_loading::success(state.loadingTicket);state.loadingTicket=0;
            }
            Obj sim=ba::read<Obj>(gameServer,0x140);
            if(ba::flag(L"-human-cosmetics-smoke") && !state.humanCosmeticsProven && state.humanJoined && botsReady(true)) {
                ba_cosmetics::practiceHumanProof(gameServer,state.humanCosmetics,state.humanDeck->get());state.humanCosmeticsProven=true;
            }
            // The usual inventory cadence is10s. A separately requested HQ
            // focus needs its later-frame capture before ordinary input pans again.
            if(ba::flag(L"-human-cosmetics-focus-hq") && ba::flag(L"-human-cosmetics-smoke") &&
                !state.humanInGameIdentity && botsReady(true))state.humanInGameIdentity=publicIdentity(false,true);
            if(ba::flag(L"-practice-ai-smoke") && botsReady(false) && GetTickCount64()-state.diagnostic>=10000) {
                state.diagnostic=GetTickCount64();Root paused(ba::call(manager(),"GetAnyAIPaused"));
                for(const auto& bot:state.bots) {
                    ba::log("Practice AI cadence: sim=%d aiUpdated=%d hasDll=%d anyPaused=%d simFlag1b0=%d joining=%d humanStep=%.6f aiStep=%.6f",
                        ba::read<int>(sim,0xa8),ba::get<int>(manager(),"_lastUpdatedFrame"),ba::get<bool>(manager(),"_hasDllAI")?1:0,
                        boolean(paused.get())?1:0,ba::read<bool>(sim,0x1b0)?1:0,ba::get<int>(bot.process->get(),"_joiningStatus"),
                        ba::native<float(*)(Obj,Obj)>(0x3e4fa20)(gameServer,nullptr),ba::native<float(*)(Obj,Obj)>(0x3e4fa20)(bot.ai->get(),nullptr));
                    uint32_t army=bot.army;void* profileArgs[]={&army};Root effective(ba::call(manager(),"ActiveAIProfile",1,profileArgs));
                    if(effective.get()) {
                        Root tuning(ba::get<Obj>(effective.get(),"AIFuzzyTuning"));
                        ba::log("Practice effective AI profile: id=%u expectedTableEntry=%d name=%s tuning=%s",
                            ba::get<uint32_t>(effective.get(),"_id"),effective.get()==tableElement("AIProfileTable",bot.profile)?1:0,
                            ba_catalog::utf8(ba::get<Obj>(effective.get(),"Name")).c_str(),
                            tuning.get()?ba_catalog::utf8(ba::call(tuning.get(),"get_name")).c_str():"null");
                    }
                    ba_audit::practiceAIView(bot.process->get(),ba::read<int>(sim,0xa8));
                }
                if(state.mode!=4 && ba::flag(L"-public-ai-smoke") && !state.inGameIdentity)state.inGameIdentity=publicIdentity(false);
                if(ba::flag(L"-human-cosmetics-smoke") && !state.humanInGameIdentity)state.humanInGameIdentity=publicIdentity(false,true);
            }
            if(ba_rating::proof() && state.mode==1 && !state.conceded && ba::read<int>(sim,0xa8)>=350) {
                // Both services share the same simulation. In an isolated proof
                // only, enqueue the original concession on the selected service.
                const bool bot=ba::flag(L"-ladder-proof-victory");
                Obj queue=ba::read<Obj>(gameServer,0x180);
                if(!ba_local::count(queue)) {
                    state.conceded=true;ba::call(sim,"ConcedeGame");
                    if(bot) {
                        require(ba_local::count(queue)==1,"proof concession missing");
                        Root command(ba_local::dequeue(queue));
                        Root action(ba_local::toProto(command.get()));
                        Root execute(ba::call(action.get(),"get_ExecuteCommand"));
                        Root groups(ba::get<Obj>(execute.get(),"entityTypeData_"));
                        require(ba_local::count(groups.get())==1,"unexpected concession groups");
                        Root ids(ba::get<Obj>(ba_bootstrap::item(groups.get(),0),"entityIds_"));
                        Root game(ba::get<Obj>(ba::owner,"<PlayerGameInstance>k__BackingField"));
                        Root frame(ba::call(game.get(),"get_SimFrame"));
                        auto hq=ba::native<uint32_t(*)(Obj,uint32_t,Obj)>(0x3c6f290);
                        uint32_t target=hq(frame.get(),1,nullptr);
                        require(target!=UINT32_MAX && ba_local::count(ids.get())==1 &&
                            ba_lan_bootstrap::uintAt(ids.get(),0)==hq(frame.get(),0,nullptr),"proof HQ mismatch");
                        int index=0;void* set[]={&index,&target};ba::call(ids.get(),"set_Item",2,set);
                        ba_local::enqueue(ba::read<Obj>(state.bots.front().ai->get(),0x188),action.get());
                    }
                    ba::log("LADDER PROOF automated concession: bot=%d",bot);
                }
            }
            if(ba::flag(L"-practice-ai-smoke") && !ba::flag(L"-practice-ai-smoke-natural") && !state.conceded && ba::read<int>(sim,0xa8)>=smokeFrames()) {
                state.conceded=true;ba::call(sim,"ConcedeGame");ba::log("PRACTICE SMOKE native ConcedeGame (automated)");
            }
            Obj data=ba::call(ba::owner,"get_MatchDataManager"),info=ba::get<Obj>(data,"_matchInfo");
            if(info && ba::get<bool>(info,"MatchCompleted")) {
                require(ba::get<int>(info,"GameMode")==state.mode,"local AI result mode mismatch");
                if(!state.completionInfo) {
                    root(state.completionInfo,info);state.completionAt=GetTickCount64();ba_local::ready.store(false);return true;
                }
                require(info==state.completionInfo->get(),"practice completed match changed before result");
                require(GetTickCount64()-state.completionAt<5000,"practice completion UI subscriber deadline");
                Obj listener=completionListener(gameServer,data);if(!listener)return true;
                if(!state.completionUI){root(state.completionUI,listener);return true;}
                require(listener==state.completionUI->get(),"practice completion UI changed before result");
                ba_local::ready.store(false);state.result=true;state.phase=Phase::Result;
                const auto winner=ba::get<uint32_t>(info,"WinningAllianceId");
                ba_dedicated_results::endResponse(gameServer,info,0,humanId(),winner,false);
                ba_pass::complete(state.match,state.mode,ba::read<int>(sim,0xa8),winner);
                // After validated completion and the one-way transition to Result.
                // Local army 0 is always on alliance 0 (checked in mapReady).
                if(state.mode!=4 && !state.ladder.fixed && winner<=1)try {
                    const auto next=ba_ai_ladder::afterSolo(state.ladder,state.mode,winner==0);
                    ba_ai_ladder::Roster scores;
                    scores.count=static_cast<int>(participants());
                    scores.ratings.fill(state.ladder.opponent);scores.ratings[0]=next.player;
                    ba_rating::save(next,{state.match,state.ladder.player,next.player,scores,true,
                        next.wins>state.ladder.wins?next.wins:-1});
                    ba::log("AI ladder result: before=%d opponent=%d won=%d after=%d match=%s",
                        state.ladder.player,state.ladder.opponent,winner==0,next.player,state.match.c_str());
                } catch(const std::exception& e) {ba::log("AI ladder save failed: %s",e.what());}
            }
        }
    }catch(const std::exception& e){fail("game update",e);}
    return true;
}
static void release() {
    require(ba_dedicated_session::inMenu() && ba_dedicated_session::worldIdle(server()) &&
        !ba::get<uint64_t>(manager(),"_aiWorld") && !ba_local::count(ba::get<Obj>(manager(),"_aiPlayers")),"practice native shutdown not complete");
    ba_local::ready.store(false);ba_local::accepting.store(false);
    {
        ba_local::QueueLock lock;
        std::vector<Obj> producers{server()};for(const auto& bot:state.bots)if(bot.ai)producers.push_back(bot.ai->get());
        for(Obj producer:producers)if(producer)
            for(size_t offset:{size_t(0x180),size_t(0x188)}) {
                Obj queue=ba::read<Obj>(producer,offset);if(queue)ba::call(queue,"Clear");
            }
    }
    if(ba_local::peerCount)ba_local::detachPeers();
    for(auto& bot:state.bots){bot.process.reset();bot.ai.reset();}
    ba_dedicated_session::releaseRoot(ba_local::serverRoot);
    ba_local::failed.store(false);ba_local::updateThread=0;ba_local::previousTime=0;
    ba_local::submittedTicks=0;ba_local::lastSubmittedFrame=-1;ba_local::accumulatedMs=0;
    ba_bootstrap::awaitingWorld=false;ba_bootstrap::creating=false;
    ba_dedicated_session::releaseRoot(ba_bootstrap::frontRoot);ba_bootstrap::bootstrapThread=0;
    // This boundary proves actual native shutdown; requesting a menu transition
    // alone must not pretend that an outstanding async load has been cancelled.
    ba_custom_maps::practiceUpdate(true);
    ba_match_loading::cancel(state.loadingTicket,"practice returned to menu");state.loadingTicket=0;
    if(ba::localMenu()) {
        if(ba::unified())ba_client::releaseLocal(state.front->get(),state.worldLease);
        ++completed;ba::log("Practice returned: completed=%u mode=%d seat=-1 presenceRetained=0 standalone=1",completed,state.mode);
        state=State{};return;
    }
    if(ba_lan::stopped) {
        ba::log("Practice native shutdown complete; disconnected presence recovery deferred to menu");
        state=State{};return;
    }
    state.phase=Phase::Returning;
    state.request=ba_community::send(wire::practice(ba_community::nextRequest(),false));
}
static bool frontUpdate(Obj front) {
    if(!active())return false;
    try {
        require(state.front && state.front->get()==front,"practice front ownership");
        ba_custom_maps::practiceUpdate();
        if(!ba::localMenu() && !ba_lan::stopped) {
            try{ba_lan::poll();ba_community_native::update(front);}
            catch(const std::exception& e){ba_lan::fail("practice presence",e);}
        }
        if(!active())return true;
        if(state.searchTicket && state.mode==1 && ba_match_search::diagnostic() && !ba::flag(L"-public-late-assignment-smoke") && cancelledSearches==0 &&
            state.phase==Phase::Building && !state.buildStarted && GetTickCount64()-state.began>=2500)
            ba_match_search::clickCancel(state.searchTicket);
        if(state.cancelRequested) {
            ba_match_search::release(state.searchTicket,"cancelled");
            if(state.buildStarted && !state.builderReturned)return true;
            require(state.mode!=4 && ba::unified() && ba_dedicated_session::inMenu() &&
                ba_dedicated_session::worldIdle(server()) && !ba_bootstrap::awaitingWorld,
                "public cancellation before native builder finished");
            if(state.buildStarted) {
                require(ba_bootstrap::creating && ba_bootstrap::frontRoot &&
                    ba::api<Obj(*)(uint32_t)>("il2cpp_gchandle_get_target")(ba_bootstrap::frontRoot)==front,
                    "cancelled public builder owner mismatch");
                ba_bootstrap::creating=false;ba_bootstrap::bootstrapThread=0;
                ba_dedicated_session::releaseRoot(ba_bootstrap::frontRoot);
            }
            ba_client::releaseLocal(front,state.worldLease);++cancelledSearches;
            ba::log("Public search cancelled: ticket=%llu builderReturned=%d nativeWorld=0 cancelled=%u",
                static_cast<unsigned long long>(state.searchTicket),state.builderReturned?1:0,cancelledSearches);
            state=State{};return true;
        }
        if(state.phase==Phase::Building && !state.buildStarted &&
           !(state.searchTicket && state.mode==1 && ba_match_search::diagnostic() && GetTickCount64()-state.began<4000))build();
        if((state.phase==Phase::Running || state.phase==Phase::Failed) && !ba_bootstrap::creating &&
           !ba_bootstrap::awaitingWorld && ba_dedicated_session::inMenu() && ba_dedicated_session::worldIdle(server()) &&
           !ba::get<uint64_t>(manager(),"_aiWorld") && !ba_local::count(ba::get<Obj>(manager(),"_aiPlayers"))) {
            release();return true;
        }
        if(state.phase==Phase::Result) {
            if(!state.modalReleased && ba_dedicated_session::worldIdle(server())) {
                Root login(ba_dedicated_session::loginController(front,server()));
                if(login.get() && ba::get<Obj>(login.get(),"_activeShowUIObject")==ba::get<Obj>(login.get(),"_disconnectedModal")) {
                    state.modalReleased=true;ba::call(login.get(),"HideReconnectUI");
                }
            }
            if(ba_dedicated_session::inMenu() && ba_dedicated_session::worldIdle(server()))release();
            else if(ba::flag(L"-practice-ai-smoke") && !state.continued && state.result && ba_dedicated_session::worldIdle(server())) {
                Obj controller=ba::get<Obj>(ba::owner,"<UIPostGameController>k__BackingField");
                Obj result=controller?ba::get<Obj>(controller,"_matchResultState"):nullptr;
                Obj fsm=controller?ba::get<Obj>(controller,"_fsm"):nullptr;
                if(result && fsm && ba::get<Obj>(fsm,"_currentState")==result) {
                    Obj vm=ba::get<Obj>(result,"_matchResultVM"),nav=vm?ba::get<Obj>(vm,"_navigationStack"):nullptr;
                    if(nav && !ba_local::count(ba::get<Obj>(nav,"_navigationStack"))) {
                        if(ba::flag(L"-human-cosmetics-smoke") && !state.humanResultIdentity) {
                            require(state.humanCosmeticsProven && state.humanInGameIdentity,"human cosmetic live-world proof incomplete");
                            if(!state.identityWait)state.identityWait=GetTickCount64();
                            require(GetTickCount64()-state.identityWait<10000,"human result identity binding deadline");
                            state.humanResultIdentity=publicIdentity(true,true);if(!state.humanResultIdentity)return true;
                            state.humanResultCaptureAt=GetTickCount64();return true;
                        }
                        if(state.humanResultCaptureAt && !state.humanResultCaptured) {
                            if(GetTickCount64()-state.humanResultCaptureAt<2500)return true;
                            require(publicIdentity(true,true),"human result binding lost before settled capture");
                            humanProfileCapture(true);state.humanResultCaptured=true;
                        }
                        if(state.mode!=4 && ba::flag(L"-public-ai-smoke") && !state.resultIdentity) {
                            if(!state.identityWait)state.identityWait=GetTickCount64();
                            require(GetTickCount64()-state.identityWait<10000,"public result identity binding deadline");
                            state.resultIdentity=publicIdentity(true);if(!state.resultIdentity)return true;
                        }
                        if(ba_rating::proof()) {
                            static ULONGLONG due=0;
                            if(!due)due=GetTickCount64()+2800;
                            if(GetTickCount64()<due)return true;
                            due=0;
                        }
                        state.continued=true;ba::call(vm,"OnContinue");ba::log("PRACTICE SMOKE native Continue (automated)");
                    }
                }
            }
        }
    }catch(const std::exception& e){fail("front update",e);}
    return true;
}
static const std::vector<int>& smokeModes() {
    static const auto modes=[]() {
        std::vector<int> result;const auto value=ba::argument(L"-practice-ai-smoke-modes=");
        if(value.empty())return result;
        require(ba::unified() && ba::flag(L"-practice-ai-smoke") && ba::flag(L"-public-ai-smoke"),"mode sequence requires explicit unified diagnostic flags");
        require(value.size()<=15 && value.size()%2==1,"local mode sequence length invalid");
        for(size_t i=0;i<value.size();i+=2) {
            const char digit=value[i];require(digit=='1' || digit=='2' || digit=='4' || digit=='5',"local mode sequence contains unsupported mode");
            if(i+1<value.size())require(value[i+1]==',',"local mode sequence separator invalid");
            result.push_back(digit-'0');
        }
        return result;
    }();return modes;
}
static int smokeMode() {
    const auto& modes=smokeModes();
    if(!modes.empty()){require(completed<modes.size(),"local mode sequence exhausted");return modes[completed];}
    if(!ba::flag(L"-public-ai-smoke"))return 4;
    const auto requested=ba::argument(L"-public-ai-smoke-mode=","1");
    require(requested=="1" || requested=="2" || requested=="5","public AI smoke mode unsupported");
    return requested=="1"?1:requested=="2"?2:5;
}
static bool publicSmoke(Obj front,int mode) {
    require(ba::unified() && ba::flag(L"-public-ai-experimental"),"public AI smoke requires unified experimental path");
    require(mode==1 || mode==2 || mode==5,"public AI diagnostic button mode invalid");
    Root type(ba_tables::reflectedType("MatchmakingButtonVM","Uncapped.UI"));void* args[]={type.get()};
    Root buttons(ba::invoke(ba::find_class("UnityEngine","Resources"),nullptr,"FindObjectsOfTypeAll",1,args));
    require(buttons.get()!=nullptr,"public matchmaking buttons unavailable");
    const auto count=ba::api<uintptr_t(*)(Obj)>("il2cpp_array_length")(buttons.get());
    require(count<=1024,"public matchmaking button capacity");Obj selected=nullptr;
    for(size_t i=0;i<count;++i) {
        Obj button=ba::read<Obj>(buttons.get(),0x20+i*sizeof(Obj));
        if(!button || !ba::get<bool>(button,"_isInitialized") || !ba::native<bool(*)(Obj,Obj)>(0x5084710)(button,nullptr))continue;
        Root go(ba::native<Obj(*)(Obj,Obj)>(0x6ec1a0)(button,nullptr));
        if(!go.get() || !ba::native<bool(*)(Obj,Obj)>(0x508a650)(go.get(),nullptr))continue;
        Root model(ba::call(button,"get_Model"));
        if(!model.get() || ba::get<int>(model.get(),"<GameMode>k__BackingField")!=mode)continue;
        if(ba::get<bool>(button,"_isMatching") || ba::get<int>(button,"_lockedReason")!=0)continue;
        Root interactable(ba::call(button,"get_Interactable"));if(!boolean(interactable.get()))continue;
        require(ba::get<Obj>(button,"_gameSettingController")==ba::owner &&
            ba::get<Obj>(button,"_serverManager")==ba::get<Obj>(ba::owner,"<ServiceManager>k__BackingField"),
            "public matchmaking button dependency mismatch");
        require(!selected,"multiple available public mode buttons");selected=button;
    }
    if(!selected)return false;
    ba::native<void(*)(Obj,Obj)>(0x3d23220)(selected,nullptr);
    require(active() && state.mode==mode && state.front->get()==front,"public original button did not start local AI match");
    if(state.searchTicket)ba_match_search::observeButton(selected);
    ba::log("PUBLIC AI SMOKE original mode%d OnMapSelected: owned=1 visible=1 interactable=1 preamble=1 (automated; not mouse input)",mode);
    return true;
}
static Obj editorFlow() {
    if(!ba::owner)return nullptr;
    Root menu(ba::get<Obj>(ba::owner,"<UIMenuController>k__BackingField"));
    if(!menu.get())return nullptr;
    Root flow(ba::get<Obj>(menu.get(),"_menuFlowGraph"));
    if(!flow.get())return nullptr;
    require(ba::klass(flow.get())==ba::find_class("Uncapped.UI","MenuFlowController") &&
        ba::get<Obj>(ba::owner,"_menuFlowController")==flow.get(),"practice menu flow ownership mismatch");
    return flow.get();
}

static Obj editDeckButton() {
    Root flow(editorFlow());
    if(!flow.get())return nullptr;
    Root graph(ba::get<Obj>(flow.get(),"_flowGraph"));
    if(!graph.get())return nullptr;
    Root node(ba::get<Obj>(graph.get(),"ActiveNode"));
    if(!node.get() || ba::klass(node.get())!=ba::find_class("Uncapped.UI","ShowUIObjectNode"))return nullptr;
    Root descriptors(ba::get<Obj>(node.get(),"ShowUIObject")),views(ba::get<Obj>(node.get(),"_uiObject"));
    if(!descriptors.get() || !views.get())return nullptr;
    const auto count=ba::api<uintptr_t(*)(Obj)>("il2cpp_array_length")(descriptors.get());
    require(count<=32,"practice menu descriptor capacity");
    if(ba::api<uintptr_t(*)(Obj)>("il2cpp_array_length")(views.get())!=count)return nullptr;
    Obj found=nullptr;
    for(size_t i=0;i<count;++i) {
        Obj descriptor=ba::read<Obj>(descriptors.get(),0x20+i*sizeof(Obj));
        if(!descriptor || ba::get<int>(descriptor,"_prefabKey")!=3)continue;
        require(!found,"practice duplicate acquired editor");
        found=ba::read<Obj>(views.get(),0x20+i*sizeof(Obj));
    }
    Root view(found);
    if(!view.get() || !ba::read<Obj>(view.get(),0x10) || !ba::get<bool>(view.get(),"_isInitialized"))return nullptr;
    require(ba::klass(view.get())==ba::find_class("Uncapped.UI","EditDeckVM"),"practice acquired editor class mismatch");
    Root owner(ba::get<Obj>(view.get(),"<Owner>k__BackingField"));
    if(!owner.get())return nullptr;
    require(ba::get<bool>(owner.get(),"<IsInitialized>k__BackingField") &&
        ba::get<int>(owner.get(),"<PrefabType>k__BackingField")==3 &&
        ba::get<Obj>(owner.get(),"<Root>k__BackingField")==view.get() &&
        ba::get<Obj>(owner.get(),"_pool")==ba::get<Obj>(node.get(),"_pool"),"practice editor lifetime owner mismatch");
    Obj container=ba::get<Obj>(owner.get(),"_uiContainer");
    if(!container || !ba::native<bool(*)(Obj,Obj)>(0x88a350)(container,nullptr))return nullptr;
    Root go(ba::native<Obj(*)(Obj,Obj)>(0x6ec1a0)(view.get(),nullptr));
    if(!ba::native<bool(*)(Obj,Obj)>(0x508a650)(go.get(),nullptr))return nullptr;
    Root type(ba_community_roster::reflectedType("Uncapped.UI","MatchVSAIButtonVM"));
    Root children(ba::native<Obj(*)(Obj,Obj,bool,Obj)>(0x5089c40)(go.get(),type.get(),true,nullptr));
    const auto childrenCount=ba::api<uintptr_t(*)(Obj)>("il2cpp_array_length")(children.get());
    require(childrenCount<=16,"practice button capacity");
    Obj button=nullptr;
    for(size_t i=0;i<childrenCount;++i) {
        Obj candidate=ba::read<Obj>(children.get(),0x20+i*sizeof(Obj));
        if(!candidate || ba::get<int>(candidate,"_gameModeSelection")!=4)continue;
        require(!button,"practice duplicate mode4 button");
        button=candidate;
    }
    Root vm(button);
    if(!vm.get() || !ba::get<bool>(vm.get(),"_isInitialized") ||
       !ba::native<bool(*)(Obj,Obj)>(0x5084710)(vm.get(),nullptr))return nullptr;
    require(ba::get<Obj>(vm.get(),"<Owner>k__BackingField")==owner.get() &&
        ba::get<Obj>(vm.get(),"_serviceManager")==ba::get<Obj>(ba::owner,"<ServiceManager>k__BackingField") &&
        ba::get<Obj>(vm.get(),"_gameSettingController")==ba::owner,"practice button injection mismatch");
    Root bindings(ba::get<Obj>(vm.get(),"_bindings"));
    if(!bindings.get() || !ba::get<bool>(bindings.get(),"_initialized"))return nullptr;
    return ba::get<Obj>(graph.get(),"ActiveNode")==node.get()?vm.get():nullptr;
}

static void smoke(Obj front) {
    // A separately gated diagnostic may run one local Try Deck after the first
    // public intent retires. Ordinary public probes continue to own the buttons.
    if(ba::flag(L"-public-queue-smoke") && !ba_public::smokePracticeReady())return;
    if(!ba::flag(L"-practice-ai-smoke"))return;
    const auto& modes=smokeModes();
    const size_t matches=modes.empty()?(ba::argument(L"-practice-ai-smoke-matches=","1")=="2"?2u:1u):modes.size();
    if(active() || completed>=matches ||
       !(ba::localMenu()?ba_local_menu::ready(front):ba_community_native::installed))return;
    if(ba::unified() && !ba_client::allowPracticeSmoke())return;
    static ULONGLONG at=0;static bool opened=false,clicked=false;static unsigned round=0,cancelRound=0;
    if(cancelRound!=cancelledSearches){cancelRound=cancelledSearches;at=0;opened=false;clicked=false;}
    if(round!=completed) {
        round=completed;at=0;opened=false;clicked=false;
        if(ba::flag(L"-practice-ai-deck-smoke"))ba_dedicated_deck::rematchSmokeSelection(front);
    }
    if(!at) {
        const unsigned delay=std::stoul(ba::argument(L"-practice-ai-smoke-delay-ms=","3000"));
        require(delay>=3000 && delay<=60000,"practice smoke idle delay outside bounds");
        at=GetTickCount64()+delay;return;
    }
    if(GetTickCount64()<at || clicked)return;
    require(GetTickCount64()-at<30000,"practice native Edit Deck availability deadline");
    require(ba_dedicated_session::inMenu() && ba_dedicated_session::worldIdle(ba::read<Obj>(front,0xd8)),"practice smoke requires idle menu");
    const int mode=smokeMode();
    if(mode!=4){clicked=publicSmoke(front,mode);return;}
    Root flow(need(editorFlow(),"practice menu flow unavailable"));
    if(!opened) {
        Root link(ba::make("Uncapped.UI","UILink"));ba::set<int>(link.get(),"PrefabKey",3);
        ba::native<void(*)(Obj,Obj,Obj)>(0x3d52440)(flow.get(),link.get(),nullptr);opened=true;
        ba::log("PRACTICE SMOKE native menu TravelToScreen EditDeck key=3 (automated)");return;
    }
    Root vm(editDeckButton());
    if(!vm.get())return;
    Root buttonType(ba_community_roster::reflectedType("Doozy.Runtime.UIManager.Components","UIButton"));
    Root control(ba::native<Obj(*)(Obj,Obj,Obj)>(0x50856a0)(vm.get(),buttonType.get(),nullptr));
    if(!control.get() || !ba::native<bool(*)(Obj,Obj)>(0x5084710)(control.get(),nullptr) ||
        !ba::native<bool(*)(Obj,Obj)>(0x53af310)(control.get(),nullptr))return;
    const auto mapOption=completed && ba::flag(L"-practice-ai-smoke-return-grid")?std::string("test-grid"):ba::argument(L"-practice-ai-smoke-map=");
    auto map=ba_practice_maps::Map::Standard;
    if(!mapOption.empty()) {
        using Map=ba_practice_maps::Map;
        if(mapOption=="test-grid")map=Map::TestGrid;
        else if(mapOption=="desert")map=Map::Desert;
        else if(mapOption=="temple" && ba_custom_maps::available())map=Map::Temple;
        else if(mapOption=="turtle" && ba_custom_maps::available())map=Map::Turtle;
        else if(mapOption=="local" && ba_custom_maps::available())map=Map::Local;
        else require(false,"unknown or unavailable practice map diagnostic choice");
        if(!ba_practice_maps::smokeSelect(map))return;
    }
    ba::native<void(*)(Obj,Obj)>(0x3d25e20)(vm.get(),nullptr);clicked=true;
    require(active() && state.mode==4 && state.map==map,"practice original button did not start the selected map");
    ba::log("PRACTICE SMOKE original EditDeck mode4 callback: owned=1 visible=1 interactable=1 preamble=1 (automated; not mouse input)");
}
static void releaseOfflineIdleDisconnect(Obj front) {
    // The original login controller watches the deliberately disconnected front
    // service. Cancel only its owned legacy disconnect UI, once per idle return.
    // In particular, cancel its delayed coroutine even before a modal appears.
    Obj game=ba::read<Obj>(front,0xd8);
    if(!ba_local_menu::ready(front) || active() || !ba_dedicated_session::inMenu() ||
       !ba_dedicated_session::worldIdle(game) || ba::read<bool>(ba::owner,0x280))return;
    static unsigned generation=0,checks=0,observations=0;
    static bool attempted=false;
    static ULONGLONG checkAt=0,observationAt=0;
    if(generation!=completed) {
        generation=completed;checks=observations=0;attempted=false;checkAt=observationAt=0;
    }
    const ULONGLONG now=GetTickCount64();
    if(attempted) {
        if(!ba::flag(L"-practice-ai-smoke") || observations>=6 || now<observationAt)return;
        observationAt=now+5000;++observations;
        Root controller(ba_dedicated_session::loginController(front,game));
        require(controller.get()!=nullptr,"offline idle login owner disappeared");
        Obj activeDescriptor=ba::get<Obj>(controller.get(),"_activeShowUIObject");
        Obj modal=ba::get<Obj>(controller.get(),"_activeModal");
        ba::log("Practice offline idle observation: generation=%u sample=%u clear=%d activeShow=%p modal=%p worldIdle=1",
            generation,observations,(!activeDescriptor && !modal)?1:0,activeDescriptor,modal);
        return;
    }
    if(checks>=120 || now<checkAt)return;
    checkAt=now+250;++checks;
    Root controller(ba_dedicated_session::loginController(front,game));if(!controller.get())return;
    if(ba::get<bool>(controller.get(),"_isTrackingGameConnection") ||
       ba::read<int>(front,0x118)!=0 || ba::read<Obj>(front,0x20) || ba::read<bool>(front,0x38))return;
    Obj descriptor=ba::get<Obj>(controller.get(),"_disconnectedModal");
    Obj activeDescriptor=ba::get<Obj>(controller.get(),"_activeShowUIObject");
    Obj modal=ba::get<Obj>(controller.get(),"_activeModal");
    if(!((descriptor && activeDescriptor==descriptor) || (!activeDescriptor && !modal)))return;
    attempted=true; // Never repeat a partially failed native destruction.
    ba::log("Practice offline idle disconnect release: generation=%u frontStatus=0 originalChannel=null tracking=0 activeShow=%p modal=%p; one original HideReconnectUI call",
        generation,activeDescriptor,modal);
    ba::call(controller.get(),"HideReconnectUI");
    observationAt=now+5000;
}
static void offlineUpdate(Obj front) {
    if(!ba::offlinePractice() || !ba_local_menu::ensure(front))return;
    try {
        static bool logged=false;
        if(!logged){logged=true;ba::log("Offline practice menu ready: native local deck storage; no community or LAN transport; BA_RESURRECTION_OFFLINE_PRACTICE_V1");}
        if(frontUpdate(front))return;
        releaseOfflineIdleDisconnect(front);
        ba_practice_settings_ui::update(front);
        ba_practice_maps::update();
        if(!ba::flag(L"-practice-settings-smoke") || ba_practice_settings_ui::smokeComplete())smoke(front);
    }catch(const std::exception& e){
        if(active())fail("offline menu",e);
        else ba::log("Offline practice menu failed: %s",e.what());
    }
}
}
extern "C" __declspec(dllexport) void OfflinePracticeAIJoin(void* ai,void* connection,bool spectator,void* method) {
    ba::init();
    if(!ba_practice::active() || !ai || !ba_practice::botForIdentity(ba::get<ba::Obj>(ai,"_playerGameHandle"))) {
        ba::native<void(*)(void*,void*,bool,void*)>(0x3e53940)(ai,connection,spectator,method);return;
    }
    try{ba_practice::captureAIJoin(ai,connection,spectator);}
    catch(const std::exception& e){ba_practice::fail("AI join",e);}
}
