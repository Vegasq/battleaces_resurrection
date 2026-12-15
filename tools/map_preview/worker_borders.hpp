#pragma once
#include "../../client_patch/src/worker_borders.hpp"

namespace ba_map_borders {
static bool ready() {
    require(ba::flag(L"-offline-practice") && ba::flag(L"-practice-ai-smoke") &&
            ba::flag(L"-noaudio"),"private Unity preview only");
    static bool installed=false;
    if(!installed)installed=ready([](ba::Obj){return true;});
    return installed;
}
}
