#pragma once
#include <array>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <vector>

namespace ba_sites {
using Bytes = std::vector<unsigned char>;
constexpr int64_t unit = int64_t(1) << 32;
constexpr size_t maxSites = 10;
struct Site {
    unsigned owner, source, turn, order;
    float x, z;
};
struct Layout {
    std::vector<Site> sites;
    std::vector<uint32_t> required;
    Bytes actions;
};

// Only read these models from the pinned internal resource. A .bamap can
// choose an owner, a quarter turn and a grid position, never a protobuf.
struct Pose {
    int64_t x, y, z;
    Bytes rotation;
};
struct Model {
    int64_t x, z;
    Bytes extra;
    std::array<std::vector<Pose>,4> turns;
};
using Models=std::array<Model,4>;
inline bool load(const Bytes &raw, Models &models) {
    size_t pos=0;
    auto number=[&](int64_t &value) {
        if (pos+8>raw.size()) return false;
        std::memcpy(&value,raw.data()+pos,8);pos+=8;
        return true;
    };
    auto blob=[&](Bytes &bytes) {
        if (pos>=raw.size())return false;
        const auto n=raw[pos++];
        if (pos+n>raw.size())return false;
        bytes.assign(raw.begin()+pos,raw.begin()+pos+n);pos+=n;
        return true;
    };
    for (size_t i=0;i<models.size();++i) {
        auto &model=models[i];
        if (!number(model.x)||!number(model.z)||!blob(model.extra))return false;
        for (auto &turn:model.turns) {
            turn.resize(i<2?33:17);
            for (auto &p:turn)
                if (!number(p.x)||!number(p.y)||!number(p.z)||!blob(p.rotation))return false;
        }
    }
    return pos==raw.size();
}
inline void varint(Bytes &out,uint64_t v) {
    while(v>=128){out.push_back(static_cast<unsigned char>((v&127)|128));v>>=7;}
    out.push_back(static_cast<unsigned char>(v));
}
inline void scalar(Bytes &out,unsigned field,int64_t value) {
    if (!value)return;
    varint(out,field*8);varint(out,static_cast<uint64_t>(value));
}
inline void message(Bytes &out,unsigned field,const Bytes &data) {
    varint(out,field*8+2);varint(out,data.size());
    out.insert(out.end(),data.begin(),data.end());
}
struct Point {double x,z;bool center;};
// Validate all starts together. Keep bases, worker clusters and ore
// platforms clear of the other sites. Same distances as the editor.
inline bool build(const Bytes &records, const Models &models, Layout &out) {
    if (records.empty()||records[0]<4||records[0]>maxSites||records.size()!=1+6u*records[0])
        return false;
    std::array<unsigned,2> counts{};
    std::vector<Point> occupied;
    Layout layout;
    for (unsigned i=0;i<records[0];++i) {
        const auto *r=records.data()+1+6*i;
        const unsigned owner=r[0],turn=r[1],gx=r[2]+256u*r[3],gy=r[4]+256u*r[5];
        // Preserve sub-cell positions when rotating a stock landmark
        // across the center. The opposing models already face each other.
        const bool core=i<2,original=!gx&&!gy,opposite=gx==1&&gy==1;
        if (owner>1 || turn>3 || (i<4 && owner!=i%2) ||
            (!original && !opposite && (gx<20||gy<20||gx>=428||gy>=428)))return false;
        const unsigned source=(core?0:2)+owner,order=core?0:counts[owner]++;
        if (order>=4)return false;
        const auto &model=models[source];
        const int64_t x=original?model.x:opposite?-models[source^1].x:(int64_t(gx)*2-447)*(unit/4);
        const int64_t z=original?model.z:opposite?-models[source^1].z:(int64_t(gy)*2-447)*(unit/4);
        layout.sites.push_back({owner,source,turn,order,float(double(x)/unit),float(double(z)/unit)});
        const auto &poses=model.turns[turn];
        if (poses.size()!=(core?33:17))return false;
        Bytes spawn,workers;
        scalar(spawn,1,core?3:19);scalar(spawn,2,owner);
        const size_t previous=occupied.size();
        for (size_t j=0;j<poses.size();++j) {
            const auto &p=poses[j];
            const double u=double(x+p.x)/unit,v=double(z+p.z)/unit;
            if (u < -102 || v < -102 || u>=102 || v>=102)return false;
            for(size_t n=0;n<previous;++n) {
                const auto &other=occupied[n];
                const double limit=j==0?(other.center?16:9):(other.center?9:4);
                const double dx=u-other.x,dz=v-other.z;
                if(dx*dx+dz*dz < limit*limit)return false;
            }
            occupied.push_back({u,v,j==0});
            layout.required.push_back(uint32_t(224+2*v)*448+uint32_t(224+2*u));
            Bytes pos;
            scalar(pos,1,x+p.x);scalar(pos,2,p.y);scalar(pos,3,z+p.z);
            if (j==0) {
                message(spawn,3,pos);message(spawn,4,p.rotation);
                if (!core) {
                    Bytes expansion,setup;
                    scalar(expansion,1,order);message(setup,1,expansion);message(spawn,5,setup);
                }
            } else {
                Bytes point;
                message(point,1,pos);message(point,2,p.rotation);message(workers,1,point);
            }
        }
        Bytes setup,action;
        message(setup,3,workers);message(spawn,5,setup);message(spawn,5,model.extra);
        message(action,2,spawn);message(layout.actions,2,action);
    }
    out=std::move(layout);
    return true;
}
} // namespace ba_sites
