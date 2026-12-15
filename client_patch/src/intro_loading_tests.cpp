#include "intro_loading.hpp"
#include "startup_splash.hpp"
#include <cassert>
#include <cstdio>

static void startupSubtitle() {
    using namespace ba_splash;
    const auto pixels=subtitle();
    assert(pixels.size()==width*height);
    auto at=[&](int x,int y){return pixels[(height-1-y)*width+x];};
    // All of the baked-in subtitle and its shadow must stay covered. The
    // rest of the native slide remains visible beyond the angled edges.
    for(int y=1440;y<=1567;++y)for(int x=1480;x<=2976;++x)
        assert(at(x-left,y-top).a==255);
    assert(!at(0,128).a && !at(width-1,128).a);
    assert(!at(1024,0).a && !at(1024,height-1).a);
    // Check all twelve gold letters, including the narrow I and the open O.
    int pen=282;
    for(int i=0;i<12;++i) {
        int gold=0;
        const int advance=(i==9?30:96)+40;
        for(int y=56;y<168;++y)for(int x=pen;x<pen+advance;++x) {
            const auto p=at(x,y);
            if(p.r>160 && p.b<110 && p.a==255)++gold;
        }
        assert(gold>2400);
        if(i==10)assert(at(pen+60,110).r<80);
        pen+=advance;
    }
}

int main() {
    startupSubtitle();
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
    puts("Startup subtitle, intro playback duration, preparation and stalled decoder tests passed");
}
