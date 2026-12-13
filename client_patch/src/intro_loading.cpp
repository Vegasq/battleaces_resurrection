#pragma once
#include "intro_loading.hpp"

namespace ba_intro {
using ba::Obj;
using ba_local::Root;
// Only the original TryToTransit coroutine calls this, on Unity's thread.
// Keep no raw IL2CPP pointers between yields. The child belongs to the
// disposable intro instance, never to the persistent menu canvas.
struct Transition {
    Root initializer;
    Playback load;
    ULONGLONG lastCheck=0;
    bool releasePending=false;
    explicit Transition(Obj owner,ULONGLONG now):initializer(owner),load(now){}
    bool advance(Obj owner,ULONGLONG now) {
        if(lastCheck && now-lastCheck<100)return false;
        lastCheck=now;
        // Both original callbacks (skip and loopPointReached) release the
        // intro instance. Check the live hierarchy first, since the player
        // from the previous frame may already have been destroyed.
        Root parent(ba::get<Obj>(owner,"_introVideoCanvasParent"));
        if(!parent.get() || ba_catalog::unbox<int>(ba::call(parent.get(),"get_childCount"))!=1)return true;
        int first=0;void* args[]={&first};
        Root child(ba::call(parent.get(),"GetChild",1,args));
        Root object(ba::call(child.get(),"get_gameObject"));
        if(!ba_catalog::unbox<bool>(ba::call(object.get(),"get_activeInHierarchy")))return true;
        Root name(ba::call(object.get(),"get_name"));
        if(ba_catalog::utf8(name.get())!="IntroVideoCanvasInit(Clone)")return true;

        // Use the unambiguous two-argument overload. Sample this canvas only.
        Root type(ba_tables::reflectedType("VideoPlayer","UnityEngine.Video"));
        bool includeInactive=false;
        void* lookup[]={type.get(),&includeInactive};
        Root player(ba::call(object.get(),"GetComponentInChildren",2,lookup));
        const auto frame=player.get()?ba_catalog::unbox<int64_t>(ba::call(player.get(),"get_frame")):-1;
        if(!load.stalled(now,frame))return false;
        ba::log("Intro stopped advancing for %llu ms at frame %lld, continuing startup",
            now-load.lastProgress,load.lastFrame);
        return true;
    }
};
static auto& transition=*new std::unique_ptr<Transition>();
static void release(Obj owner,Obj method) {
    ba_startup_tasks::original<void(*)(Obj,Obj)>(0x3dfdae0)(owner,method);
}
}

extern "C" __declspec(dllexport) void OfflineIntroRelease(void* owner,void* method) {
    using namespace ba_intro;
    if(transition && transition->initializer.get()==owner && !method) {
        transition->releasePending=true;
        return;
    }
    release(owner,method);
}

extern "C" __declspec(dllexport) bool OfflineIntroReady(void* owner) {
    using namespace ba_intro;
    // Build 37822 RGameInit._loadingFinish and _isIntroLoaded. The original
    // scene condition follows this test and the original skip releases the
    // intro child. Disabled, skipped and unsupported intros proceed directly.
    if(!ba::read<bool>(owner,0x88))return false;
    // Server setup runs an invisible, export-only instance. No one can
    // watch or skip an intro there. Keep the original immediate transition.
    if(ba::exportServerAssets())return true;
    try {
        if(ba::read<bool>(owner,0xb0)) {
            const auto now=GetTickCount64();
            if(!transition) {
                ba::init();
                transition=std::make_unique<Transition>(owner,now);
                ba::log("BA_RESURRECTION_INTRO_PLAYBACK_V2 waiting for movie completion or skip");
            }
            if(transition->initializer.get()!=owner)return true;
            if(!transition->advance(owner,now))return false;
        }
    } catch(const std::exception& error) {
        ba::log("Intro presentation unavailable, continuing original transition: %s",error.what());
    }
    const bool deferred=transition && transition->releasePending;
    if(deferred)ba::log("Intro playback released, last observed frame=%lld",transition->load.lastFrame);
    transition.reset();
    // ReleaseVideo itself checks validity of the Addressables handle if the
    // player already skipped. Forward the original null MethodInfo.
    if(deferred)release(owner,nullptr);
    return true;
}
