#include "intro_loading.hpp"
#include <cassert>
#include <cstdio>

int main() {
    using ba_intro::Playback;
    constexpr Playback::Tick start=60000;
    Playback movie(start);
    assert(!movie.stalled(start+5000,-1));
    // Well past the old 30-second limit, uninterrupted playback still wins.
    for(int i=0;i<3000;++i)assert(!movie.stalled(start+5100+100*i,i*2));
    Playback missing(start);
    assert(!missing.stalled(start+Playback::stallMs-1,-1));
    assert(missing.stalled(start+Playback::stallMs,-1));
    Playback stuck(start);
    assert(!stuck.stalled(start+500,24));
    assert(!stuck.stalled(start+Playback::stallMs,24));
    assert(!stuck.stalled(start+Playback::stallMs+400,25));
    assert(stuck.stalled(start+2*Playback::stallMs+400,25));
    puts("Intro playback duration, preparation and stalled decoder tests passed");
}
