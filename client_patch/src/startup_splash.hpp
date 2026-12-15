#pragma once
#include <algorithm>
#include <cstdint>
#include <initializer_list>
#include <string_view>
#include <vector>

// Original lettering for the startup subtitle. The rest of the 3840 x 2160
// image belongs to the installed sprite and is never read back or replaced.
namespace ba_splash {
constexpr int width=2048,height=256,left=1120,top=1376;
struct Pixel {uint8_t r,g,b,a;};
static_assert(sizeof(Pixel)==4);
struct Point {int x,y;};

// Straight strokes, clipped corners and the forward lean of the menu wordmark.
// Scan one outline into a top-down coverage mask. The open counters of R and
// O are separate contours so the brushed metal shows through.
inline std::vector<uint8_t> lettering() {
    std::vector<uint8_t> mask(width*height);
    int pen=282;
    auto polygon=[&](std::initializer_list<Point> points,uint8_t ink=1) {
        int cuts[32];
        if(!points.size() || points.size()>32)return;
        for(int y=0;y<112;++y) {
            int n=0;
            Point a=*(points.end()-1);
            for(auto b:points) {
                if((a.y<=y)!=(b.y<=y))
                    cuts[n++]=a.x+(b.x-a.x)*(2*y+1-2*a.y)/(2*(b.y-a.y));
                a=b;
            }
            std::sort(cuts,cuts+n);
            auto row=mask.begin()+(y+56)*width+pen+(112-y)/5;
            for(int j=1;j<n;j+=2)std::fill(row+cuts[j-1],row+cuts[j],ink);
        }
    };
    for(char c:std::string_view("RESURRECTION")) {
        switch(c) {
        case 'R':
            polygon({{0,0},{82,0},{96,14},{96,54},{78,72},{96,112},{64,112},{47,75},{29,75},{29,112},{0,112}});
            polygon({{29,24},{65,24},{68,27},{68,47},{64,51},{29,51}},0);break;
        case 'E':
            polygon({{0,0},{96,0},{90,25},{29,25},{29,44},{81,44},{81,67},{29,67},{29,87},{96,87},{90,112},{0,112}});break;
        case 'S':
            polygon({{16,0},{96,0},{90,25},{31,25},{28,28},{28,42},{31,45},{80,45},{96,61},{96,95},
                     {79,112},{0,112},{6,87},{65,87},{68,84},{68,71},{65,68},{16,68},{0,52},{0,16}});break;
        case 'U':
            polygon({{0,0},{29,0},{29,82},{34,87},{62,87},{67,82},{67,0},{96,0},{96,94},{78,112},{18,112},{0,94}});break;
        case 'C':
            polygon({{18,0},{81,0},{96,15},{96,41},{67,41},{67,29},{63,25},{34,25},{29,30},{29,82},
                     {34,87},{63,87},{67,83},{67,71},{96,71},{96,96},{80,112},{17,112},{0,95},{0,18}});break;
        case 'T':
            polygon({{0,0},{100,0},{94,26},{63,26},{63,112},{33,112},{33,26},{0,26}});break;
        case 'I':polygon({{0,0},{30,0},{30,112},{0,112}});break;
        case 'O':
            polygon({{18,0},{79,0},{96,17},{96,94},{78,112},{17,112},{0,95},{0,18}});
            polygon({{33,25},{63,25},{67,29},{67,83},{63,87},{33,87},{29,83},{29,29}},0);break;
        case 'N':
            polygon({{0,0},{29,0},{69,63},{69,0},{96,0},{96,112},{67,112},{27,49},{27,112},{0,112}});break;
        }
        pen+=(c=='I'?30:96)+40;
    }
    return mask;
}

inline std::vector<Pixel> subtitle() {
    auto mask=lettering();
    std::vector<Pixel> out(width*height);
    uint32_t grain=0x39bc25u;
    for(int y=0;y<height;++y)for(int x=0;x<width;++x) {
        // Tapered edge under the title, with room for the original shadow.
        int u=x+(y-16)*5/9;
        int edge=(std::min)({u-230,1993-u,y-16,207-y});
        if(edge<=-16)continue;
        grain=1664525u*grain+1013904223u;
        int noise=int(grain>>29)-3;
        int m=(height-1-y)*width+x; // Unity texture rows start at the bottom.
        if(edge<0) {
            out[m]={5,11,22,uint8_t((edge+16)*5)};
            continue;
        }
        int i=y*width+x;
        if(mask[i]) {
            int light=noise+(168-y)*38/112;
            if(!mask[i-width] || !mask[i-1])light+=13;
            else if(!mask[i+2*width] || !mask[i+1])light-=26;
            out[m]={uint8_t(199+light),uint8_t(147+light),uint8_t(43+light),255};
        } else {
            int tone=32+noise+(207-y)/18;
            if(edge<3)tone+=edge<1?-14:23;
            if(mask[i-6*width+2])tone-=18;
            out[m]={uint8_t(tone-4),uint8_t(tone+2),uint8_t(tone+15),255};
        }
    }
    return out;
}
}
