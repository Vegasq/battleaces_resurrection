#pragma once
#include "native_quit_gate.hpp"
namespace ba_client { static bool nativeIdle(ba::Obj front); } // Defined later in client_lifecycle.cpp.
// Native Start/Ready requests are not wire transactions: callbacks carry only
// Error and may synchronously enqueue another request. Retain exact ownership.
namespace ba_community_match {
using ba::Obj;using ba_local::Root;
namespace wire=ba_community_wire;
namespace native=ba_community_native;
struct Operation {
    Root message,manager;std::string lobby;uint32_t epoch=0,request=0;
    ba_match_loading::Ticket loadingTicket=0;
    unsigned kind=0,wireKind=0;bool valid=true,cancelled=false;
    bool selectionValid=false;
    uint64_t editRevision=0;
    int choice=-1;
    std::string target;
    wire::Loadout selection;
    ba_cosmetics::FrozenLoadout appearance;
    std::unique_ptr<Root> deckSnapshot;
    Operation(Obj value,Obj owner):message(value),manager(owner){}
};
static auto& operations=*new std::deque<std::unique_ptr<Operation>>();
static std::string acceptedLobby,activeLobby,activeMatch;
static std::unique_ptr<Root> acceptedDeck;
static ba_cosmetics::FrozenLoadout acceptedAppearance;
static wire::Loadout acceptedSelection;
static uint32_t startEpoch=0,readyEpoch=0,activeEpoch=0,returnRequest=0;
static std::string sentReadyLobby;
static uint32_t sentReadyEpoch=0,probeReadyEpoch=0;
static bool awaitingReturn=false,returnAccepted=false,capturing=false,captured=false;
struct AbortRecovery {
    std::string lobby,match,reason;uint32_t epoch=0;
    bool confirmed=false,failedSignal=false,cleanup=false;
    ULONGLONG began=0,lastLog=0;
};
static std::unique_ptr<AbortRecovery> abortRecovery;
static auto& returnedMatches=*new std::deque<std::string>();
static bool returnWasCompleted=false;
static unsigned recoveredAborts=0;
static Obj expectedConnection=nullptr;
static unsigned probeStage=0,probeMatches=0,probeAborts=0;
static ULONGLONG probeAt=0;
static std::unique_ptr<Root> probeButton;
struct LoadingAttempt {
    ba_match_loading::Ticket ticket=0;
    std::string lobby;uint32_t epoch=0;unsigned kind=0;
    bool pending=false,accepted=false,seenStarting=false,cancelRequested=false;
};
static LoadingAttempt loading;
static bool loadingOwns(const Operation& op) {
    return loading.pending && op.loadingTicket && op.loadingTicket==loading.ticket &&
        op.lobby==loading.lobby && op.epoch==loading.epoch;
}
static void loadingCancel(const char* reason) {
    ba_match_loading::cancel(loading.ticket,reason);loading.pending=false;
}
static void loadingError(const char* message) {
    ba_match_loading::error(loading.ticket,message);loading.pending=false;
}
static void loadingFailure() {loadingError("Connection lost while starting the match.");}
static void loadingQueued(Operation& op) {
    if(!op.valid)return;
    const auto& lobby=native::authority;
    const bool same=loading.lobby==op.lobby && loading.epoch==op.epoch;
    const bool readySent=op.kind==16 && sentReadyLobby==op.lobby && sentReadyEpoch==op.epoch;
    if(same && (loading.pending || loading.accepted || readySent)) {
        op.loadingTicket=loading.ticket;return;
    }
    // Enqueue precedes the native manager's pending-pointer assignment. Do not
    // call back here; qualify the click/automatic Ready against current authority.
    if(op.lobby.empty() || awaitingReturn || !activeMatch.empty() || abortRecovery || readySent)return;
    const bool valid=op.kind==15?(lobby.phase==wire::Open && lobby.host==ba_community::welcome.profile &&
        lobby.filled() && op.epoch==lobby.epoch+1):
        (lobby.phase==wire::Starting && lobby.host!=ba_community::welcome.profile && op.epoch==lobby.epoch);
    if(!valid)return;
    loading=LoadingAttempt{};loading.lobby=op.lobby;loading.epoch=op.epoch;loading.kind=op.kind;loading.pending=true;
    loading.ticket=ba_match_loading::begin(ba_match_loading::Source::Custom,
        "custom:"+op.lobby+":"+std::to_string(op.epoch),ba_match_loading::Stage::Preparing);
    op.loadingTicket=loading.ticket;
}
static void loadingUpdate() {
    if(!loading.pending)return;
    const auto& lobby=native::authority;
    if(lobby.phase==wire::None || lobby.id!=loading.lobby) {loadingCancel("left custom lobby");return;}
    if(lobby.epoch>loading.epoch || (lobby.epoch==loading.epoch && lobby.phase==wire::Open && loading.seenStarting)) {
        if(loading.cancelRequested && lobby.phase==wire::Open && lobby.reason=="player cancelled start")
            loadingCancel("native Ready cancelled after deck change");
        else loadingError("Match start was cancelled. Please try again.");
        return;
    }
    // Initial Open at epoch-1 is the host's legitimate deck/Start preparation.
    if(lobby.epoch!=loading.epoch)return;
    if(lobby.phase==wire::Starting) {
        loading.seenStarting=true;
        if(loading.kind==15)loading.accepted=true;
        ba_match_loading::advance(loading.ticket,ba_match_loading::Stage::Waiting);
    } else if(lobby.phase==wire::Loading || lobby.phase==wire::Running) {
        loading.seenStarting=true;loading.accepted=true;
        if(activeLobby==loading.lobby && activeEpoch==loading.epoch && !activeMatch.empty() &&
           activeMatch==ba_lan::dedicatedMatchId && ba_dedicated_session::joined && ba_lan::running &&
           ba_lan::worldReady && ba_dedicated::loadingInGame()) {
            ba::log("Match loading readiness: source=custom ticket=%llu nativeInGame=1 running=1 localReady=1 worldReady=1 lobby=%s epoch=%u match=%s",
                static_cast<unsigned long long>(loading.ticket),loading.lobby.c_str(),loading.epoch,activeMatch.c_str());
            ba_match_loading::success(loading.ticket);loading.pending=false;return;
        }
        ba_match_loading::advance(loading.ticket,!ba_lan::worldReady?ba_match_loading::Stage::Loading:
            !ba_lan::running?ba_match_loading::Stage::Waiting:ba_match_loading::Stage::Starting);
    } else if(lobby.phase==wire::Results)loadingError("The match could not start.");
}
static void reset() {
    loadingCancel("community session reset");loading=LoadingAttempt{};
    operations.clear();acceptedLobby.clear();activeLobby.clear();activeMatch.clear();
    acceptedDeck.reset();acceptedAppearance={};acceptedSelection={};
    startEpoch=readyEpoch=activeEpoch=returnRequest=0;awaitingReturn=returnAccepted=capturing=captured=false;
    sentReadyLobby.clear();sentReadyEpoch=probeReadyEpoch=0;
    expectedConnection=nullptr;probeStage=probeMatches=probeAborts=0;probeAt=0;probeButton.reset();
    abortRecovery.reset();returnedMatches.clear();returnWasCompleted=false;recoveredAborts=0;
}
static wire::Loadout selectedLoadout(Obj front) {
    Root deck(ba_dedicated_deck::selectedProto(front));return ba_cosmetics::wireLoadout(deck.get(),ba_cosmetics::currentSelection(front));
}
static wire::Loadout memberLoadout(const wire::Member& member) {
    wire::Loadout value;value.deck=member.deck;value.full=member.full;value.cosmetics=member.cosmetics;return value;
}
static const wire::Member* member() {
    for(const auto& row:native::authority.members)if(row.profile==ba_community::welcome.profile)return &row;
    return nullptr;
}
static void enqueue(Obj front,Obj message,Obj owner) {
    wire::require(operations.size()<32,"native community start queue capacity");
    auto op=std::make_unique<Operation>(message,owner);op->lobby=native::authority.id;
    Obj actions=ba::get<Obj>(message,"updateActions_");const int count=ba_local::count(actions);
    wire::require(count>0 && count<=32,"native community start action capacity");
    for(int index=0;index<count;++index) {
        void* args[]={&index};Root action(ba::call(actions,"get_Item",1,args));
        const auto kind=static_cast<unsigned>(ba::get<int>(action.get(),"updateActionsCase_"));
        if(!op->kind)op->kind=kind;
        if(count==1 && (kind==10 || kind==11)) {
            op->editRevision=native::authority.revision;
            if(kind==10) {
                Root change(ba::call(action.get(),"get_ChangeMode"));
                op->choice=ba::get<int>(change.get(),"newMode_");
                op->valid=op->choice==1 || op->choice==2 || op->choice==5;
            }else{
                Root change(ba::call(action.get(),"get_UpdateMember"));
                op->choice=ba::get<int>(change.get(),"roleSlot_");
                op->valid=native::authority.mode==2 && op->choice>=0 && op->choice<4 && ba::get<int>(change.get(),"role_")==1;
                if(op->valid){
                    // UpdateLobbyMember holds a PlayerHandleWithName. Only
                    // its nested raw PlayerHandle carries the community alias.
                    Obj named=ba::get<Obj>(change.get(),"playerToChange_");
                    op->valid=named && !strcmp(ba_dedicated_session::className(named),"PlayerHandleWithName");
                    if(op->valid){
                        Obj raw=ba::get<Obj>(named,"playerHandle_");
                        for(const auto& member:native::authority.members){
                            if(raw && ba::get<bool>(raw,"isAliased_") &&
                               ba_community::alias(member.profile)==ba::get<uint64_t>(raw,"steamId_"))
                                op->target=member.profile;
                        }
                        op->valid=!op->target.empty();
                    }
                }
            }
            break;
        }
        op->valid&=(kind==15 || kind==16) && kind==op->kind;
    }
    op->epoch=native::authority.epoch+(op->kind==15 && native::authority.phase==wire::Open?1:0);
    if(op->valid && !op->editRevision) {
        op->selectionValid=ba_dedicated_deck::canReady(front);
        if(op->selectionValid) {
            op->deckSnapshot=std::make_unique<Root>(ba_dedicated_deck::selectedProto(front));
            op->appearance=ba_cosmetics::freezeHuman(front,op->deckSnapshot->get());
            op->selection=ba_cosmetics::wireLoadout(op->deckSnapshot->get(),op->appearance);
        }
    }
    if(!op->editRevision)loadingQueued(*op);
    ba::log("Community native start queued: kind=%u actions=%d epoch=%u native=%p; deferred callback",op->kind,count,op->epoch,message);
    operations.push_back(std::move(op));
}
static bool owned(const Operation& op) {
    return op.manager.get() && ba::get<Obj>(op.manager.get(),"_frontServer")==ba_dedicated_session::observedFront &&
        ba::get<Obj>(op.manager.get(),"_pendingLobbyUpdateRequest")==op.message.get();
}
static void complete(Obj front,std::unique_ptr<Operation> op,bool success,const char* rejection=nullptr) {
    if(!owned(*op)) {
        ba::log("Community native start completion discarded after manager release: kind=%u epoch=%u",op->kind,op->epoch);return;
    }
    wire::require(native::authority.id==op->lobby && native::authority.phase!=wire::None &&
        ba::get<Obj>(front,"_party"),"native community update lost active lobby");
    Root response(ba::make("FrontPb","UpdateLobbyStateResponse")),state(native::notification());
    ba::set<Obj>(response.get(),"currentState_",state.get());
    // Settle this ticket before the native callback: it may enqueue a new
    // attempt, including a valid retry at the same not-yet-accepted epoch.
    if(!success && rejection && loadingOwns(*op) && !loading.accepted)loadingError(rejection);
    ba::native<void(*)(Obj,Obj,int,Obj)>(0x3e485f0)(front,response.get(),success?0:2,nullptr);
    // SendUpdateActions may replace this pointer reentrantly with a NEW request.
    wire::require(!owned(*op),"native start response retained old pending request");
    ba::log("Community native start completed: kind=%u epoch=%u success=%d oldPendingReleased=1 next=%p",
        op->kind,op->epoch,success?1:0,ba::get<Obj>(op->manager.get(),"_pendingLobbyUpdateRequest"));
}
static bool acknowledge(Obj front,const wire::Ack& ack) {
    if((ack.kind==wire::SetMode || ack.kind==wire::SetBot) &&
        std::none_of(operations.begin(),operations.end(),[&](const auto& op){return op->request==ack.request;})) {
        ba_team_modes::acknowledged(ack);
        ba::log("Custom team settings response: kind=%u success=%d",ack.kind,ack.success);return true;
    }
    if(ack.kind==wire::SetMap) {
        if(!ack.success)ba::log("Custom map selection rejected: %s",ack.reason.c_str());
        return true;
    }
    if(ack.request==returnRequest && returnRequest) {
        wire::require(ack.kind==wire::Return && ack.success,"community match return rejected");
        returnRequest=0;returnAccepted=true;return true;
    }
    for(auto it=operations.begin();it!=operations.end();++it) {
        auto& op=**it;if(!op.request || op.request!=ack.request)continue;
        wire::require(ack.kind==op.wireKind,"community start acknowledgement kind mismatch");
        if(op.editRevision) {
            const bool ok=ack.success && ack.object==op.lobby && native::authority.id==op.lobby &&
                native::authority.revision>=op.editRevision && native::authority.phase==wire::Open;
            auto done=std::move(*it);operations.erase(it);
            complete(front,std::move(done),ok);return true;
        }
        if((op.wireKind==wire::SetDeck || op.wireKind==wire::SetLoadout) && ack.success){op.request=0;op.wireKind=0;return true;}
        // A successful wire ACK describes the decision then. A later rollback,
        // departure or new epoch may already have superseded it in ordered
        // authority. Never replay that old success into the current prediction.
        bool success=ack.success && !op.cancelled && owned(op) && native::authority.id==op.lobby &&
            native::authority.epoch==op.epoch && native::authority.phase>=wire::Starting &&
            native::authority.phase<=wire::Running && !abortRecovery;
        if(success) {
            if(ack.kind==wire::Start)wire::require(ack.object==op.lobby,"community Start ACK changed lobby identity");
            acceptedLobby=op.lobby;
            wire::require(op.selectionValid && op.deckSnapshot,"custom acceptance has no frozen human intent");
            acceptedDeck=std::move(op.deckSnapshot);acceptedAppearance=op.appearance;acceptedSelection=op.selection;
            (op.kind==15?startEpoch:readyEpoch)=op.epoch;
            if(loadingOwns(op))loading.accepted=true;
        }
        if(ack.success && op.cancelled && loadingOwns(op))loadingCancel("native Ready cancellation accepted");
        const bool duplicateProbe=success && op.kind==16 && ba::flag(L"-community-match-duplicate-smoke") && probeReadyEpoch!=op.epoch;
        if(duplicateProbe)probeReadyEpoch=op.epoch;
        auto done=std::move(*it);operations.erase(it);
        complete(front,std::move(done),success,ack.success?nullptr:"The server could not start this match. Please try again.");
        if(duplicateProbe) {
            Root state(native::notification());ba::native<void(*)(Obj,Obj,Obj)>(0x3e48820)(front,state.get(),nullptr);
            ba::log("COMMUNITY MATCH SMOKE replayed native Starting after Ready ACK; duplicate must not reach wire");
        }
        return true;
    }
    return false;
}
static void aborted(Obj front,const wire::Aborted& message) {
    // A result already validated for this exact match owns its normal Continue
    // flow. A delayed duplicate from the previous returned match owns nothing.
    bool returnedBefore=false;for(const auto& match:returnedMatches)returnedBefore|=message.match==match;
    if(returnedBefore || (awaitingReturn && message.match==activeMatch) ||
       (message.match==ba_dedicated_results::matchId && ba_lan::matchEnded)) {
        ba::log("Community stale abort ignored: match=%s; validated result/return retained",message.match.c_str());
        if(!abortRecovery)ba_community::abortPending=false;
        return;
    }
    if(abortRecovery) {
        wire::require(abortRecovery->match==message.match,"conflicting community abort");ba_community::abortPending=true;return;
    }
    const auto& lobby=native::authority;
    wire::require(!awaitingReturn && ba_lan::welcomed && !lobby.id.empty() && lobby.epoch &&
        (lobby.phase==wire::Loading || lobby.phase==wire::Running) &&
        (lobby.match.empty() || lobby.match==message.match) &&
        (ba_lan::dedicatedMatchId.empty() || ba_lan::dedicatedMatchId==message.match) &&
        (activeMatch.empty() || activeMatch==message.match),"community abort does not own active attempt");
    abortRecovery=std::make_unique<AbortRecovery>();auto& abort=*abortRecovery;
    ba_community::abortPending=true;
    abort.lobby=lobby.id;abort.match=message.match;abort.reason=message.reason;abort.epoch=lobby.epoch;
    abort.began=GetTickCount64();
    if(loading.pending && loading.lobby==abort.lobby && loading.epoch==abort.epoch)
        loadingError("The match could not start.");
    ba::log("Community abort pending Results: lobby=%s match=%s epoch=%u joined=%d mapLoading=%d reason=%s",
        abort.lobby.c_str(),abort.match.c_str(),abort.epoch,ba_dedicated_session::joined?1:0,
        ba::read<bool>(ba::read<Obj>(front,0xd8),0xd8)?1:0,abort.reason.c_str());
}
static void snapshot(Obj front) {
    loadingUpdate();
    if(abortRecovery && !abortRecovery->confirmed) {
        auto& abort=*abortRecovery;const auto& lobby=native::authority;
        wire::require(lobby.id==abort.lobby && lobby.epoch==abort.epoch && lobby.phase==wire::Results &&
            lobby.match==abort.match,"community abort Results identity mismatch");
        abort.confirmed=true;activeLobby=abort.lobby;activeMatch=abort.match;activeEpoch=abort.epoch;
        ba_lan::running=false;ba_lan::frames.clear();ba_local::ready.store(false);
        ba::log("Community abort validated: match=%s epoch=%u; control connection retained",activeMatch.c_str(),activeEpoch);
    }
    if(awaitingReturn && native::authority.phase==wire::Open && native::authority.id==activeLobby) {
        wire::require(ba_dedicated_session::inMenu() && !ba_dedicated_session::joined && ba::lanSlot()==-1,
            "community reopened before local world teardown");
        native::restoreIdentity(front);native::installedLobby=activeLobby;
        // No synthetic Create/Invite response: the existing LobbyStateUpdated
        // subscription initializes a new prediction from this authoritative state.
        ba_community_invites::reconcileParty(front);
        Obj party=ba::get<Obj>(front,"_party");if(party && returnWasCompleted)ba::set<bool>(party,"HasPlayedMatch",true);
        ba::log("Community native lobby restored: lobby=%s epoch=%u members=%llu canonicalAlias=%llu seat=-1",
            activeLobby.c_str(),activeEpoch,static_cast<unsigned long long>(native::authority.members.size()),
            static_cast<unsigned long long>(ba_community::alias(ba_community::welcome.profile)));
        if(abortRecovery) {
            ++recoveredAborts;
            ba::log("Community aborted match recovered: match=%s epoch=%u; same lobby/presence, seat=-1, no result fabricated",
                activeMatch.c_str(),activeEpoch);
        }
        if(returnedMatches.size()==16)returnedMatches.pop_front();returnedMatches.push_back(activeMatch);
        abortRecovery.reset();ba_community::abortPending=false;
        awaitingReturn=false;activeLobby.clear();activeMatch.clear();activeEpoch=0;
    }
}
static void dispatch(Obj front) {
    for(unsigned completed=0;!operations.empty() && completed<32;++completed) {
        auto& op=*operations.front();if(op.request)return;
        if(!owned(op)) {operations.pop_front();continue;}
        const auto& lobby=native::authority;
        bool valid=op.valid && op.lobby==lobby.id && !op.lobby.empty() && !awaitingReturn && activeMatch.empty() && !abortRecovery;
        if(op.editRevision) {
            if(!valid || lobby.phase!=wire::Open || lobby.revision!=op.editRevision ||
               lobby.host!=ba_community::welcome.profile) {
                auto done=std::move(operations.front());operations.pop_front();
                complete(front,std::move(done),false);continue;
            }
            const auto kind=op.kind==10?wire::SetMode:wire::SetSeat;
            op.wireKind=kind;
            op.request=ba_community::send(wire::teamEdit(ba_community::nextRequest(),lobby,kind,op.choice,op.target));return;
        }
        const bool duplicate=valid && acceptedLobby==op.lobby && lobby.epoch==op.epoch && lobby.phase>=wire::Starting &&
            (op.kind==15?startEpoch:readyEpoch)==op.epoch;
        if(duplicate) {
            auto done=std::move(operations.front());operations.pop_front();
            ba::log("Community duplicate native start settled without wire replay: kind=%u epoch=%u",done->kind,done->epoch);
            complete(front,std::move(done),true);continue;
        }
        // A definitive rejected Ready is not retried for the same attempt.
        // A newer epoch can still need Ready after an old request's late ACK.
        const bool duplicateReady=valid && op.kind==16 && sentReadyLobby==op.lobby && sentReadyEpoch==op.epoch;
        if(duplicateReady)valid=false;
        valid&=op.kind==15?(lobby.phase==wire::Open && lobby.host==ba_community::welcome.profile &&
            lobby.filled() && op.epoch==lobby.epoch+1):
            (lobby.phase==wire::Starting && lobby.host!=ba_community::welcome.profile && op.epoch==lobby.epoch);
        if(!valid) {
            const bool rejected=!duplicateReady && op.lobby==lobby.id &&
                (op.kind==15?(lobby.phase==wire::Open && op.epoch==lobby.epoch+1):
                    (lobby.phase==wire::Starting && op.epoch==lobby.epoch));
            auto done=std::move(operations.front());operations.pop_front();
            complete(front,std::move(done),false,rejected?"Unable to start this match. Please try again.":nullptr);continue;
        }
        // Finish earlier native deck edits first. Poll's ordered ACK events are
        // drained before this dispatch, so authority now includes their revision.
        bool pendingDeck=false;for(const auto& item:ba_community::pending)pendingDeck|=item.second.kind==wire::SetMap || item.second.kind==wire::SetDeck || item.second.kind==wire::SetLoadout;
        if(pendingDeck)return;
        const auto* local=member();wire::require(local!=nullptr,"community local member missing");
        const bool canReady=op.selectionValid && ba_dedicated_deck::canReady(front);
        if(op.kind==15 && !canReady) {
            auto done=std::move(operations.front());operations.pop_front();
            complete(front,std::move(done),false,"Choose a valid deck before starting the match.");continue;
        }
        const auto current=selectedLoadout(front);
        const bool changed=!canReady || current!=op.selection;
        if(op.kind==15 && changed) {
            auto done=std::move(operations.front());operations.pop_front();
            complete(front,std::move(done),false,"Your loadout changed. Please start again.");continue;
        }
        const auto id=ba_community::nextRequest();
        if(op.kind==15 && op.selection!=memberLoadout(*local)) {
            op.wireKind=op.selection.full?wire::SetLoadout:wire::SetDeck;
            op.request=ba_community::send(op.selection.full?wire::setLoadout(id,op.selection):wire::setDeck(id,op.selection.deck));
            ba_client::deckSubmitted(op.request,op.selection);
        } else if(op.kind==15) {
            op.wireKind=wire::Start;op.request=ba_community::send(wire::start(id,lobby));
        } else {
            // A deck edit racing the remote host must cancel the attempt instead
            // of silently loading a different frozen deck.
            op.cancelled=changed || op.selection!=memberLoadout(*local);
            sentReadyLobby=op.lobby;sentReadyEpoch=op.epoch;
            op.wireKind=wire::Ready;op.request=ba_community::send(wire::ready(id,lobby,!op.cancelled));
        }
        if(loadingOwns(op)) {
            loading.cancelRequested=op.cancelled;
            ba_match_loading::advance(op.loadingTicket,(op.wireKind==wire::SetDeck || op.wireKind==wire::SetLoadout)?
                ba_match_loading::Stage::Preparing:ba_match_loading::Stage::Waiting);
        }
        ba::log("Community start transaction dispatched: nativeKind=%u wireKind=%u request=%u epoch=%u cancel=%d",
            op.kind,op.wireKind,op.request,op.epoch,op.cancelled?1:0);return;
    }
}
static void captureJoin(Obj server,Obj connection,bool spectator) {
    wire::require(capturing && !captured && !spectator && connection==expectedConnection &&
        native::owns(ba_dedicated_session::observedFront) && server==ba::read<Obj>(ba_dedicated_session::observedFront,0xd8),
        "unowned community custom join");
    captured=true;
}
static void begin(Obj front) {
    const auto& lobby=native::authority;
    if(ba_community::abortPending || abortRecovery || ba_dedicated_session::joined || awaitingReturn || !activeMatch.empty() || lobby.phase!=wire::Loading ||
        lobby.match.empty() || ba_lan::bootstrap.empty() || !operations.empty())return;
    const bool host=lobby.host==ba_community::welcome.profile;
    if(acceptedLobby!=lobby.id || (host?startEpoch:readyEpoch)!=lobby.epoch)return;
    Root owner(native::manager(front));
    wire::require(ba_lan::welcomed && lobby.match==ba_lan::dedicatedMatchId && native::installedLobby==lobby.id &&
        native::requests.empty() && owner.get() && !ba::get<Obj>(owner.get(),"_pendingLobbyUpdateRequest") &&
        !ba::get<Obj>(owner.get(),"_pendingCreateLobbyRequest"),"community bootstrap ownership mismatch");
    const int slot=ba::lanSlot();const auto* local=lobby.assigned(slot);
    wire::require(lobby.filled() && local && local->profile==ba_community::welcome.profile &&
        ba_lan::customTeamMode==(lobby.mode==1?0:lobby.mode) && ba_lan::dedicatedDeck.size()==32,
        "community frozen seat mismatch");
    for(size_t i=0;i<8;++i)wire::require(ba_lan::u32(ba_lan::dedicatedDeck,4*i)==local->deck[i],"community frozen deck mismatch");
    wire::require(acceptedDeck && acceptedSelection==memberLoadout(*local),"custom full intent differs from authoritative selection");
    wire::require(!lobby.mapId,"This server selected a retired custom map. Switch to Platform 17.");
    std::unique_ptr<Root> teamIdentity;
    if(lobby.mode!=1) {
        Root encoded(ba_lan::byteString(ba_lan::bootstrap)),data(ba_lan_bootstrap::decodeGameDataLan(encoded.get()));
        Obj config=ba::get<Obj>(data.get(),"gameConfig_");
        wire::require(ba::get<int>(config,"gameMode_")==lobby.mode,"custom team mode mismatch");
        teamIdentity=std::make_unique<Root>(ba_lan_bootstrap::validateRoster(
            ba::get<Obj>(config,"armies_"),4,slot,lobby.mode==5?5u:15u,acceptedSelection.deck));
    }
    if(acceptedSelection.full) {
        Root encoded(ba_lan::byteString(ba_lan::bootstrap)),data(ba_lan_bootstrap::decodeGameDataLan(encoded.get()));
        Obj config=ba::get<Obj>(data.get(),"gameConfig_"),armies=ba::get<Obj>(config,"armies_");
        wire::require(ba_local::count(armies)==(lobby.mode==1?2:4),"custom cosmetic bootstrap army count");
        Obj army=ba_lan_bootstrap::at(armies,slot),deck=ba::get<Obj>(army,"deck_");
        Obj units=ba::get<Obj>(deck,"units_");wire::require(ba_local::count(units)==8,"custom cosmetic bootstrap units missing");
        for(int i=0;i<8;++i)wire::require(ba_lan_bootstrap::uintAt(units,i)==acceptedSelection.deck[i],"custom cosmetic bootstrap units differ");
        ba_cosmetics::validateHumanDeck(deck,acceptedAppearance);
        wire::require(ba::get<uint32_t>(army,"armyId_")==static_cast<uint32_t>(slot) &&
            ba::get<uint32_t>(army,"portraitId_")==acceptedAppearance.portrait &&
            ba::get<uint32_t>(army,"bannerId_")==acceptedAppearance.banner,"custom cosmetic bootstrap roles differ");
    }
    Root message(ba::make("FrontPb","CustomGameCreatedNotification")),connection(ba::make("CommonPb","GameConnectionInfo")),handle(ba::make("CommonPb","GameHandle"));
    ba::set<Obj>(handle.get(),"gameName_",ba::str(lobby.match.c_str()));
    ba::set<Obj>(connection.get(),"gameHandle_",handle.get());
    ba::set<Obj>(connection.get(),"address_",ba::str(ba::argument(L"-dedicated-server=").c_str()));
    ba::set<bool>(connection.get(),"isSpectator_",false);
    ba::set<Obj>(message.get(),"createdGame_",connection.get());ba::set<Obj>(message.get(),"playerHandle_",native::localRaw());
    ba::log("Custom mode check: native=%d lobby=%d",ba::get<int>(front,"_lastCustomGameMode"),lobby.mode);
    wire::require(ba::get<int>(front,"_lastCustomGameMode")==lobby.displayMode(),"community custom mode changed");
    if(ba::unified())ba_client::acquireRemote(front,lobby.match);
    activeLobby=lobby.id;activeMatch=lobby.match;activeEpoch=lobby.epoch;
    if(loading.pending && loading.lobby==activeLobby && loading.epoch==activeEpoch)
        ba_match_loading::advance(loading.ticket,ba_match_loading::Stage::Loading);
    capturing=true;captured=false;expectedConnection=connection.get();
    try {ba::native<void(*)(Obj,Obj,int,Obj)>(0x3e40410)(front,message.get(),0,nullptr);}
    catch(...){capturing=false;expectedConnection=nullptr;throw;}
    capturing=false;expectedConnection=nullptr;
    wire::require(captured && !ba_lan::stopped,"native CustomGameCreated did not consume owned join");
    native::closeLobbyWithReason(front,3);
    ba_dedicated_session::joined=true;++ba_dedicated_session::startedSessions;
    Root encoded(ba_lan::byteString(ba_lan::bootstrap));
    Root identity(teamIdentity?teamIdentity->get():ba_lan_bootstrap::identityLan(front,slot));
    if(teamIdentity){
        ba::set<Obj>(front,"_playerGameHandle",identity.get());
        ba::set<Obj>(front,"_currentPlayerName",ba::get<Obj>(ba::get<Obj>(identity.get(),"playerHandleWithName_"),"playerName_"));
    }
    Obj profile=ba::get<Obj>(ba::get<Obj>(front,"_accountService"),"<ProfileCache>k__BackingField");
    ba::set<uint64_t>(profile,"steamId_",static_cast<uint64_t>(slot+1));
    ba_bootstrap::beginJoined(front,encoded.get(),identity.get(),true);
    ba::log("Community native custom match joined: lobby=%s match=%s epoch=%u seat=%d session=%u BA_RESURRECTION_COMMUNITY_MATCH_V1",
        activeLobby.c_str(),activeMatch.c_str(),activeEpoch,slot,ba_dedicated_session::startedSessions);
}
static void normalizeJoin(Obj action) {
    wire::require(!activeMatch.empty() && acceptedDeck,"custom JoinArmy has no owned frozen intent");
    ba_cosmetics::applyFrozenJoin(action,acceptedDeck->get(),acceptedAppearance);
}
static void returned(Obj front,Obj server) {
    wire::require(!activeMatch.empty() && activeMatch==ba_lan::dedicatedMatchId && !awaitingReturn &&
        ba_dedicated_results::delivered && !ba_lan::stopped && ba_community::online,"community return before valid result/teardown");
    awaitingReturn=true;returnAccepted=false;returnWasCompleted=true;
    loadingCancel("native custom match returned to menu");
    ba_dedicated_session::resetAtMenu(front,server,true,true);
    native::restoreIdentity(front);
    returnRequest=ba_community::send(wire::returned(ba_community::nextRequest(),activeMatch));
    ba::log("Community native match return: match=%s lobby=%s epoch=%u request=%u; native world idle, presence retained",
        activeMatch.c_str(),activeLobby.c_str(),activeEpoch,returnRequest);
}
static void recoverAbort(Obj front) {
    if(!abortRecovery || awaitingReturn || ba::read<bool>(ba::owner,0x280))return;
    auto& abort=*abortRecovery;
    if(!abort.confirmed) {
        wire::require(GetTickCount64()-abort.began<15000,"community abort missing authoritative Results");return;
    }
    Obj server=ba::read<Obj>(front,0xd8),sim=ba::read<Obj>(server,0x140);
    if(ba_dedicated_session::joined) {
        // Wait for the original async map callback; do not cancel or clear its
        // flags. Cleanup owns simulation shutdown and the native menu signal.
        if(!abort.cleanup && !ba::read<bool>(server,0xd8) && ba::read<bool>(sim,0x1a0) && ba::read<uint64_t>(sim,0x1a8)) {
            abort.cleanup=true;ba_bootstrap::awaitingWorld=false;
            int reason=1;bool stay=false;void* args[]={&reason,&stay};
            ba::log("Community abort native CleanupGameState: match=%s mapLoading=0 active=1",abort.match.c_str());
            ba::call(server,"CleanupGameState",2,args);
        }
    } else if(!abort.failedSignal && operations.empty()) {
        Obj fsm=ba::read<Obj>(ba::owner,0x2b0),predict=ba::read<Obj>(ba::owner,0x2c8);
        if(predict && fsm && ba::get<Obj>(fsm,"_currentState")==predict &&
           // Predict uses UI GameMode7 (custom1v1), not CommonPb.GameMode1.
           ba::read<Obj>(predict,0x18)==ba::owner && ba::read<int>(predict,0x20)==7 && !ba::read<bool>(predict,0x28)) {
            Root owner(native::manager(front));
            wire::require(native::installedLobby==abort.lobby && owner.get() &&
                ba::call(owner.get(),"get_PredictedCustomGameLobby") && ba::get<Obj>(front,"_party") &&
                !ba::get<Obj>(owner.get(),"_pendingLobbyUpdateRequest") && !ba::get<Obj>(owner.get(),"_pendingCreateLobbyRequest"),
                "community setup failure lost native lobby ownership");
            abort.failedSignal=true;
            // MainMenu does not listen; wait for the actual Predict state.
            // Retain its existing lobby/party so native ReturnToCustomGameLobby
            // can navigate back without creating a new server lobby.
            ba::native<void(*)(Obj,Obj,int,Obj)>(0x3e40410)(front,nullptr,2,nullptr);
            wire::require(ba::read<bool>(predict,0x24),"native Predict did not consume setup failure");
            ba::log("Community setup failure delivered to native Predict: match=%s; existing lobby retained",abort.match.c_str());
        }
    }
    Obj menu=ba::read<Obj>(ba::owner,0x2c0);
    if((abort.cleanup || abort.failedSignal) && operations.empty() &&
       ba_dedicated_session::inMenu() && ba_dedicated_session::worldIdle(server) &&
       !ba::read<bool>(menu,0x21) && !ba::read<bool>(menu,0x24) && !ba::read<bool>(menu,0x2c)) {
        awaitingReturn=true;returnAccepted=false;returnWasCompleted=false;
        ba_dedicated_session::resetAtMenu(front,server,false,true);
        native::restoreIdentity(front);
        returnRequest=ba_community::send(wire::returned(ba_community::nextRequest(),activeMatch));
        ba::log("Community aborted match return: match=%s lobby=%s epoch=%u request=%u; native world idle, presence retained",
            activeMatch.c_str(),activeLobby.c_str(),activeEpoch,returnRequest);
        return;
    }
    const auto now=GetTickCount64();
    if(now-abort.lastLog>10000) {
        abort.lastLog=now;
        ba::log("Community abort waiting for native teardown: match=%s elapsed=%llu menu=%d active=%d mapLoading=%d failedSignal=%d cleanup=%d operations=%llu",
            abort.match.c_str(),static_cast<unsigned long long>(now-abort.began),ba_dedicated_session::inMenu()?1:0,
            ba::read<bool>(sim,0x1a0)?1:0,ba::read<bool>(server,0xd8)?1:0,abort.failedSignal?1:0,abort.cleanup?1:0,
            static_cast<unsigned long long>(operations.size()));
    }
}
static void update(Obj front) {
    dispatch(front);
    if(abortRecovery){recoverAbort(front);return;}
    Obj server=ba::read<Obj>(front,0xd8);
    if(ba_dedicated_session::joined && ba_dedicated_session::sawWorld &&
       ba_dedicated_session::inMenu() && ba_dedicated_session::worldIdle(server)) {
        returned(front,server);return;
    }
    const auto& lobby=native::authority;
    if(lobby.phase==wire::Starting && lobby.id==native::installedLobby && lobby.host!=ba_community::welcome.profile &&
        (sentReadyLobby!=lobby.id || sentReadyEpoch!=lobby.epoch) && operations.empty()) {
        Root owner(native::manager(front));
        if(owner.get() && !ba::get<Obj>(owner.get(),"_pendingLobbyUpdateRequest") &&
            ba::call(owner.get(),"get_PredictedCustomGameLobby")) {
            Root state(native::notification());ba::native<void(*)(Obj,Obj,Obj)>(0x3e48820)(front,state.get(),nullptr);
        }
    }
    begin(front);
    loadingUpdate();
}
static void smoke(Obj front); // Original UI actions below, opt-in only.
}

extern "C" __declspec(dllexport) void OfflineCommunityJoinGame(void* server,void* connection,bool spectator,void* methodInfo) {
    ba::init();
    if(!ba::community()){ba::native<void(*)(ba::Obj,ba::Obj,bool,ba::Obj)>(0x3e53940)(server,connection,spectator,methodInfo);return;}
    try{ba_community_match::captureJoin(server,connection,spectator);}
    catch(const std::exception& e){ba_lan::fail("community custom join",e);}
}

namespace ba_community_match {
// External packaged qualification only. Ordinary clients never request or
// create this gate; original Leave is dispatched after BOTH result cycles.
static bool leaveGateReady(const std::wstring& filename=L"custom-match-leave.ready") {
    if(!ba::flag(L"-community-match-leave-quit-smoke"))return false;
    wire::require(ba::unified() && ba::flag(L"-native-quit-smoke") && ba::flag(L"-native-quit-gate-smoke") &&
        ba_native_settings::session && ba_native_settings::session->profile().rfind("nativestest_",0)==0,
        "Custom leave gate requires an owned unified Quit diagnostic");
    const auto& settings=ba_native_settings::session->path();
    const auto path=settings.substr(0,settings.find_last_of(L'\\')+1)+filename;
    static ba_native_quit_gate::Wait wait;
    ba_native_settings::Handle file(CreateFileW(path.c_str(),GENERIC_READ,FILE_SHARE_READ,nullptr,OPEN_EXISTING,
        FILE_FLAG_OPEN_REPARSE_POINT,nullptr));
    if(file.value==INVALID_HANDLE_VALUE) {
        const DWORD error=GetLastError();const auto result=wait.failed(error,GetTickCount64());
        if(result==ba_native_quit_gate::Result::Missing)return false;
        if(result==ba_native_quit_gate::Result::Sharing) {
            if(wait.attempts==1)ba::log("COMMUNITY LEAVE gate busy: win32=%lu retryBoundMs=%u BA_RESURRECTION_CUSTOM_LEAVE_GATE_WAIT_V1",
                error,static_cast<unsigned>(wait.MaxWaitMs));
            return false;
        }
        ba::log("COMMUNITY LEAVE gate open refused: win32=%lu retryExpired=%d retryBoundMs=%u",
            error,result==ba_native_quit_gate::Result::Expired?1:0,static_cast<unsigned>(wait.MaxWaitMs));
        throw std::runtime_error("Custom leave gate is unavailable; win32="+std::to_string(error));
    }
    ba_native_settings::ordinary(file.value);LARGE_INTEGER size{};
    wire::require(GetFileSizeEx(file.value,&size) && size.QuadPart==0,"Custom leave gate must be an empty ordinary file");
    const auto now=GetTickCount64();wire::require(wait.ready(now),"Custom leave gate sharing retry exceeded 1000ms");
    if(wait.active)ba::log("COMMUNITY LEAVE gate busy settled: attempts=%u elapsedMs=%llu strictReader=1 BA_RESURRECTION_CUSTOM_LEAVE_GATE_WAIT_V1",
        static_cast<unsigned>(wait.attempts),static_cast<unsigned long long>(wait.elapsed(now)));
    wait.clear();
    return true;
}
static bool openHoldReady(Obj front) {
    if(!ba::flag(L"-community-match-hold-open-smoke") || probeMatches!=0)return true;
    const auto profile=ba::argument(L"-local-profile=");
    wire::require(ba::unified() && ba::flag(L"-community-match-host-smoke") &&
        !ba::flag(L"-community-match-guest-smoke") && profile.rfind("cosmeticstest_",0)==0,
        "Custom open hold requires an owned ordinary full-loadout diagnostic");
    const auto& lobby=native::authority;
    Root owner(native::manager(front));
    wire::require(lobby.phase==wire::Open && lobby.members.size()==1 && lobby.host==ba_community::welcome.profile &&
        native::installedLobby==lobby.id && native::requests.empty() && operations.empty() &&
        ba_community_invites::operations.empty() && !ba_dedicated_session::joined && ba_client::nativeIdle(front) &&
        !ba::get<Obj>(owner.get(),"_pendingCreateLobbyRequest") && !ba::get<Obj>(owner.get(),"_pendingLobbyUpdateRequest"),
        "Custom waiting hold lost its fully created one-human lobby/empty seat");
    ba_community_invites::verifyParty(front,1,true);
    static ULONGLONG began=0;
    static std::string heldLobby;
    static bool released=false;
    const auto now=GetTickCount64();
    if(!began) {
        began=now;heldLobby=lobby.id;
        ba::log("COMMUNITY OPEN HOLD waiting: lobby=%s members=1 phase=Open nativeIdle=1 minimumMs=31000 BA_RESURRECTION_CUSTOM_OPEN_HOLD_V2",heldLobby.c_str());
    }
    wire::require(heldLobby==lobby.id,"Custom waiting hold changed lobby identity");
    if(now-began<31000)return false;
    if(!released) {
        released=true;
        ba::log("COMMUNITY OPEN HOLD released: lobby=%s elapsedMs=%llu members=1 phase=Open nativeIdle=1 BA_RESURRECTION_CUSTOM_OPEN_HOLD_V2",
            heldLobby.c_str(),static_cast<unsigned long long>(now-began));
    }
    return true;
}
static void smoke(Obj front) {
    static bool migrated=false;
    const bool host=ba::flag(L"-community-match-host-smoke")!=migrated;
    const bool guest=ba::flag(L"-community-match-guest-smoke")!=migrated;
    if(!host && !guest)return;
    const bool four=ba::unified() && ba::flag(L"-custom-teams-smoke") && ba::flag(L"-custom-four-smoke");
    const bool soak=ba::flag(L"-community-match-soak-smoke");
    const unsigned rounds=soak?21u:2u;
    if(soak)wire::require(host!=guest && ba::unified() && !ba_custom_transition::enabled() &&
        ba::flag(L"-community-match-leave-quit-smoke") && ba::flag(L"-native-quit-gate-smoke") &&
        ba_native_settings::session && ba_native_settings::session->profile().rfind("nativestest_",0)==0,
        "Custom soak requires an owned gated-Quit diagnostic");
    if(ba_custom_transition::enabled() && !ba_custom_transition::allowCustom())return;
    const auto now=GetTickCount64();if(!probeAt){probeAt=now+2500;return;}if(now<probeAt)return;
    Root owner(native::manager(front));wire::require(owner.get()!=nullptr,"community match smoke manager missing");
    if(probeStage==11) {
        wire::require(soak && probeMatches>0 && probeMatches<=rounds && !awaitingReturn && returnAccepted &&
            operations.empty() && native::authority.phase==wire::Open && !native::installedLobby.empty() &&
            native::requests.empty() && ba_community_invites::operations.empty() && !ba_dedicated_session::joined &&
            ba_client::nativeIdle(front) && !ba::get<Obj>(owner.get(),"_pendingLobbyUpdateRequest"),
            "Custom soak idle boundary retained a world/request");
        if(!leaveGateReady(L"custom-soak-"+std::to_wstring(probeMatches)+L".ready"))return;
        ba::log("COMMUNITY SOAK released: round=%u BA_RESURRECTION_CUSTOM_SOAK_V1",probeMatches);
        if(probeMatches<rounds) {
            if(host && ba::flag(L"-community-match-deck-smoke"))ba_dedicated_deck::rematchSmokeSelection(front);
            probeStage=3;probeAt=now+1500;
        } else {
            probeStage=7;
            ba::log("COMMUNITY MATCH SMOKE passed: 21 native Start/result/Continue cycles; same lobby, presence retained, seat=-1");
        }
        return;
    }
    if(probeStage==7 && leaveGateReady()) {
        wire::require(host!=guest && probeMatches==rounds && !awaitingReturn && returnAccepted && operations.empty() &&
            native::authority.phase==wire::Open && !native::installedLobby.empty() && native::requests.empty() &&
            ba_community_invites::operations.empty() && !ba_dedicated_session::joined && ba_client::nativeIdle(front) &&
            !ba::get<Obj>(owner.get(),"_pendingLobbyUpdateRequest"),"Custom post-match Leave requires an idle owned lobby");
        probeStage=8;
        ba::native<void(*)(Obj,bool,Obj)>(0x3cab820)(owner.get(),false,nullptr);
        ba::log("COMMUNITY MATCH SMOKE original post-match Leave dispatched: role=%s BA_RESURRECTION_CUSTOM_LEAVE_GATE_V1",host?"host":"guest");
        return;
    }
    if(probeStage==8 && native::authority.phase==wire::None && native::installedLobby.empty() && native::requests.empty()) {
        wire::require(!ba::get<Obj>(front,"_party") && !ba::get<Obj>(owner.get(),"_pendingCreateLobbyRequest") &&
            !ba::get<Obj>(owner.get(),"_pendingLobbyUpdateRequest") && operations.empty() &&
            ba_community_invites::operations.empty() && !ba_dedicated_session::joined && ba_client::nativeIdle(front),
            "Custom post-match Leave retained party/request/world");
        probeStage=9;
        ba::log("COMMUNITY MATCH SMOKE post-match leave passed: role=%s party=0 pending=0 nativeIdle=1",host?"host":"guest");
        return;
    }
    if(probeStage==4 && recoveredAborts>probeAborts && !awaitingReturn && returnAccepted &&
       native::authority.phase==wire::Open && !ba_dedicated_session::joined) {
        ba_community_invites::verifyParty(front,four?4:2,host);
        wire::require(ba::lanSlot()==-1 && !ba::get<Obj>(owner.get(),"_pendingLobbyUpdateRequest"),"abort retained seat/request");
        probeAborts=recoveredAborts;probeStage=3;
        probeAt=now+(guest && ba::flag(L"-community-match-late-guest-smoke")?4000:1500);
        ba::log("COMMUNITY MATCH SMOKE recovered abort; starting two successful native matches on the same lobby");return;
    }
    // The host may start while the guest's diagnostic delay is still active.
    // Accepting the actual next match is stronger evidence than observing a
    // transient Open lobby. Never leave the result observer waiting for Open
    // after this process has already joined that match.
    if(guest && probeStage==3 && ba_dedicated_session::joined && !activeLobby.empty() && activeEpoch &&
       !activeMatch.empty() && activeMatch==ba_lan::dedicatedMatchId) {
        probeStage=4;
        ba::log("COMMUNITY MATCH SMOKE guest result observer armed from accepted match: match=%s epoch=%u",activeMatch.c_str(),activeEpoch);
    }
    static bool rejoined=false;
    static std::string rejoinLobby;
    const bool rejoin=ba::flag(L"-custom-rejoin-smoke") && ba::flag(L"-custom-teams-smoke") && !four;
    const bool migrate=rejoin && ba::flag(L"-custom-host-leave-smoke");
    if(migrate && !migrated && probeStage==4 && native::authority.phase==wire::Starting){
        if(host && (!operations.empty() || ba::get<Obj>(owner.get(),"_pendingLobbyUpdateRequest")))return;
        rejoinLobby=native::installedLobby;
        migrated=true;probeStage=12;
        if(host){
            Root screen(ba_community_roster::mainScreen());
            // Start can release the Custom screen before its ACK. Never
            // call a released view. Exercise the native manager in that case.
            if(screen.get())ba::call(screen.get(),"LeaveGame");
            else ba::native<void(*)(Obj,bool,Obj)>(0x3cab820)(owner.get(),false,nullptr);
            ba::log("CUSTOM REJOIN original host left during READY");
        }
        return;
    }
    if(rejoin && probeStage==12){
        if(guest){
            if(native::authority.phase!=wire::None || !native::installedLobby.empty() || !native::requests.empty())return;
            wire::require(!ba::get<Obj>(front,"_party") && ba_client::nativeIdle(front),"Custom guest retained party after Leave");
            ba::log("CUSTOM REJOIN guest left cleanly");
            probeStage=0;
        }else{
            if(native::authority.phase!=wire::Open || native::authority.members.size()!=1 ||
                !operations.empty() || ba::get<Obj>(owner.get(),"_pendingLobbyUpdateRequest") ||
                !native::requests.empty() || !ba_community_invites::operations.empty())return;
            wire::require(native::installedLobby==rejoinLobby,"Custom host lost lobby on Leave");
            bool available=false;
            for(const auto& player:native::directory.players)
                if(player.profile!=ba_community::welcome.profile && ba_community_invites::canInvite(player.profile))available=true;
            if(!available)return;
            ba::log("CUSTOM REJOIN host retained lobby");
            probeStage=1;
        }
        probeAt=now+600;return;
    }
    if(probeStage==0 && native::directory.players.size()>=2) {
        if(host) {
            Root controller(ba::get<Obj>(owner.get(),"_menuFlowController")),link(ba::make("Uncapped.UI","UILink"));
            ba::set<int>(link.get(),"PrefabKey",97);probeStage=1;
            ba::native<void(*)(Obj,Obj,Obj)>(0x3d52440)(controller.get(),link.get(),nullptr);
        } else {
            Root panel(ba_community_popup::ready());if(!panel.get() || ba_community_popup::owned->paint)return;
            probeStage=3;ba::native<void(*)(Obj,Obj)>(0x3d24700)(panel.get(),nullptr);
            ba::log("COMMUNITY MATCH SMOKE guest native Accept (NOT manual UI input)");
        }
    } else if(probeStage==1 && !native::installedLobby.empty() && native::requests.empty()) {
        Root main(ba_community_roster::mainScreen());if(!main.get())return;
        if(ba::unified() && ba::flag(L"-custom-teams-smoke")) {
            // Round-trip through both original choices and every difficulty.
            const bool matched=ba::flag(L"-custom-matched-smoke");
            const int options[]={1,2,3,5,6,7,8,9,10,11,12,13,matched?4:14,1,0,1,matched?14:4};
            constexpr unsigned steps=sizeof(options)/sizeof(options[0]);
            static unsigned step=migrated?steps:0;
            if(!operations.empty() || ba::get<Obj>(owner.get(),"_pendingLobbyUpdateRequest"))return;
            const auto& lobby=native::authority;
            if(step){
                int last=options[step-1];
                if(lobby.mode!=(last<2?last+1:5))return;
                if(last>=2 && (lobby.difficulties[0]!=last+15 || lobby.difficulties[1]!=last+15))return;
            }
            if(step<(four?1u:steps)) {
                if(!ba_team_modes::smokeSelect(options[step]))return;
                ++step;probeAt=now+800;return;
            }
        }
        if(!openHoldReady(front))return;
        probeButton=std::make_unique<Root>(ba_community_roster::pickerButton(main.get()));
        ba::native<void(*)(Obj,Obj)>(0x3d62c40)(probeButton->get(),nullptr);probeStage=2;probeAt=now+500;
    } else if(probeStage==2) {
        for(const auto& row:ba_community_roster::rows)if(row->profile!=ba_community::welcome.profile && ba_community_invites::canInvite(row->profile)) {
            probeStage=3;ba::native<void(*)(Obj,Obj)>(0x3ca8f20)(row->row.get(),nullptr);
            ba::call(probeButton->get(),"Hide");probeButton.reset();
            ba::log("COMMUNITY MATCH SMOKE host native picker Invite (NOT manual UI input)");break;
        }
    } else if(four && host && probeStage==3 && native::authority.phase==wire::Open &&
              native::authority.members.size()<4 && ba_community_invites::operations.empty() &&
              native::directory.players.size()==4) {
        for(const auto& row:native::directory.players)if(ba_community_invites::canInvite(row.profile)){
            probeStage=1;probeAt=now+500;break;
        }
    } else if(probeStage==3 && native::authority.phase==wire::Open && native::authority.members.size()==(four?4u:2u) &&
        native::requests.empty() && ba_community_invites::operations.empty() && !native::installedLobby.empty()) {
        ba_community_invites::verifyParty(front,four?4:2,host);
        if(ba::flag(L"-custom-teams-smoke")){
            if(guest && !ba_team_modes::smokeGuest()){probeAt=now+150;return;}
            if(rejoin && !rejoined && (!migrate || migrated)){
                if(rejoinLobby.empty()){
                    // Let the Custom screen finish entering before the guest leaves.
                    static ULONGLONG leaveAt=now+1500;
                    if(guest && now<leaveAt)return;
                    rejoinLobby=native::installedLobby;
                    probeStage=12;
                    if(guest){
                        Root screen(ba_community_roster::mainScreen());
                        wire::require(screen.get(),"Custom rejoin missing Leave screen");
                        ba::call(screen.get(),"LeaveGame");
                    }
                    return;
                }
                wire::require(native::installedLobby==rejoinLobby,"Custom rejoined different lobby");
                rejoined=true;
                ba::log("CUSTOM REJOIN same lobby restored");
            }
            static uint64_t lastGuestCheck=0;
            if(host && lastGuestCheck!=native::authority.revision){
                lastGuestCheck=native::authority.revision;probeAt=now+(rejoin?4000:1200);return;
            }
        }
        if(host) {
            Root main(ba_community_roster::mainScreen());if(!main.get())return;
            if(four && !probeMatches){
                static int swaps=0;
                static std::string guest,opponent;
                const auto& lobby=native::authority;
                if(!operations.empty() || ba::get<Obj>(owner.get(),"_pendingLobbyUpdateRequest"))return;
                const auto* ally=lobby.assigned(2);const auto* rival=lobby.assigned(1);
                wire::require(ally && rival,"team swap missing seats");
                if(!swaps){guest=ally->profile;opponent=rival->profile;}
                wire::require(ally->profile==(swaps==1?opponent:guest) && rival->profile==(swaps==1?guest:opponent),
                    "team swap changed wrong player");
                if(swaps<2){
                    ++swaps;
                    ba_team_modes::smokeSwap(main.get(),swaps==1?2:1,swaps==1?1:2);
                    wire::require(!operations.empty(),"native team move missing");
                    probeAt=now+800;return;
                }
                ba::log("CUSTOM TEAMS SMOKE host swapped opponents and restored original seats");
            }
            if(probeMatches==1 && ba::flag(L"-community-cosmetics-smoke") && !ba_custom_transition::enabled())ba_cosmetics::practiceRematchSmoke(front);
            probeStage=4;ba::native<void(*)(Obj,Obj)>(0x3cb1080)(main.get(),nullptr);
            wire::require(ba::get<Obj>(owner.get(),"_pendingLobbyUpdateRequest") && !operations.empty(),"native Start did not retain pending request");
            if(ba::flag(L"-community-match-duplicate-smoke")) {
                ba::native<void(*)(Obj,Obj)>(0x3cb1080)(main.get(),nullptr);
                wire::require(ba_local::count(ba::get<Obj>(owner.get(),"_deferredLobbyUpdateActions"))>0,"duplicate Start did not defer action");
            }
            ba::log("COMMUNITY MATCH SMOKE host native Start returned pending; round=%u (NOT manual UI input)",probeMatches);
        } else probeStage=4;
    } else if(probeStage==4 && host && !ba_dedicated_session::joined && activeMatch.empty() &&
        native::authority.phase==wire::Open && operations.empty() && !ba::get<Obj>(owner.get(),"_pendingLobbyUpdateRequest")) {
        Root predicted(ba::call(owner.get(),"get_PredictedCustomGameLobby"));
        wire::require(predicted.get() && ba::get<int>(ba::call(predicted.get(),"get_CurrentState"),"lobbyStatus_")==2,
            "rejected Start did not restore full native lobby prediction");
        probeStage=3;probeAt=now+250;
        ba::log("COMMUNITY MATCH SMOKE rejected/timed-out Start rolled back to full native lobby; retry deferred");
    } else if(probeStage==4 && ba_dedicated_session::joined && ba_dedicated_results::delivered &&
        ba_dedicated_session::worldIdle(ba::read<Obj>(front,0xd8))) {
        Obj controller=ba::get<Obj>(ba::owner,"<UIPostGameController>k__BackingField");if(!controller)return;
        Obj state=ba::get<Obj>(controller,"_matchResultState"),fsm=ba::get<Obj>(controller,"_fsm");
        if(!state || !fsm || ba::get<Obj>(fsm,"_currentState")!=state)return;
        Obj view=ba::get<Obj>(state,"_matchResultVM");if(!view)return;
        Obj navigation=ba::get<Obj>(view,"_navigationStack"),stack=navigation?ba::get<Obj>(navigation,"_navigationStack"):nullptr;
        if(!stack || ba_local::count(stack))return;
        probeStage=5;probeAt=now+1000;
        ba::log("COMMUNITY MATCH SMOKE native result ready; round=%u match=%s",probeMatches,activeMatch.c_str());
    } else if(probeStage==5) {
        Obj controller=ba::get<Obj>(ba::owner,"<UIPostGameController>k__BackingField");
        Obj view=ba::get<Obj>(ba::get<Obj>(controller,"_matchResultState"),"_matchResultVM");
        probeStage=6;ba::call(view,"OnContinue");
        ba::log("COMMUNITY MATCH SMOKE native Continue (NOT manual UI input)");
    } else if(probeStage==6 && !awaitingReturn && returnAccepted && native::authority.phase==wire::Open &&
        !native::installedLobby.empty() && !ba_dedicated_session::joined) {
        ba_community_invites::verifyParty(front,four?4:2,host);
        wire::require(ba::lanSlot()==-1 && !ba::get<Obj>(owner.get(),"_pendingLobbyUpdateRequest"),"community returned seat/request retained");
        ++probeMatches;
        if(ba_custom_transition::enabled()) {
            probeStage=10;
            ba::log("CUSTOM TRANSITION original Custom return observed: lobby=%s nativeIdle=1",native::authority.id.c_str());
            return;
        }
        if(soak) {
            probeStage=11;
            ba::log("COMMUNITY SOAK idle: round=%u lobby=%s nativeIdle=1 BA_RESURRECTION_CUSTOM_SOAK_V1",
                probeMatches,native::authority.id.c_str());
            return;
        }
        if(probeMatches<rounds) {
            if(host && ba::flag(L"-community-match-deck-smoke"))ba_dedicated_deck::rematchSmokeSelection(front);
            probeStage=3;probeAt=now+1500;
        }
        else {probeStage=7;ba::log("COMMUNITY MATCH SMOKE passed: two native Start/result/Continue cycles; same lobby, presence retained, seat=-1");}
    }
}
}
