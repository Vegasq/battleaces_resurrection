#pragma once
#include "public_attempt.hpp"
#include "solo_ai_policy.hpp"
namespace ba_practice_maps {static void smokeClick(ba::Obj,bool,ba::Obj,ba::Obj,bool);}
// Unity-thread public matchmaking adapter. Custom lobby ownership stays separate.
namespace ba_public {
using ba::Obj;using ba_local::Root;
namespace q=ba_public_wire;
namespace c=ba_community_wire;
using q::require;
struct Current {
    ba_public_attempt::Attempt intent;ba_solo_ai::Handoff solo;Root front,controller,deckSnapshot;
    ba_cosmetics::FrozenLoadout appearance;
    uint32_t enterRequest=0,readyRequest=0,cancelRequest=0,returnRequest=0;
    bool lost=false,cancelAck=false,cancelRejected=false,returnAck=false,joining=false,aborting=false,cleanup=false;
    bool found=false,returning=false,group=false;std::string partyId;uint64_t leaderTicket=0;std::string failure;
    Current(uint64_t ticket,int mode,const c::Loadout& selected,Obj f,Obj owner,Obj deck,const ba_cosmetics::FrozenLoadout& frozen,ba_solo_ai::Host host):
        intent(ticket,mode,selected,GetTickCount64()),solo(host),front(f),controller(owner),deckSnapshot(deck),appearance(frozen){}
};
static auto& current=*new std::unique_ptr<Current>();
static uint64_t lastTicket=0;
static ba_match_loading::Ticket errorNotice=0;
static unsigned completed=0,smokeStarted=0;
static bool smokeCancelled=false;
static uint64_t smokeRetryAt=0;
static auto& oldMatches=*new std::deque<std::string>();
static bool active(){return static_cast<bool>(current);}
static ba_solo_ai::Host soloAiHost() {
    static const auto value=ba_solo_ai::parseHost(ba::argument(L"-solo-ai-host=","local"));return value;
}
static bool smokeGate(bool practice=false);
static bool smokePracticeReady() {
    if(ba_custom_transition::enabled())return ba_custom_transition::allowPractice();
    return ba::flag(L"-public-practice-transition-smoke") && ba::flag(L"-public-queue-smoke") &&
        ba::flag(L"-public-queue-smoke-retry-gate") && lastTicket==1 && !active() && smokeGate(true);
}
static bool deckLocked(){return current && current->intent.entered && !current->intent.retired;}
static bool ignoreMatchData(){return current && (current->intent.cancelled || current->aborting);}
static void controlReset(){if(current){current->lost=true;current->failure="community connection retired";}}
static void connectionFailed(const char* reason){if(current){current->lost=true;current->failure=reason;}}
static void forget() {
    if(current && !current->intent.match.empty()) {
        if(oldMatches.size()==16)oldMatches.pop_front();oldMatches.push_back(current->intent.match);
    }
    current.reset();
}
static void closeControl(Obj front,const char* reason) {
    ba_client::connectRequested=false;
    ba_client::retireControl(front,reason);
}
static void finishMenu(Obj front,const char* reason,bool disconnect,bool error=false) {
    require(current && !current->joining && ba_client::worldOwner==ba_client::Owner::None &&
        ba_client::nativeIdle(front) && ba_dedicated_session::inMenu(),"public retirement before idle menu");
    const auto ticket=current->intent.ticket;
    const auto notice=ba_public_attempt::retryNotice(
        current->failure.empty()?current->intent.reason:current->failure,current->lost);
    ba_match_search::release(ticket,reason);
    if(disconnect)closeControl(front,reason);
    else ba_community_native::restoreIdentity(front);
    ba::log("Public intent retired: ticket=%llu reason=%s nativeIdle=1 disconnect=%d",
        static_cast<unsigned long long>(ticket),reason,disconnect?1:0);
    if((ba::flag(L"-public-queue-smoke-retry") && smokeStarted==1) || ba::flag(L"-public-startup-retry-smoke"))smokeRetryAt=GetTickCount64()+1000;
    if(ba_dedicated_session::publicSequenceSmoke() && smokeStarted<4)smokeRetryAt=GetTickCount64()+1000;
    ba_remote_profiles::retire(current->intent.match);
    forget();
    if(error) {
        errorNotice=ba_match_loading::begin(ba_match_loading::Source::Dedicated,"public-error:"+std::to_string(ticket),ba_match_loading::Stage::Preparing);
        ba_match_loading::error(errorNotice,notice);
    }
}
static void fallback(Obj front) {
    require(ba_original_commands::allowsLocalFallback(ba_lan::originalCommandScheduling(),soloAiHost()==ba_solo_ai::Host::Server),"server command scheduling test cannot fall back to local AI");
    require(current && !current->group && current->intent.mayFallback() && !current->joining,"ambiguous public fallback after READY");
    const auto ticket=current->intent.ticket;const int mode=static_cast<int>(current->intent.mode);
    Root controller(current->controller.get());
    Root deck(current->deckSnapshot.get());const auto appearance=current->appearance;
    ba::log("Public fallback accepted: ticket=%llu mode=%d beforeAmbiguousCommit=1 elapsedMs=%llu reason=%s",
        static_cast<unsigned long long>(ticket),mode,static_cast<unsigned long long>(GetTickCount64()-current->intent.started),current->failure.c_str());
    forget(); // Transfer the native search ticket to the local match producer.
    try {ba_practice::startMode(front,controller.get(),mode,ticket,deck.get(),&appearance);}
    catch(...) {ba_match_search::release(ticket,"local fallback failed");throw;}
}
static void start(Obj front,Obj controller,int mode,uint64_t leaderTicket) {
    require(ba::unified() && ba::flag(L"-public-queue-experimental"),"public queue adapter not enabled");
    const auto& lobby=ba_community_native::authority;
    Obj party=ba::get<Obj>(front,"_party");
    const bool group=lobby.mode==c::Party && lobby.phase==c::Open && lobby.filled() &&
        ba_community_native::installedLobby==lobby.id && party && ba::get<int>(party,"PartyType")==1;
    if(group && (lobby.host==ba_community::welcome.profile)==(leaderTicket!=0))return;
    if(!group && leaderTicket)return;
    if(group && mode==1){ba::log("Public 1v1 requires leaving the group");return;}
    const auto host=group?ba_solo_ai::Host::Server:soloAiHost();
    if(ba_lan::originalCommandScheduling() && !ba_original_commands::allowsPublic(mode)) {
        ba_match_loading::dismissNotice(errorNotice,"command scheduling scope notice replaced");
        errorNotice=ba_match_loading::begin(ba_match_loading::Source::Dedicated,"original-command-public-scope",ba_match_loading::Stage::Preparing);
        ba_match_loading::error(errorNotice,"Command scheduling supports 1v1, 2v2 and 2vAI.");
        ba::log("Original command public Play rejected: mode=%d supportedModes=1,2,5 ticketCreated=0",mode);return;
    }
    q::participants(mode);
    if(active() || ba_practice::active()){ba::log("Public Play duplicate ignored while an intent/world is active");return;}
    require(ba_local_menu::ready(front) && ba_dedicated_session::inMenu() && ba_client::nativeIdle(front) &&
        ba_client::worldOwner==ba_client::Owner::None && !ba_dedicated_session::joined &&
        (group || (lobby.phase==c::None && !party)) && ba_community_native::requests.empty() &&
        ba_community_invites::operations.empty() && ba_lan::bootstrap.empty(),
        "public search requires an idle menu outside Custom");
    require(ba_dedicated_deck::canReady(front),"public selected deck invalid");
    static bool policyLogged=false;
    if(!policyLogged){policyLogged=true;ba::log("Solo AI hosting policy: host=%s mode=%d BA_RESURRECTION_SOLO_AI_HOST_V1",ba_solo_ai::name(host),mode);}
    if(host==ba_solo_ai::Host::Server)ba::log("Solo AI route: mode=%d host=server publicQueue=1",mode);
    Root deck(ba_dedicated_deck::selectedProto(front));const auto appearance=ba_cosmetics::freezeHuman(front,deck.get());
    const auto selected=ba_cosmetics::wireLoadout(deck.get(),appearance);
    const auto ticket=ba_match_search::begin(front,mode,group);
    try {
        current=std::make_unique<Current>(ticket,mode,selected,front,controller,deck.get(),appearance,host);current->group=group;lastTicket=ticket;
        if(group){current->partyId=lobby.id;current->leaderTicket=leaderTicket?leaderTicket:ticket;}
        if(ba::flag(L"-public-loadout-edit-smoke")) {
            require(ba::flag(L"-public-queue-smoke") && selected.full,"public loadout edit requires explicit full diagnostic");
            ba::log("PUBLIC LOADOUT original frozen deck: %s",ba_catalog::utf8(ba::call(deck.get(),"ToString")).c_str());
            ba_dedicated_deck::rematchSmokeSelection(front);ba_cosmetics::practiceRematchSmoke(front);
            Root changed(ba_dedicated_deck::selectedProto(front));const auto currentSelection=ba_cosmetics::wireLoadout(changed.get(),ba_cosmetics::currentSelection(front));
            require(currentSelection.deck!=selected.deck && currentSelection.cosmetics!=selected.cosmetics,"public post-intent edit did not change units and cosmetics");
            ba::log("PUBLIC LOADOUT edited menu deck: %s",ba_catalog::utf8(ba::call(changed.get(),"ToString")).c_str());
            ba::log("PUBLIC LOADOUT edited after freeze: originalIntentRetained=1");
        }
        ba_client::requestConnect();
    }
    catch(...) {ba_match_search::release(ticket,"public start failed");current.reset();throw;}
    // Only the retired public attempt's error may be dismissed. A stale notice
    // handle must never hide another producer's current loading/error state.
    ba_match_loading::dismissNotice(errorNotice,"public search restarted");errorNotice=0;
    ba::log("Public search intent: ticket=%llu mode=%d originalSearch=1 deadlineMs=30000 BA_RESURRECTION_PUBLIC_QUEUE_V1",
        static_cast<unsigned long long>(ticket),mode);
}
static bool cancel(Obj front) {
    if(!current || current->front.get()!=front)return false;
    if(!current->joining && ba_match_search::requestCancel(front))current->intent.cancelled=true;
    return true;
}
static bool receive(unsigned char kind,const q::Bytes& bytes) {
    require(ba_community::online,"public event before community welcome");
    if(kind==q::StateKind) {
        const auto value=q::state(bytes);
        if(!current){require(value.ticket<=lastTicket,"unsolicited public state");return false;}
        if(!current->intent.state(ba_community::generation,value))return false;
        if(ba_lan::originalCommandScheduling()) {
            require(ba_original_commands::allowsPublic(value.mode),"command scheduling public state has unsupported mode");
        }
        ba::log("Public authoritative state: ticket=%llu phase=%u mode=%u match=%s elapsedMs=%u",
            static_cast<unsigned long long>(value.ticket),value.phase,value.mode,value.match.c_str(),value.elapsedMs);
        return true;
    }
    require(kind==q::MatchKind || kind==c::MatchLoadout,"unknown public assignment event");
    const auto value=q::assignment(bytes,kind==c::MatchLoadout);
    if(!current){require(value.ticket<=lastTicket,"unsolicited public assignment");return false;}
    if(!current->intent.assignment(ba_community::generation,value))return false;
    require(!ba_lan::welcomed && ba_lan::bootstrap.empty() && ba_lan::dedicatedMatchId.empty(),"public assignment overlaps existing match");
    ba_lan::dedicatedMatchId=value.match;ba_lan::inputWindow=value.inputWindow;ba::dedicatedAssignedSlot=value.slot;
    if(ba_lan::originalCommandScheduling()) {
        const bool arrival=ba_lan::originalCommands.assignPublic(value.match,GetTickCount64(),value.mode,value.count,value.slot,value.humanMask);
        ba::log("Public command scheduling selected: match=%s arrival=%d humans=%u mode=%u",
            value.match.c_str(),arrival?1:0,value.humanMask,value.mode);
    }
    ba_lan::dedicatedDeck.clear();for(auto unit:value.deck)ba_lan::append32(ba_lan::dedicatedDeck,unit);
    ba_lan::welcomed=true;ba_lan::publicMatch=true;
    ba::log("Public match assignment: ticket=%llu match=%s mode=%u count=%u seat=%u humans=%u inputWindow=%u",
        static_cast<unsigned long long>(value.ticket),value.match.c_str(),value.mode,value.count,value.slot,value.humanMask,value.inputWindow);
    return true;
}
static bool acknowledge(Obj,const c::Ack& ack) {
    if((ack.kind<q::Enter || ack.kind>q::Return) && ack.kind!=c::EnterLoadout)return false;
    if(!current)return true;
    auto& s=*current;
    if(ack.request==s.cancelRequest){s.cancelAck=ack.success;s.cancelRejected=!ack.success;}
    else if(ack.request==s.returnRequest){require(ack.success,"public RETURN rejected");s.returnAck=true;}
    else if(ack.request==s.enterRequest && !ack.success){s.lost=true;s.failure=ack.reason;}
    else if(ack.request==s.enterRequest && ack.success) {
        c::Loadout selected;selected.deck=s.intent.deck;selected.full=s.intent.full;selected.cosmetics=s.intent.cosmetics;
        ba_client::queueLoadoutAccepted(selected);
    }
    else if(ack.request==s.readyRequest && !ack.success && s.intent.readySent && !s.intent.retired && !s.intent.cancelled) {
        // WAITING may already have replaced this proposal before its delayed
        // negative ACK. Until the new READY is sent, readySent stays false.
        s.lost=true;s.failure=ack.reason;
    }
    ba::log("Public ACK: ticket=%llu kind=%u request=%u success=%d reason=%s",
        static_cast<unsigned long long>(s.intent.ticket),ack.kind,ack.request,ack.success?1:0,ack.reason.c_str());
    return true;
}
static bool aborted(const c::Aborted& message) {
    for(const auto& match:oldMatches)if(match==message.match){ba_community::abortPending=false;return true;}
    if(!current || current->intent.match!=message.match)return false;
    if(ba_lan::matchEnded){ba_community::abortPending=false;return true;}
    current->aborting=true;current->failure=message.reason;return true;
}
static Obj validateBootstrap(Obj front) {
    const auto& s=current->intent;const auto& seat=s.seat;
    Root encoded(ba_lan::byteString(ba_lan::bootstrap)),data(ba_lan_bootstrap::decodeGameDataLan(encoded.get()));
    Obj config=ba_lan_bootstrap::required(ba::get<Obj>(data.get(),"gameConfig_"),"public GameConfig missing");
    require(ba::get<int>(config,"gameMode_")==static_cast<int>(s.mode),"public bootstrap mode differs from assignment");
    Obj armies=ba::get<Obj>(config,"armies_");require(ba_local::count(armies)==seat.count,"public bootstrap participant count differs");
    Root local(ba_lan_bootstrap::validateRoster(armies,seat.count,seat.slot,seat.humanMask,s.deck));
    if(s.full) {
        ba_cosmetics::validateHumanDeck(ba::get<Obj>(ba_lan_bootstrap::at(armies,seat.slot),"deck_"),current->appearance);
        require(ba::get<uint32_t>(ba_lan_bootstrap::at(armies,seat.slot),"portraitId_")==current->appearance.portrait &&
                ba::get<uint32_t>(ba_lan_bootstrap::at(armies,seat.slot),"bannerId_")==current->appearance.banner,"public bootstrap cosmetic roles differ");
    }
    ba_remote_profiles::freeze(front,config,s.match,s.mode);
    return local.get();
}
static void normalizeJoin(Obj action) {
    require(current && current->joining && current->intent.assigned,"public JoinArmy without owned assignment");
    ba_cosmetics::applyFrozenJoin(action,current->deckSnapshot.get(),current->appearance);
}
static void begin(Obj front) {
    auto& s=*current;
    if(s.joining || !s.intent.assigned || ba_lan::bootstrap.empty() || s.aborting || s.intent.cancelled)return;
    require(s.intent.committed && s.intent.match==ba_lan::dedicatedMatchId && ba_client::nativeIdle(front),"public begin ownership");
    Root local(validateBootstrap(front));
    if(!s.found){require(ba_match_search::found(s.intent.ticket),"public accepted after Cancel");s.found=true;}
    ba_party_friends::releasePage();
    ba_client::acquireRemote(front,s.intent.match);s.joining=true;
    ba::set<Obj>(front,"_playerGameHandle",local.get());
    ba::set<Obj>(front,"_currentPlayerName",ba::get<Obj>(ba::get<Obj>(local.get(),"playerHandleWithName_"),"playerName_"));
    Obj profile=ba::get<Obj>(ba::get<Obj>(front,"_accountService"),"<ProfileCache>k__BackingField");
    ba::set<uint64_t>(profile,"steamId_",static_cast<uint64_t>(s.intent.seat.slot+1));
    ba_dedicated_session::joined=true;++ba_dedicated_session::startedSessions;
    Root encoded(ba_lan::byteString(ba_lan::bootstrap));ba_bootstrap::beginJoined(front,encoded.get(),local.get(),true);
    ba::log("Public native match joined: ticket=%llu match=%s mode=%u participants=%u seat=%u remoteWorld=1",
        static_cast<unsigned long long>(s.intent.ticket),s.intent.match.c_str(),s.intent.mode,s.intent.seat.count,s.intent.seat.slot);
}
static void returnFromMatch(Obj front,Obj server) {
    auto& s=*current;require(s.intent.phase==q::Results && !s.returnRequest,"public return before authoritative results");
    ba_match_search::release(s.intent.ticket,"public match returned");
    ba_dedicated_session::resetAtMenu(front,server,!s.aborting,true);s.joining=false;s.returning=true;
    ba_community::abortPending=false;ba_community_native::restoreIdentity(front);
    s.returnRequest=ba_community::send(q::returned(ba_community::nextRequest(),s.intent.ticket,s.intent.match));
    ba::log("Public native return: ticket=%llu match=%s aborted=%d nativeIdle=1",
        static_cast<unsigned long long>(s.intent.ticket),s.intent.match.c_str(),s.aborting?1:0);
}
static void smokeCancel(Obj) {
    if(!ba::flag(L"-public-queue-smoke") || !current || smokeStarted!=1 || smokeCancelled)return;
    const auto point=ba::argument(L"-public-queue-smoke-cancel=","");if(point.empty())return;
    const auto& intent=current->intent;
    const bool reached=(point=="before-enter" && !intent.entered) ||
        (point=="waiting" && intent.phase==q::Waiting && GetTickCount64()-intent.started>=3000) ||
        (point=="offered" && intent.phase==q::Offered && !intent.readySent) ||
        (point=="after-ready" && intent.readySent && !intent.committed);
    if(!reached)return;
    ba_match_search::clickCancel(intent.ticket);smokeCancelled=true;
    require(current->intent.cancelled,"native public Cancel did not reach its intent");
    ba::log("PUBLIC QUEUE SMOKE cancellation: ticket=%llu point=%s noWorld=%d",
        static_cast<unsigned long long>(intent.ticket),point.c_str(),ba_client::worldOwner==ba_client::Owner::None?1:0);
}
static void update(Obj front) {
    if((!current || !current->joining) && ba::unified() && ba_dedicated_session::inMenu() && !ba::flag(L"-play-offline"))ba_party_friends::update(front);
    auto& search=ba_community_native::pendingSearch;
    if(search.ticket) {
        const auto request=search;search={};
        if(!current && request.party==ba_community_native::authority.id && ba_client::nativeIdle(front) &&
           ba_dedicated_session::inMenu() && ba_dedicated_deck::canReady(front) &&
           ba_rating::load() && ba_ai_ladder::playRoute(ba_rating::profile,request.mode)!=ba_ai_ladder::PlayRoute::TeamLocked)
            {start(front,nullptr,request.mode,request.ticket);
             if(current)ba::log("Party member joined leader search: mode=%u",request.mode);}
    }
    if(!current)return;
    try {
        auto& s=*current;auto& intent=s.intent;
        require(s.front.get()==front,"public attempt belongs to another front");
        ba_remote_profiles::update(front);
        const auto now=GetTickCount64();Obj server=ba::read<Obj>(front,0xd8);
        if(s.lost) {
            if(s.solo.pending()) {
                const auto disposition=s.solo.observe(intent,s.joining);
                if(disposition==ba_solo_ai::Action::StartLocal){fallback(front);return;}
                if(disposition!=ba_solo_ai::Action::Online) {
                    finishMenu(front,"solo AI cancellation lost before safe retirement",true,true);return;
                }
            }
            // A valid result and native Continue already finished this match.
            // Losing only its final control ACK must not report a start failure.
            if(s.returning && !s.aborting){finishMenu(front,"connection lost after return",true);return;}
            if(s.joining) {
                if(!ba_client::nativeIdle(front) || !ba_dedicated_session::inMenu() || ba_client::remoteWorld())return;
                s.joining=false;finishMenu(front,"connection lost after match acceptance",true,true);return;
            }
            if(!s.group && intent.mayFallback() && ba_original_commands::allowsLocalFallback(ba_lan::originalCommandScheduling(),soloAiHost()==ba_solo_ai::Host::Server)){fallback(front);return;}
            finishMenu(front,"connection lost after READY",true,!intent.cancelled);return;
        }
        if(s.returnRequest) {
            if(intent.retired && s.returnAck){++completed;ba::log("PUBLIC QUEUE completed return: match=%s completed=%u seatReleased=1",intent.match.c_str(),completed);finishMenu(front,"returned",false,s.aborting);}
            return;
        }
        smokeCancel(front);
        if(intent.cancelled && !s.joining) {
            ba_match_search::release(intent.ticket,"cancel requested");
            if(!intent.entered){finishMenu(front,"cancelled before ENTER",true);return;}
            if((intent.retired && s.cancelAck) || s.cancelRejected){finishMenu(front,"cancelled",s.cancelRejected);return;}
            if(!s.cancelRequest)s.cancelRequest=ba_community::send(q::cancel(ba_community::nextRequest(),intent.ticket));
            return;
        }
        const auto solo=s.solo.observe(intent,s.joining);
        if(solo==ba_solo_ai::Action::CancelOffer) {
            require(!s.cancelRequest && !intent.readySent,"solo AI cancellation after READY");
            s.failure="solo AI runs locally";
            s.cancelRequest=ba_community::send(q::cancel(ba_community::nextRequest(),intent.ticket));
            ba::log("Solo AI offer retirement requested: ticket=%llu mode=%u beforeReady=1 reason=solo_ai_offer",
                static_cast<unsigned long long>(intent.ticket),intent.mode);return;
        }
        if(solo==ba_solo_ai::Action::AwaitRetirement) {
            if(s.cancelRejected || now-intent.started>=35000)
                finishMenu(front,"solo AI offer retirement unavailable",true,true);
            return;
        }
        if(solo==ba_solo_ai::Action::StartLocal) {
            require(intent.retired && intent.mayFallback() && !intent.readySent && !intent.committed && !intent.assigned,
                "solo AI transfer before safe authoritative retirement");
            ba::log("Solo AI offer retired: ticket=%llu mode=%u localFallback=1 readySent=0",
                static_cast<unsigned long long>(intent.ticket),intent.mode);
            fallback(front);return;
        }
        if(solo==ba_solo_ai::Action::RetireOnly) {
            finishMenu(front,"solo AI proposal changed during cancellation",false,true);return;
        }
        if(intent.retired) {
            const bool teammateCancelled=s.group && !intent.readySent && !intent.committed &&
                (intent.reason=="search cancelled" || intent.reason=="player cancelled search");
            finishMenu(front,teammateCancelled?"teammate cancelled search":"server retired public ticket",false,!teammateCancelled);
            return;
        }
        if(s.aborting || (intent.phase==q::Results && !ba_lan::matchEnded)) {
            s.aborting=true;ba_lan::running=false;ba_lan::frames.clear();ba_local::ready.store(false);
            if(intent.phase!=q::Results)return; // Wait for authoritative abort identity/state.
            if(s.joining && !s.cleanup) {
                Obj sim=ba::read<Obj>(server,0x140);
                if(!ba::read<bool>(server,0xd8) && ba::read<bool>(sim,0x1a0) && ba::read<uint64_t>(sim,0x1a8)) {
                    s.cleanup=true;ba_bootstrap::awaitingWorld=false;int reason=1;bool stay=false;void* args[]={&reason,&stay};
                    ba::call(server,"CleanupGameState",2,args);
                }
            }
            if(ba_client::nativeIdle(front) && ba_dedicated_session::inMenu())returnFromMatch(front,server);
            return;
        }
        if(s.joining) {
            if(ba_lan::worldReady && ba_lan::running && ba_dedicated::loadingInGame())ba_match_search::release(intent.ticket,"public native world ready");
            if(ba_dedicated_session::sawWorld && ba_client::nativeIdle(front) && ba_dedicated_session::inMenu() && ba_dedicated_results::delivered)
                returnFromMatch(front,server);
            return;
        }
        // Only before beginJoined takes native ownership. Disconnect on
        // expiry so a delayed assignment cannot attach to a later attempt.
        if(intent.preparationExpired(now)) {
            s.failure="preparation deadline";
            finishMenu(front,"preparation deadline",true,true);
            return;
        }
        if(intent.committed) {
            if(!s.found){require(ba_match_search::found(intent.ticket),"public commit after local cancellation");s.found=true;}
            begin(front);return;
        }
        if(!intent.entered && ba_community::online && ba_community_native::installed && ba_client::deckReady()) {
            intent.enter(ba_community::generation);
            c::Loadout selected;selected.deck=intent.deck;selected.full=intent.full;selected.cosmetics=intent.cosmetics;
            const auto request=ba_community::nextRequest();
            auto packet=intent.full?q::enterLoadout(request,intent.ticket,intent.mode,intent.remaining(now),selected):
                q::enter(request,intent.ticket,intent.mode,intent.remaining(now),intent.deck);
            if(s.group)q::bindParty(packet,s.partyId,s.leaderTicket);
            s.enterRequest=ba_community::send(packet);
        }
        if(intent.phase==q::Offered && !intent.readySent) {
            intent.ready(now);s.readyRequest=ba_community::send(q::ready(ba_community::nextRequest(),intent.ticket,intent.match));
            ba::log("Public READY sent: ticket=%llu proposal=%s automaticFallbackLocked=1",static_cast<unsigned long long>(intent.ticket),intent.match.c_str());
            smokeCancel(front);
        }
        if(now-intent.started>=35000 && intent.mayFallback()) {
            s.failure="server queue deadline response unavailable";
            if(!s.group && ba_original_commands::allowsLocalFallback(ba_lan::originalCommandScheduling(),soloAiHost()==ba_solo_ai::Host::Server))fallback(front);
            else finishMenu(front,s.failure.c_str(),true,true);
        }
    } catch(const std::exception& error) {
        ba::log("Public client failure: %s",error.what());
        if(current && current->joining){ba_lan::fail("public match",error);return;}
        if(current){current->lost=true;current->failure=error.what();current->intent.cancelled=true;}
    }
}
static bool smokeGate(bool practice) {
    const auto key=ba::argument(L"-public-queue-smoke-gate=");
    const bool sequence=ba_dedicated_session::publicSequenceSmoke();
    require(!sequence || (!practice && smokeStarted<4),"public sequence gate outside its four stages");
    const bool retry=smokeStarted==1 && ba::flag(L"-public-queue-smoke-retry-gate");
    if(practice)require(ba::flag(L"-practice-ai-smoke") && ba::flag(L"-public-practice-transition-smoke"),
        "public practice gate requires explicit local transition diagnostics");
    if(retry)require(!key.empty() && ba::flag(L"-public-queue-smoke-retry"),"public retry gate requires a keyed retry probe");
    if(key.empty())return true;
    require(key.size()==32 && std::all_of(key.begin(),key.end(),[](char c){return (c>='0' && c<='9') || (c>='a' && c<='f');}),
        "public diagnostic gate must be a32-digit lowercase hex identifier");
    static bool releases[7]={};static ULONGLONG beginnings[7]={};
    const size_t stage=sequence?3+smokeStarted:practice?2:retry?1:0;
    bool& released=releases[stage];ULONGLONG& began=beginnings[stage];
    if(released)return true;
    if(!began){began=GetTickCount64();
        if(sequence)ba::log("PUBLIC MODE SEQUENCE waiting for gate: key=%s stage=%u idleMenu=1",key.c_str(),smokeStarted+1);
        else ba::log(practice?"PUBLIC QUEUE SMOKE waiting for practice gate: key=%s idleMenu=1":retry?"PUBLIC QUEUE SMOKE waiting for retry gate: key=%s idleMenu=1":
            "PUBLIC QUEUE SMOKE waiting for shared gate: key=%s idleMenu=1",key.c_str());}
    const ULONGLONG limit=(stage==1 && ba::flag(L"-public-practice-transition-smoke")) ||
        ba::flag(L"-public-wait-tutorial-smoke")?900000:180000;
    require(GetTickCount64()-began<limit,"public diagnostic start gate timed out");
    wchar_t module[32768];const DWORD length=GetModuleFileNameW(ba::module,module,32768);
    require(length && length<32768,"public diagnostic installation path unavailable");
    wchar_t* slash=wcsrchr(module,L'\\');require(slash!=nullptr,"public diagnostic installation path invalid");*(slash+1)=0;
    const std::wstring suffix=sequence?L"-sequence-"+std::to_wstring(smokeStarted+1)+L".ready":practice?L"-practice.ready":retry?L"-retry.ready":L".ready";
    const std::wstring path=std::wstring(module)+L"investigation\\runtime\\public-queue-"+std::wstring(key.begin(),key.end())+suffix;
    const DWORD attributes=GetFileAttributesW(path.c_str());
    if(attributes==INVALID_FILE_ATTRIBUTES) {
        const DWORD error=GetLastError();require(error==ERROR_FILE_NOT_FOUND || error==ERROR_PATH_NOT_FOUND,"public diagnostic gate unreadable");return false;
    }
    require(!(attributes&(FILE_ATTRIBUTE_DIRECTORY|FILE_ATTRIBUTE_REPARSE_POINT)),"public diagnostic gate must be an ordinary file");
    released=true;
    if(sequence)ba::log("PUBLIC MODE SEQUENCE gate released: key=%s stage=%u",key.c_str(),smokeStarted+1);
    else ba::log(practice?"PUBLIC QUEUE SMOKE practice gate released: key=%s":retry?"PUBLIC QUEUE SMOKE retry gate released: key=%s":
        "PUBLIC QUEUE SMOKE shared gate released: key=%s",key.c_str());return true;
}
// Exercise only the active, bound status panel in the two-client party test.
// The same prefab handles invitations, leader Play and guest Leave.
static void smokePartyPanel(Obj panel,bool leader) {
    namespace ui=ba_practice_settings_ui;
    require(ui::active(panel) && ba::get<int>(panel,"_matchmakingStatus")== (leader?3:4),
        "party panel role or visibility differs");
    Root go(ui::gameObject(panel)),type(ui::reflectedType("Doozy.Runtime.UIManager.Components","UIButton"));
    Root list(ba::native<Obj(*)(Obj,Obj,bool,Obj)>(0x5089c40)(go.get(),type.get(),true,nullptr));
    Obj play=nullptr,leave=nullptr,cancel=nullptr;
    for(size_t j=0;j<ui::arrayCount(list.get(),256);++j) {
        Obj button=ui::arrayItem(list.get(),j);
        const auto name=ui::objectName(button);
        if(name=="AcceptButton"){require(!play,"duplicate party Play");play=button;}
        if(name=="DeclineButton"){require(!leave,"duplicate party Leave");leave=button;}
        if(name=="CancelButton"){require(!cancel,"duplicate party Cancel");cancel=button;}
    }
    require(play && cancel && !ui::active(cancel) && ui::selectable(leave) &&
        ui::active(play)==leader && ui::selectable(play)==leader,"party panel control state differs");
    Root button(leader?play:leave);
    Root graphicType(ui::reflectedType("UnityEngine.UI","Graphic"));
    bool inactive=false;void* find[]={graphicType.get(),&inactive};
    Root face(ba::call(button.get(),"GetComponentInChildren",2,find));
    require(face.get(),"party panel button graphic missing");
    // Verify the guest can reach Leave without disbanding the test party.
    ba_practice_maps::smokeClick(button.get(),leader,nullptr,face.get(),true);
    ba::log("PUBLIC PARTY SMOKE panel role=%s play=%d leave=1 cancel=0 pointer=%s",
        leader?"leader":"guest",leader,leader?"Play":"Leave");
}
static void smoke(Obj front) {
    if(ba_custom_transition::enabled() && !ba_custom_transition::allowPublic())return;
    const bool late=ba::flag(L"-public-late-assignment-smoke");
    if(late) {
        require(ba_dedicated_session::returnRetrySmoke() && ba::flag(L"-practice-ai-smoke") && ba::flag(L"-public-ai-smoke"),
            "late assignment requires an owned remote/local/remote diagnostic");
        static uint32_t practiceProfile=ba_practice_settings::selection();
        require(ba_practice_settings::selection()==practiceProfile,"public transition changed saved practice preference");
        static bool logged=false;
        if(!logged){logged=true;ba::log("PUBLIC LATE ASSIGNMENT SMOKE maxIntents=3 practiceProfile=%u BA_RESURRECTION_LATE_ASSIGNMENT_V2",practiceProfile);}
    }
    const bool sequence=ba_dedicated_session::publicSequenceSmoke();
    const unsigned attempts=ba::flag(L"-public-startup-retry-smoke")?8:sequence?4:late?3:ba::flag(L"-public-queue-smoke-retry")?2:1;
    if(!ba::flag(L"-public-queue-smoke") || !ba::flag(L"-public-queue-experimental") || active() || ba_practice::active() || smokeStarted>=attempts ||
        GetTickCount64()<smokeRetryAt || !ba_dedicated_session::inMenu() || !ba_client::nativeIdle(front))return;
    if(ba::flag(L"-public-tutorial-first-smoke") && !ba_settings_status_smoke::returned)return;
    if(!smokeGate())return;
    static bool latePreferenceLogged=false;
    if(late && smokeStarted==2 && !latePreferenceLogged) {
        latePreferenceLogged=true;
        ba::log("PUBLIC LATE ASSIGNMENT SMOKE preference preserved before intent3: profile=%u",ba_practice_settings::selection());
    }
    static bool edited=false;
    if(ba::flag(L"-public-queue-smoke-edit-deck") && !edited) {
        require(ba::flag(L"-dedicated-rematch-smoke"),"public diagnostic deck edit requires explicit native edit support");
        ba_dedicated_deck::rematchSmokeSelection(front);edited=true;return;
    }
    const int mode=sequence?std::array<int,4>{1,2,5,1}[smokeStarted]:std::stoi(ba::argument(L"-public-queue-smoke-mode=","1"));
    if(ba::flag(L"-public-party-leader-smoke") || ba::flag(L"-public-party-member-smoke")) {
        namespace native=ba_community_native;
        if(!native::installed){ba_client::requestConnect();return;}
        static bool sent=false,acted=false,formed=false;
        static unsigned round=0;
        static ULONGLONG retryAfter=0;
        const bool leader=ba::flag(L"-public-party-leader-smoke");
        if(GetTickCount64()<retryAfter)return;
        if(round<2 && ba_community_invites::finished.size()>round && ba_community_invites::operations.empty()){
            const auto& final=ba_community_invites::finished[round];
            require(final.group() && final.status==(round==0?2:3),"party invitation terminal mismatch");
            require(!ba::get<Obj>(front,"_party") && !ba::call(front,"get_FirstPartyInvite"),"party invitation stale native state");
            ba::log("PUBLIC PARTY SMOKE invitation retired round=%u",round);
            ++round;sent=false;acted=false;retryAfter=GetTickCount64()+600;return;
        }
        if(round==2 && formed && native::authority.phase==c::None && native::requests.empty()){
            require(!ba::get<Obj>(front,"_party") && native::installedLobby.empty(),"party disband stale native state");
            ba::log("PUBLIC PARTY SMOKE disbanded");
            ++round;sent=false;acted=false;retryAfter=GetTickCount64()+600;return;
        }
        if(leader && sent && round==1 && !acted && ba::get<Obj>(front,"_party")){
            Root panel(ba_community_popup::ready());if(!panel.get() || ba_community_popup::owned->paint)return;
            acted=true;ba::native<void(*)(Obj,Obj)>(0x3d24910)(panel.get(),nullptr);
            ba::log("PUBLIC PARTY SMOKE cancel invite");return;
        }
        if(!sent && ba::flag(L"-public-party-leader-smoke")) {
            const bool paged=ba::flag(L"-public-party-pages-smoke");
            if(native::directory.players.size()!=(paged?35u:2u) || !ba_lan::customCoopAvailable || !ba_client::deckReady())return;
            // Allow the guest's diagnostic menu edit and resulting save to complete.
            static ULONGLONG settled=0;static uint64_t revision=0;
            if(revision!=native::directory.revision){revision=native::directory.revision;settled=GetTickCount64()+1000;}
            if(GetTickCount64()<settled)return;
            for(const auto& player:native::directory.players)if(player.profile!=ba_community::welcome.profile && player.invitable &&
                (!paged || player.profile==ba::argument(L"-public-party-test-guest=",""))) {
                namespace ui=ba_practice_settings_ui;
                static ULONGLONG clicked=0;
                if(!clicked){
                    Root menu(ba::get<Obj>(ba::owner,"<UIMenuController>k__BackingField")),main(ba::get<Obj>(menu.get(),"_mainMenu"));
                    if(!main.get() || !ui::active(main.get()))return;
                    Root go(ui::gameObject(main.get())),type(ui::reflectedType("Doozy.Runtime.UIManager.Components","UIButton"));
                    Root list(ba::native<Obj(*)(Obj,Obj,bool,Obj)>(0x5089c40)(go.get(),type.get(),true,nullptr));
                    for(size_t j=0;j<ui::arrayCount(list.get(),1024);++j){
                        Obj button=ui::arrayItem(list.get(),j);
                        Root id(ba::get<Obj>(button,"Id"));if(!id.get())continue;
                        auto label=ba_catalog::utf8(ba::get<Obj>(id.get(),"Name"));
                        if(label=="FriendsListScreen" && ui::selectable(button)){
                            ui::checkButton(button,"FriendsListScreen");
                            Root bg(ui::findChild(button,"Background"));
                            Root face(ui::component(bg.get()?bg.get():button,"UnityEngine.UI","Graphic"));
                            require(face.get(),"Friends graphic missing");
                            ba_practice_maps::smokeClick(button,true,nullptr,face.get(),true);
                            ba::log("PUBLIC PARTY SMOKE original Friends button Click");clicked=GetTickCount64()+600;return;
                        }
                    }
                    return;
                }
                if(GetTickCount64()<clicked)return;
                auto& rows=ba_party_friends::owned;
                if(rows.empty())return;
                auto found=std::find_if(rows.begin(),rows.end(),[&](const auto& e){return e->profile==player.profile;});
                if(found==rows.end() && paged){
                    Root view(ba_party_friends::screen());if(!view.get())return;
                    Root pager(ba::get<Obj>(view.get(),"_pagerVM"));
                    if(!pager.get() || ui::integer(ba::call(pager.get(),"get_PageCount"))!=2)return;
                    if(ui::integer(ba::call(pager.get(),"get_CurrentPage"))==1){
                        int page=2;void* args[]={&page};ba::call(pager.get(),"set_CurrentPage",1,args);
                        ba::log("PUBLIC PARTY SMOKE moved to page 2");
                        clicked=GetTickCount64()+500;
                    }
                    return;
                }
                if(found==rows.end())return;
                auto& entry=**found;
                Obj row=entry.row.get();
                if(!ui::active(row) || entry.profile!=player.profile || !ba::read<bool>(row,mode==2?0x98:0x99))return;
                require(ba::read<bool>(row,0x69) && ba::call(row,"get_Model")==entry.model.get(),"Friends invite handle mismatch");
                sent=true;
                ba::native<void(*)(Obj,Obj)>(mode==2?0x3d01d20:0x3d02170)(row,nullptr);
                ba::log("PUBLIC PARTY SMOKE Friends row invite mode=%d",mode);return;
            }
        }else if(!sent) {
            Root panel(ba_community_popup::ready());if(!panel.get() || ba_community_popup::owned->paint)return;
            Root received(ba::call(front,"get_FirstPartyInvite"));
            auto* invite=ba_community_invites::incomingFor(received.get());
            if(!invite || !invite->value.group())return;
            if(round==1)return;
            sent=true;
            if(round==0){
                ba::native<void(*)(Obj,Obj)>(0x3d24910)(panel.get(),nullptr);
                ba::log("PUBLIC PARTY SMOKE declined");return;
            }
            ba::native<void(*)(Obj,Obj)>(0x3d24700)(panel.get(),nullptr);
            ba::log("PUBLIC PARTY SMOKE accepted native invite");return;
        }
        if(native::authority.mode!=c::Party || native::installedLobby!=native::authority.id || !ba_community_invites::operations.empty())return;
        Root party(ba::get<Obj>(front,"_party"));
        require(party.get() && ba::get<int>(party.get(),"PartyType")==1 &&
            ba_local::count(ba::get<Obj>(party.get(),"Members"))==2,"party membership mismatch");
        if(round==2){
            formed=true;
            if(leader && !acted){
                Root panel(ba_community_popup::ready());if(!panel.get() || ba_community_popup::owned->paint)return;
                static ULONGLONG until=GetTickCount64()+600;if(GetTickCount64()<until)return;
                acted=true;ba::native<void(*)(Obj,Obj)>(0x3d24910)(panel.get(),nullptr);
                ba::log("PUBLIC PARTY SMOKE disband requested");
            }
            return;
        }
        Root panel(ba_community_popup::ready());
        if(!panel.get() || ba_community_popup::owned->paint)return;
        // Let native bindings settle and the guest inspect its idle panel
        // before the leader starts matchmaking.
        static ULONGLONG inspectAfter=GetTickCount64()+(leader?1200:500);
        if(GetTickCount64()<inspectAfter)return;
        static bool seen=false;
        if(!seen){
            require(ba::get<bool>(party.get(),"IsCreator")==leader,"public party host/guest mismatch");
            Root menu(ba::get<Obj>(ba::owner,"<UIMenuController>k__BackingField")),main(ba::get<Obj>(menu.get(),"_mainMenu"));
            require(main.get(),"party menu missing");
            int guestLocks=0;
            for(const char* name:{"_1v1Button","_2v2Button","_2vAIButton","_playButton"}){
                Root button(ba::get<Obj>(main.get(),name));
                if(!button.get() || !ba::get<bool>(button.get(),"_isInitialized"))continue;
                if(leader || !ba_practice_settings_ui::active(button.get()))continue;
                require(!ba_practice::boolean(ba::call(button.get(),"get_Interactable")) &&
                    ba_practice::boolean(ba::call(button.get(),"get_IsLocked")),"guest matchmaking button unlocked");
                ++guestLocks;
            }
            if(!leader){
                require(guestLocks>0,"guest matchmaking controls missing");
                ba::log("PUBLIC PARTY SMOKE guest matchmaking buttons locked=%d",guestLocks);
            }
            seen=true;ba::log("PUBLIC PARTY SMOKE two members ready");
        }
        smokePartyPanel(panel.get(),leader);
        if(leader) {
            require(active(),"native party Play did not enter public search");
            ba::log("PUBLIC PARTY SMOKE leader panel Play");
        }
        ++smokeStarted;return;
    }
    Root type(ba_tables::reflectedType("MatchmakingButtonVM","Uncapped.UI"));void* args[]={type.get()};
    Root buttons(ba::invoke(ba::find_class("UnityEngine","Resources"),nullptr,"FindObjectsOfTypeAll",1,args));
    if(!buttons.get())return;const auto count=ba::api<uintptr_t(*)(Obj)>("il2cpp_array_length")(buttons.get());require(count<=1024,"public smoke button capacity");
    for(size_t i=0;i<count;++i) {
        Obj button=ba::read<Obj>(buttons.get(),0x20+i*sizeof(Obj));
        if(!button || !ba::get<bool>(button,"_isInitialized") || !ba::native<bool(*)(Obj,Obj)>(0x5084710)(button,nullptr))continue;
        Root go(ba::native<Obj(*)(Obj,Obj)>(0x6ec1a0)(button,nullptr));
        if(!go.get() || !ba::native<bool(*)(Obj,Obj)>(0x508a650)(go.get(),nullptr))continue;
        Root model(ba::call(button,"get_Model"));if(!model.get() || ba::get<int>(model.get(),"<GameMode>k__BackingField")!=mode)continue;
        if(ba::get<bool>(button,"_isMatching") || ba::get<int>(button,"_lockedReason")!=0)continue;
        Root enabled(ba::call(button,"get_Interactable"));if(!ba_practice::boolean(enabled.get()))continue;
        ++smokeStarted;ba::native<void(*)(Obj,Obj)>(0x3d23220)(button,nullptr);
        require(active(),"original public button did not enter server queue");ba_match_search::observeButton(button);
        if(ba::flag(L"-public-queue-smoke-practice-overlap")) {
            const auto ticket=current->intent.ticket,connection=ba_community::generation;
            ba_practice::start(front,current->controller.get());
            require(current && current->intent.ticket==ticket && !ba_practice::active() &&
                ba_match_search::owns(ticket) && ba_community::generation==connection &&
                ba_client::worldOwner==ba_client::Owner::None,"Try Deck preempted pending public search");
            ba::log("PUBLIC QUEUE SMOKE practice overlap rejected: ticket=%llu searchAndConnectionRetained=1",
                static_cast<unsigned long long>(ticket));
        }
        ba::log("PUBLIC QUEUE SMOKE original OnMapSelected: mode=%d visible=1 automatedCallback=1",mode);return;
    }
}
}
