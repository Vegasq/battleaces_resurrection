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
    0x54576a,0x314357,0x59865d,
    0xffca39,0x549b3f,0x1b6b39,0xd6c491,0x73705d,0xb3a688,0x169fb5,0x433e59,
    0x55c9bb,0x60b04b,0xe77b4b,0x486254,
    0x339460,0x69bd69,0x7b8490,0xf6d889,0x17415e,0x9cbc62,0x76964d,0xceb064,0x49a3bb,0x418f53,
    0x473e35,0x847358,0xb9a079,0x8e5535,0x5e564e,0xffe183,0x242831,0xb27437,
    0x604235,0x20543d,0x367e41,0x79b545,0x759355,0x79647a,0x247f8a,0x98ebcf,
    0x883340,0xffbe76,0x4d524b,0x938a6d,0x827967,0x9de1c1,0x076993
};
enum Shade {
    Pine=sizeof(walkable), PineTip, Grey, Sand, Sea, GrassLight, GrassDark, Dune, Wave, PineBase,
    Foundation, Stone, Limestone, Bronze, Slate, Gold, Door, Trim, Bark, LeafDark, Leaf, LeafTip, Moss,
    Granite, Jade, Crystal, Rust, Coral, Wall, Cap, Mortar, Foam, Lagoon
};
static_assert(std::size(colors)==Lagoon+1);
inline void geometry(Bytes &pack, size_t offset, const Bytes &materials,
                     const std::vector<uint32_t> &workers={}) {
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
    auto block=[&](float x,float z,float rx,float rz,float y0,float y1,float taper,int sides,int top) {
        Vertex a[4],b[4];
        for(int i=0;i<4;++i){
            const float dx=i<2?-rx:rx,dz=i==0||i==3?-rz:rz;
            a[i]={x+dx,y0,z+dz};b[i]={x+dx*taper,y1,z+dz*taper};
        }
        for(int i=0;i<4;++i)quad(sides,a[i],a[(i+1)%4],b[(i+1)%4],b[i]);
        quad(top,b[0],b[1],b[2],b[3]);
    };
    auto leaves=[&](float x,float z,float y,float radius,float yaw,int n,int dark,int mid,int light) {
        for(int i=0;i<n;++i){
            const float a=yaw+i*6.283185f/n,dx=std::cos(a),dz=std::sin(a);
            const float r=radius*(.75f+(i*7%11)*.025f),w=.20f*r;
            const float u=x+r*dx*.51f,v=z+r*dz*.51f,h=y+r*.44f;
            const Vertex base{x,y,z},ridge{u,h,v},l{u-w*dz,h-w*.6f,v+w*dx},right{u+w*dz,h-w*.6f,v-w*dx};
            const Vertex tip{x+r*dx,y+r*(.015f+.11f*(i%4)),z+r*dz};
            auto tri=[&](int c,Vertex p,Vertex q,Vertex t){batches[c].insert(batches[c].end(),{p,q,t});};
            tri(dark,base,l,ridge);tri(mid,base,ridge,right);
            tri(mid,ridge,l,tip);tri(light,ridge,tip,right);
        }
    };
    // Suppress tall canopies near worker platforms, including moved sites.
    Bytes clear(area);
    for(auto i:workers){
        const int x=int(i%side),y=int(i/side);
        for(int j=-15;j<=15;++j)for(int k=-15;k<=15;++k)
            if(x+k>=0&&x+k<448&&y+j>=0&&y+j<448&&j*j+k*k<=225)clear[(y+j)*448+x+k]=1;
    }
    quad(Sea,{-310,0,-226},{-310,0,226},{310,0,226},{310,0,-226});
    // Merge horizontal runs. The ocean extends beyond the playable camera.
    for(int y=0;y<448;++y) {
        const float z=(y-224)*.5f;
        for(int x=0;x<448;) {
            // Forest cells keep their collision and canopy but share the meadow floor.
            const int k=materials[y*448+x], start=x++;
            while(x<448 && materials[y*448+x]==k)++x;
            const float a=(start-224)*.5f,b=(x-224)*.5f;
            constexpr int floor[]={0,6,2,Mortar,4,5,6,7,8,9,10,Mortar,6,6,Mortar,Wall,Mortar,17,18,18,6,17,22};
            static_assert(std::size(floor)==sizeof(walkable));
            quad(floor[k],{a,.016f,z},{a,.016f,z+.5f},{b,.016f,z+.5f},{b,.016f,z});
        }
    }
    // Center one monument on each separate brush island. Snap its centroid
    // back onto painted ground for crescents, rings and other concave shapes.
    Bytes seen(area),centers(area),taken(area);
    std::vector<int> patch;
    for(int y=21;y<428;y+=3)for(int x=21;x<428;x+=3) {
        const int i=y*448+x,k=materials[i];
        if(seen[i]||(k!=3&&k!=11&&k!=14))continue;
        patch.clear();patch.push_back(i);seen[i]=1;
        int sx=0,sy=0;
        for(size_t j=0;j<patch.size();++j){
            const int p=patch[j];sx+=p%448;sy+=p/448;
            for(int q:{p-3,p+3,p-1344,p+1344})
                if(!seen[q]&&materials[q]==k&&q%448>=20&&q%448<428&&q/448>=20&&q/448<428){
                    seen[q]=1;patch.push_back(q);
                }
        }
        int best=-1,distance=1000000;
        for(int p:patch){
            const int dx=p%448-sx/int(patch.size()),dy=p/448-sy/int(patch.size()),d=dx*dx+dy*dy;
            if(d<distance&&!taken[p]){best=p;distance=d;}
        }
        if(best<0)continue;
        centers[best]=1;
        const int gap=k==14?7:16;
        for(int j=-gap;j<=gap;++j)for(int l=-gap;l<=gap;++l)
            if(j*j+l*l<gap*gap)taken[best+j*448+l]=1;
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
            cone(PineBase,cx,cz,.84f*s,.02f,1.58f*s,yaw);
            cone(Pine,cx,cz,.69f*s,.67f*s,1.48f*s,yaw+.34f);
            cone(PineTip,cx,cz,.43f*s,1.48f*s,1.14f*s,yaw);
        } else if(k==2) {
            block(u,v,.75f,.75f,0,.95f,1,9,2);
        } else if(k==3||k==11||k==14){
            if(!centers[y*448+x])continue;
            if(k==14){
                block(u,v,1.45f,1.45f,.02f,.59f,.96f,Wall,Stone);
                block(u,v,1.12f,1.12f,.59f,.82f,.96f,Bronze,Gold);
                block(u,v,.95f,.95f,.82f,4.32f,.96f,Wall,Limestone);
                block(u,v,1.21f,1.21f,4.32f,4.77f,.96f,Bronze,14);
                block(u,v,.92f,.92f,4.77f,5.67f,.49f,3,Gold);
                continue;
            }
            // Same stepped profile, gates and gold trim as the TempleMap
            // study. The central temple gets the taller crown and outer ring.
            const float t=k==11?1.26f:1.f;
            auto level=[&](float w,float a,float b,float taper,int sideColor,int cap){
                block(u,v,w,w,a*t,b*t,taper,sideColor,cap);
            };
            level(2.54f,.02f,.47f,.94f,Foundation,Stone);
            level(2.29f,.47f,.9f,.9f,Slate,Limestone);
            level(2.04f,.9f,2.32f,.79f,Foundation,Stone);
            level(1.87f,2.32f,2.57f,1.f,Bronze,3);
            level(1.54f,2.57f,4.09f,.85f,Slate,Stone);
            level(1.76f,4.09f,4.37f,.86f,Trim,11);
            level(1.42f,4.37f,5.48f,.47f,3,Gold);
            level(.70f,5.48f,5.65f,1.f,Bronze,11);
            level(.57f,5.65f,6.83f,.10f,Gold,Sand);
            for(int a:{-1,1}){
                block(u,v+a*1.61f,.47f,.13f,.9f,2.15f,1,Door,Foundation);
                block(u+a*1.61f,v,.13f,.47f,.9f,2.15f,1,Door,Foundation);
                for(int b:{-1,1}){
                    block(u+a*1.5f,v+b*1.5f,.21f,.21f,.9f,2.5f,1,Trim,Gold);
                    block(u+a*1.01f,v+b*1.01f,.16f,.16f,2.56f*t,4.03f*t,1,11,Gold);
                }
            }
            for(int r=0;r<(k==11?2:1);++r)for(int i=0;i<48;++i){
                const auto at=[&](int j,float width){
                    const float radius=3.48f+r*1.5f+width,angle=j*.1308997f;
                    return Vertex{u+radius*std::cos(angle),.06f,v+radius*std::sin(angle)};
                };
                quad(i%12<2?Foundation:11,at(i,0),at(i+1,0),at(i+1,.19f),at(i,.19f));
            }
        } else if(k==12||k==13){
            if(k==13&&(h>>29)<6)cone(22,cx,cz,1.31f*s,.02f,1.55f*s,yaw);
            if(!clear[y*448+x]&&x%6==3&&y%6==3&&(k==12||(h>>29)<6)){
                const float t=3.52f*s;
                block(cx,cz,.29f,.29f,0,t,.52f,Bark,Trim);
                leaves(cx,cz,t-.1f,t*.86f,yaw,12,LeafDark,Leaf,LeafTip);
            }else if(k==13&&(h>>29)==7)leaves(cx,cz,.02f,1.1f,yaw,7,LeafDark,Leaf,Moss);
        } else if(k==15){
            const float t=1.03f+.39f*yaw+((x%12==0||y%12==0)?.52f:0.f);
            block(u,v,.76f,.76f,.02f,t,.91f,Wall,Slate);
            block(u,v,.735f,.735f,t,t+.24f,.96f,Bronze,(h>>29)<4?Cap:15);
        } else if(k==16){
            block(u,v,.725f,.725f,.017f,.048f,1,Slate,(h>>29)<3?Limestone:(h>>29)<5?Cap:16);
        } else if(k==17&&(h>>29)<4){
            quad((h>>29)?Foam:Lagoon,{cx-.65f,.04f,cz},{cx,.04f,cz+.12f},{cx+.65f,.04f,cz},{cx,.04f,cz-.04f});
        } else if(k==18||k==22){
            const float t=1.72f*s;
            block(cx,cz,.92f*s,.94f*s,0,t,.63f,k==18?18:LeafDark,k==18?Granite:Moss);
            if(k==22&&(h>>29)<2)leaves(cx,cz,t,1.1f,yaw,7,LeafDark,Leaf,LeafTip);
        } else if(k==19&&(h>>29)<5){
            for(int a=-1;a<=1;++a){
                const float t=(a?1.2f:2.1f)*s;
                block(cx+a*.42f,cz+a*.31f,.28f,.28f,0,t,.76f,Jade,19);
                cone(Crystal,cx+a*.42f,cz+a*.31f,.31f,t,.56f,yaw);
            }
        } else if(k==20&&(h>>29)<4)leaves(cx,cz,.02f,.86f*s,yaw,7,LeafDark,Leaf,LeafTip);
        else if(k==21&&(h>>29)<5)leaves(cx,cz,.04f,1.55f*s,yaw,8,Rust,21,Coral);
        else if((k==8 || k==9) && (h>>29)<4) {
            cone(Grey,cx,cz,.88f*s,.02f,.5f+yaw,yaw);
        } else if(k==7 && (h>>29)<3) {
            // A low windward slope and a thin, curved sunlit crest.
            const Vertex start{cx-.74f, .02f,cz-.18f},end{cx+.74f,.02f,cz-.06f};
            const Vertex ridge{cx,.13f,cz+.06f},toe{cx-.1f,.02f,cz-.43f};
            quad(Dune,start,ridge,end,toe);
            quad(Sand,end,ridge,start,{cx,.02f,cz+.15f});
        }
        if(k==6 || k==1) {
            for(int b=-1;b<=1;++b) {
                const float px=cx+b*.09f,t=.08f+(.1f+.04f*b)*yaw;
                auto &batch=batches[b==1?GrassLight:GrassDark];
                batch.insert(batch.end(),{{px-.05f,.02f,cz},{px+b*.08f,t,cz+.1f},{px+.06f,.02f,cz}});
            }
        } else if(k==0 && (h>>29)==1) {
            quad(Wave,{cx-.5f,.032f,cz},{cx,.032f,cz+.05f},{cx+.5f,.032f,cz},{cx,.032f,cz-.04f});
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
