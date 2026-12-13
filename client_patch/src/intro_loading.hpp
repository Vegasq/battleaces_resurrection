#pragma once
#include <cstdint>

namespace ba_intro {
// A healthy movie can run for its entire duration. Only an unchanging
// frame number can expire the safety timeout, including decoder startup.
struct Playback {
    using Tick=std::uint64_t;
    static constexpr Tick stallMs=30000;
    Tick lastProgress;
    std::int64_t lastFrame=-1;
    explicit Playback(Tick now):lastProgress(now){}
    bool stalled(Tick now,std::int64_t frame) {
        if(frame>lastFrame) {
            lastFrame=frame;
            lastProgress=now;
        }
        return now-lastProgress>=stallMs;
    }
};
}
