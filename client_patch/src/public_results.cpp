#pragma once
// Keep the original navigation gate, signal router and state machine.
// PostGameScreens: 2 Proving Grounds, 4 match XP, 5 Warpath, 7 End.
extern "C" __declspec(dllexport) void OfflineMatchResultContinue(ba::Obj router,int screen,ba::Obj methodInfo) {
    const bool remote=ba_dedicated_results::delivered && ba_lan::matchEnded;
    const bool local=ba_practice::active() && ba_practice::state.result && ba_practice::state.mode!=4;
    const bool tutorial=ba_client::tutorialWorld() && ba_client::tutorialDelivered==ba_client::worldLease;
    if(screen==2 && ba::owner && (remote || local || tutorial))try {
        ba::Obj fsm=ba::read<ba::Obj>(ba::owner,0x2b0);
        ba::Obj controller=ba::get<ba::Obj>(ba::owner,"<UIPostGameController>k__BackingField");
        ba::Obj postFsm=controller?ba::get<ba::Obj>(controller,"_fsm"):nullptr;
        ba::Obj resultState=controller?ba::get<ba::Obj>(controller,"_matchResultState"):nullptr;
        ba::Obj data=ba::get<ba::Obj>(ba::owner,"<MatchDataManager>k__BackingField");
        ba::Obj info=data?ba::get<ba::Obj>(data,"_matchInfo"):nullptr;
        if(fsm && controller && postFsm && resultState && info &&
           ba::get<ba::Obj>(fsm,"_currentState")==ba::read<ba::Obj>(ba::owner,tutorial?(ba_client::tutorialMode==100?0x300:0x2f8):0x2f0) &&
           ba::get<ba::Obj>(postFsm,"_currentState")==resultState &&
           ba::get<ba::Obj>(controller,"_signalRouter")==router &&
           ba::get<bool>(info,"MatchCompleted")) {
            const int mode=ba::get<int>(info,"GameMode");
            if(tutorial && mode==ba_client::tutorialMode) {
                // Replaying the tutorial has no ladder or pass rewards.
                screen=7;
                ba::log("Tutorial Continue routed to End");
            }else if(!tutorial && (mode==1 || mode==2 || mode==5)) {
                const bool custom=ba::get<bool>(info,"IsCustomGame");
                screen=custom?2:7;
                if(local && !custom && ba_rating::openReward(controller,info))screen=2;
                if(ba_pass::openResult(controller,custom) && (custom || screen==7))screen=4;
                if(!custom && screen!=2)ba::log("Public result Continue routed: mode=%d source=%s next=%s rewards=0 progressionUnchanged=1 publicModePreserved=1",
                    mode,remote?"remote":"local",screen==4?"QuestProgress":"End");
            }
        }
    } catch(const std::exception& error) {ba::log("Public result Continue routing failed: %s",error.what());}
    ba::native<void(*)(ba::Obj,int,ba::Obj)>(0x11f3a50)(router,screen,methodInfo);
}
