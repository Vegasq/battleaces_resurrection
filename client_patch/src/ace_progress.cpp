#pragma once
#include "ace_progress.hpp"

namespace ba_ace {
using ba::Obj;
using ba_local::Root;
using ba_tables::require;
static auto& daily=*new ba_tables::Asset("DailyLoginRewardTrackDefinition","6d35eb3918de84441a3c101b8c3384cb");
struct Gift {
    uint32_t key=0,item=0;
    std::unique_ptr<Root> reward;
};
static auto& gifts=*new std::array<Gift,days>();
static Profile profile;
static Logins logins;
static bool loaded=false,profileReady=false,loginReady=false,newDay=false;
// This is only a presentation preference. Keep recording results and
// granting daily items even when the experimental screen is disabled.
static bool profileViewEnabled=false;
static bool developerMenu=false;
static void load() {
    if(loaded)return;
    loaded=true;
    try {
        auto flag=ba_pass::readProgress<4>(file(ba_native_settings::prepareSession(),L"profile-view.txt"));
        profileViewEnabled=flag && *flag=="1\n";
    } catch(const std::exception& e){ba::log("Profile view disabled: %s",e.what());}
    try {
        auto flag=ba_pass::readProgress<4>(file(ba_native_settings::prepareSession(),L"developer-menu.txt"));
        developerMenu=flag && *flag=="1\n";
    } catch(const std::exception& e){ba::log("Developer menu disabled: %s",e.what());}
    try {
        auto data=ba_pass::readProgress<2048>(file(ba_native_settings::prepareSession(),L"player-profile.txt"));
        if(data)profile=parseProfile(*data);
        profileReady=true;
    } catch(const std::exception& e){ba::log("Player profile retained: %s",e.what());}
}
static Game snapshot(int frame,int mode,Obj local,bool won) {
    Root manager(ba::call(ba::owner,"get_MatchDataManager"));
    Root info(ba::get<Obj>(manager.get(),"_matchInfo")),entries(ba::get<Obj>(manager.get(),"_players"));
    Game game{ba_contracts::utcSeconds(),frame,ba::get<int>(info.get(),"PlayerCount"),mode,won};
    require((game.players==2 || game.players==4) && entries.get() &&
        ba_catalog::length(entries.get())>=size_t(game.players),"missing game roster");
    int ally=1,enemy=game.players/2;
    const auto side=ba::get<uint32_t>(local,"AllianceID");
    for(int i=0;i<game.players;++i) {
        Root entry(ba_catalog::arrayAt(entries.get(),i)),player(ba::get<Obj>(entry.get(),"Player"));
        require(player.get(),"missing player");
        const bool team=ba::get<uint32_t>(player.get(),"AllianceID")==side;
        const int pos=player.get()==local?0:team?ally++:enemy++;
        require(pos<(team?game.players/2:game.players),"unexpected team");
        Seat& seat=game.seats[pos];
        seat.portrait=ba::get<uint32_t>(player.get(),"Portrait");
        seat.banner=ba::get<uint32_t>(player.get(),"Banner");
        Obj deck=ba::get<Obj>(player.get(),"Deck"),units=ba::get<Obj>(deck,"UnitIDs");
        require(units && ba_catalog::length(units)==8,"missing deck");
        for(int j=0;j<8;++j) {
            seat.units[j]=ba::read<uint32_t>(units,0x20+4*j);
            require(playable(seat.units[j]),"unrecognized history unit");
        }
    }
    require(enemy==game.players && ally==game.players/2,"invalid teams");
    return game;
}
static void complete(const std::string& id,Obj sim,unsigned winner,int frame,int mode) {
    load();
    if(!profileReady || !sim)return;
    try {
        Obj player=ba::get<Obj>(sim,"_localPlayer");
        if(!player)return;
        const auto alliance=ba::get<uint32_t>(player,"AllianceID");
        auto next=profile;
        if(alliance>1)return;
        std::optional<Game> game;
        try{game=snapshot(frame,mode,player,alliance==winner);}
        catch(const std::exception& e){ba::log("Profile history entry unavailable: %s",e.what());}
        if(!next.finish(id,alliance==winner,game?&*game:nullptr))return;
        ba_pass::writeProgress(file(ba_native_settings::prepareSession(),L"player-profile.txt"),record(next));
        profile=std::move(next);
        ba::log("Player profile result: games=%d wins=%d",profile.games,profile.wins);
    }catch(const std::exception& e){ba::log("Player profile save failed: %s",e.what());}
}
static bool prepare(Obj cosmetics) {
    load();
    static bool failed=false;
    if(loginReady || failed)return true;
    try {
        if(!daily.ready())return false;
        Root list(ba::get<Obj>(daily.get(),"_items"));
        require(list.get() && ba_catalog::length(list.get())==days,"unexpected login reward track");
        for(int i=0;i<days;++i) {
            Obj def=ba_catalog::arrayAt(list.get(),i);
            Root reward(ba::get<Obj>(def,"_reward"));
            Root items(ba::get<Obj>(reward.get(),"_items"));
            require(ba::get<int>(def,"_id")==i+1 && ba::get<int>(reward.get(),"_rewardType")==0 &&
                items.get() && ba_catalog::length(items.get())==1,"unexpected login reward");
            gifts[i].key=ba::get<uint32_t>(ba_catalog::arrayAt(items.get(),0),"_id");
            gifts[i].reward=std::make_unique<Root>(reward.get());
        }
        Root entries(ba::call(cosmetics,"get_Elements"));
        for(size_t i=0;i<ba_catalog::length(entries.get());++i) {
            Root item(ba_catalog::arrayAt(entries.get(),i)),def(ba::call(item.get(),"get_Definition"));
            auto key=ba::get<uint32_t>(def.get(),"EntitlementKey");
            for(auto& g:gifts)if(g.key==key) {
                require(!g.item,"duplicate login cosmetic");
                g.item=ba_catalog::unbox<uint32_t>(ba::call(item.get(),"get_ID"));
            }
        }
        for(const auto& g:gifts)require(g.item && g.key,"missing daily cosmetic");
        const auto dest=file(ba_native_settings::prepareSession(),L"daily-login-1.txt");
        const auto data=ba_pass::readProgress(dest);
        auto next=data?parseLogins(*data):Logins{};
        const bool claim=next.visit(ba_contracts::utcDay());
        if(claim)ba_pass::writeProgress(dest,record(next));
        logins=next;loginReady=true;newDay=claim;
        ba::log("Daily login: day=%d granted=%d item=%u",logins.count(),claim,claim?gifts[logins.count()-1].item:0);
    } catch(const std::exception& e) {
        failed=true;
        ba::log("Daily login unavailable, keeping saved progress: %s",e.what());
    }
    return true;
}
static bool available(uint32_t id,bool key) {
    if(loginReady)for(int i=logins.count();i<days;++i)
        if(id==(key?gifts[i].key:gifts[i].item))return false;
    return true;
}
}
