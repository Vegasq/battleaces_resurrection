#pragma once
#include "practice_terrain.hpp"
#include <cmath>
#include <iterator>

// Generate preview geometry from fixed material IDs. The file cannot supply
// vertices, transforms, assets or gameplay actions.
namespace ba_terrain {
struct Vertex {float x,y,z;};
constexpr unsigned colors[]{
    0x22608c,0x367a46,0x51596a,0xe4a242,0xbe8758,0x9f9f92,0x84a852,0xe7bc72,
    0x54576a,0x314357,0x59865d,0x339460,0x69bd69,0x7b8490,0xf6d889,0x17415e,
    0x9cbc62,0x76964d,0xceb064,0x49a3bb,0x418f53
};
inline void geometry(Bytes &pack, size_t offset, const Bytes &materials) {
    std::vector<std::vector<Vertex>> batches(std::size(colors));
    auto quad=[&](int color, Vertex a, Vertex b, Vertex c, Vertex d) {
        batches[color].insert(batches[color].end(), {a,b,c,c,d,a});
    };
    auto cone=[&](int color,float x,float z,float r,float base,float height,float yaw) {
        const Vertex top{x,base+height,z};
        Vertex ring[6];
        for(int i=0;i<6;++i) {
            // Wind the sides outwards so HDRP renders the canopy from above.
            const float angle=yaw-i*1.047198f;
            ring[i]={x+r*std::cos(angle),base,z+r*std::sin(angle)};
        }
        for(int i=0;i<6;++i)
            batches[color].insert(batches[color].end(),{ring[i],ring[(i+1)%6],top});
    };
    quad(15,{-310,0,-226},{-310,0,226},{310,0,226},{310,0,-226});
    // Merge horizontal runs. The ocean extends beyond the playable camera.
    for(int y=0;y<448;++y) {
        const float z=(y-224)*.5f;
        for(int x=0;x<448;) {
            // Forest cells keep their collision and canopy but share the meadow floor.
            const int k=materials[y*448+x], start=x++;
            while(x<448 && materials[y*448+x]==k)++x;
            const float a=(start-224)*.5f,b=(x-224)*.5f;
            quad(k==1?6:k,{a,.016f,z},{a,.016f,z+.5f},{b,.016f,z+.5f},{b,.016f,z});
        }
    }
    for(int y=21;y<428;y+=3)for(int x=21;x<428;x+=3) {
        const int k=materials[y*448+x];
        unsigned h=(unsigned(x)*374761393u+unsigned(y)*668265263u);
        h=(h^(h>>13))*1274126177u;
        h^=h>>16;
        const float u=(x-224)*.5f+.25f,v=(y-224)*.5f+.25f;
        const float cx=u+float(int(h&255)-128)*.0026f, cz=v+float(int((h>>8)&255)-128)*.0026f;
        const float yaw=((h>>16)&255)*.004f, s=.78f+yaw*.42f;
        if(k==1 && (h>>29)<6) {
            cone(20,cx,cz,.84f*s,.02f,1.58f*s,yaw);
            cone(11,cx,cz,.69f*s,.67f*s,1.48f*s,yaw+.34f);
            cone(12,cx,cz,.43f*s,1.48f*s,1.14f*s,yaw);
        } else if(k==2 || k==3) {
            const float a=u-.75f,b=u+.75f,c=v-.75f,d=v+.75f,t=k==2?.95f:1.45f;
            quad(k,{a,t,c},{a,t,d},{b,t,d},{b,t,c});
            quad(9,{a,0,c},{a,t,c},{b,t,c},{b,0,c});
            quad(9,{b,0,d},{b,t,d},{a,t,d},{a,0,d});
            quad(9,{a,0,d},{a,t,d},{a,t,c},{a,0,c});
            quad(9,{b,0,c},{b,t,c},{b,t,d},{b,0,d});
        } else if((k==8 || k==9) && (h>>29)<4) {
            cone(13,cx,cz,.88f*s,.02f,.5f+yaw,yaw);
        } else if(k==7 && (h>>29)<3) {
            // A low windward slope and a thin, curved sunlit crest.
            const Vertex start{cx-.74f, .02f,cz-.18f},end{cx+.74f,.02f,cz-.06f};
            const Vertex ridge{cx,.13f,cz+.06f},toe{cx-.1f,.02f,cz-.43f};
            quad(18,start,ridge,end,toe);
            quad(14,end,ridge,start,{cx,.02f,cz+.15f});
        }
        if(k==6 || k==1) {
            for(int b=-1;b<=1;++b) {
                const float px=cx+b*.09f,t=.08f+(.1f+.04f*b)*yaw;
                auto &batch=batches[b==1?16:17];
                batch.insert(batch.end(),{{px-.05f,.02f,cz},{px+b*.08f,t,cz+.1f},{px+.06f,.02f,cz}});
            }
        } else if(k==0 && (h>>29)==1) {
            quad(19,{cx-.5f,.032f,cz},{cx,.032f,cz+.05f},{cx+.5f,.032f,cz},{cx,.032f,cz-.04f});
        }
    }
    pack.resize(offset);
    auto append=[&](uint32_t word) {
        for(int i=0;i<4;++i)pack.push_back(static_cast<unsigned char>(word>>(8*i)));
    };
    // Reuse the bundled scene loader's bounded, quantized mesh batches.
    for(size_t c=0;c<batches.size();++c) {
        const auto &vertices=batches[c];
        for(size_t i=0;i<vertices.size();i+=60000) {
            const auto n=(std::min)(size_t(60000),vertices.size()-i);
            append((colors[c]>>16)&255);append((colors[c]>>8)&255);append(colors[c]&255);
            append(static_cast<uint32_t>(n));
            for(auto component:{&Vertex::x,&Vertex::y,&Vertex::z}) {
                const auto pos=pack.size();pack.resize(pos+2*n);
                int last=0;
                for(size_t j=0;j<n;++j) {
                    const int value=int(std::round((vertices[i+j].*component)*64.f));
                    const auto delta=static_cast<uint16_t>(value-last);
                    pack[pos+j]=static_cast<unsigned char>(delta);
                    pack[pos+n+j]=static_cast<unsigned char>(delta>>8);
                    last=value;
                }
            }
        }
    }
}
} // namespace ba_terrain
