#pragma once
#include "ai_ladder_profile.hpp"

// Unity thread only. The settings session owns the profile for this process.
namespace ba_rating {
using namespace ba_ai_ladder;
using Bytes=std::vector<unsigned char>;
constexpr unsigned char offer=81,report=82,roster=83;
constexpr uint32_t revision=4;
static Match profile{};
static bool loaded=false,unavailable=false;
static uint64_t relayGeneration=0;
static int published=-1;
static Roster pairing;
static std::string pairedMatch;
struct Result {
    std::string id;
    int before=0,after=0;
    Roster players;
    bool localAI=false;
    int provingWins=-1;
};
static Result result;

static bool load() {
    if(!loaded && !unavailable)try {
        profile=read(ba_native_settings::prepareSession());
        loaded=true;
    } catch(const std::exception& e) {
        unavailable=true;
        ba::log("Local ladder unavailable: %s",e.what());
    }
    return loaded;
}
static void publish() {
    if(relayGeneration!=ba_community::generation || !ba_community::online || !load() || published==profile.player)return;
    // Keep the human rating separate from the local Auto/fixed bot target.
    ba_lan::send(report,{static_cast<unsigned char>(profile.player),static_cast<unsigned char>(profile.player>>8),
        static_cast<unsigned char>(profile.opponent),static_cast<unsigned char>(profile.opponent>>8)});
    published=profile.player;
}
static void receive(unsigned char type,const Bytes& payload,const std::string& matchId) {
    if(type==offer) {
        if(!payload.empty() || relayGeneration==ba_community::generation)
            throw std::runtime_error("invalid ladder offer");
        relayGeneration=ba_community::generation;published=-1;pairedMatch.clear();
        publish();return;
    }
    if(relayGeneration!=ba_community::generation || matchId.size()!=32 ||
       (payload.size()!=36 && payload.size()!=40) || !std::equal(matchId.begin(),matchId.end(),payload.begin()) ||
       matchId==pairedMatch)throw std::runtime_error("invalid ladder roster");
    Roster players;players.count=static_cast<int>((payload.size()-32)/2);
    for(int i=0;i<players.count;++i) {
        players.ratings[i]=payload[32+2*i]+256*payload[33+2*i];
        validateRating(players.ratings[i]);
    }
    const int seat=ba::lanSlot();
    if(seat<0 || seat>=players.count || !load() || players.ratings[seat]!=profile.player) {
        ba::log("Ladder skipped: local seat rating changed before assignment");return;
    }
    pairing=players;pairedMatch=matchId;
    ba::log("Ladder pairing: match=%s seats=%d local=%d opponent=%d",matchId.c_str(),players.count,
        profile.player,players.ratings[1-(seat%2)]);
}
static void save(const Match& next,Result completed) {
    write(ba_native_settings::prepareSession(),next);
    profile=next;loaded=true;result=std::move(completed);
}
static bool proof() {
    return ba::flag(L"-ladder-proof") && ba::flag(L"-practice-ai-smoke") && ba::flag(L"-play-offline") &&
        ba_native_settings::session && ba_native_settings::session->profile().rfind("nativestest_",0)==0;
}
static void prepareRewards();
static void refreshTeamLocks();
static void networkResult(const std::string& id,uint32_t winner,int seat) {
    if(winner>1 || id.empty() || pairedMatch!=id || relayGeneration!=ba_community::generation)return;
    pairedMatch.clear();
    try {
        const int after=pairing.after(seat,winner);
        if(pairing.ratings[seat]!=profile.player)return;
        Match next=match(after,profile.fixed?profile.opponent:auto_rating);
        next.wins=profile.wins;
        Roster scores=pairing;
        for(int i=0;i<scores.count;++i)scores.ratings[i]=pairing.after(i,winner);
        save(next,{id,profile.player,after,scores});
        ba::log("Network ladder result: match=%s seat=%d winner=%u before=%d after=%d",id.c_str(),seat,winner,result.before,after);
    } catch(const std::exception& e){ba::log("Network ladder save failed: %s",e.what());}
}
}
