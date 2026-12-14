#pragma once
#include "practice_sites.hpp"
#include <algorithm>
#include <cstdint>
#include <cstddef>
#include <vector>

// BAMAP001 contains only a starting layout ID, brush symmetry and the
// unmodified 448-square material raster. No filenames, scripts or mesh data.
namespace ba_terrain {
using Bytes = std::vector<unsigned char>;
constexpr size_t side = 448, area = side * side, header = 10, fileSize = header + area;
// IDs 11-22 are the TempleMap palette, in tools/map_project.py order.
constexpr unsigned char walkable[] = {0,0,0,0,2,2,2,2,0,0,2, 0,0,0,0,0,2,0,0,0,2,0,0};
constexpr size_t maxFileSize = fileSize+1+ba_sites::maxSites*6;
inline bool supportedSize(size_t n) {
    return n==fileSize || (n>=fileSize+25 && n<=maxFileSize && (n-fileSize-1)%6==0);
}
struct Map {
    unsigned layout = 0;
    Bytes materials, cells;
    ba_sites::Layout placement;
};
inline uint32_t checksum(const unsigned char *bytes, size_t size) {
    uint32_t value = ~0u;
    while (size--) {
        value ^= *bytes++;
        for (int bit = 0; bit < 8; ++bit)
            value = (value >> 1) ^ ((value & 1) ? 0xedb88320u : 0u);
    }
    return ~value;
}
inline Map read(const Bytes &file, const std::vector<uint32_t> &required) {
    constexpr char magic[] = "BAMAP001";
    if (file.size() != fileSize || !std::equal(magic, magic + 8, file.begin()) ||
        file[8] < 1 || file[8] > 3 || (file[9] != 1 && file[9] != 2 && file[9] != 4) ||
        required.empty() || *std::max_element(required.begin(),required.end()) >= area ||
        std::any_of(file.begin()+header, file.end(), [](unsigned v){ return v >= sizeof(walkable); }))
        return {};
    // Match the editor preview. Keep the native guard and sample one
    // movement value per 3x3 block while preserving visual detail on land.
    Map result{file[8] == 2 ? 2u : 1u, Bytes(area), Bytes(area), {}};
    result.placement.required=required;
    unsigned changes = 0;
    for (size_t y=20; y<428; ++y) {
        for (size_t x=20; x<428; ++x) {
            const size_t i=y*side+x, sample=((y-2)/3*3+3)*side+(x-2)/3*3+3;
            const auto center = file[header+sample], detail = file[header+i];
            const auto cell = walkable[center];
            result.cells[i] = cell;
            result.materials[i] = walkable[detail] == cell ? detail : center;
            changes += (cell != result.cells[i-1]) + (cell != result.cells[i-side]);
            if (cell) changes += (x==427) + (y==427);
        }
    }
    if (changes > 12000 || !result.cells[required.front()]) return {};
    // Check all placed starts and every worker point before the layout
    // can reach the menu, including files copied in from outside the editor.
    auto open = result.cells;
    std::vector<uint32_t> todo{required.front()};
    open[todo.front()] = 0;
    for (size_t head=0; head<todo.size(); ++head) {
        const auto i = todo[head];
        for (auto j : {i-1, i+1, i-448, i+448})
            if (open[j]) {
                open[j] = 0;
                todo.push_back(j);
            }
    }
    for (auto i : required)
        if (!result.cells[i] || open[i]) return {};
    return result;
}
inline Map readPlaced(Bytes file, const Bytes &resource) {
    constexpr char magic[]="BAMAP002";
    if (file.size()<=fileSize || !supportedSize(file.size()) ||
        !std::equal(magic,magic+8,file.begin()))return {};
    ba_sites::Models models{};
    ba_sites::Layout layout;
    const Bytes records(file.begin()+fileSize,file.end());
    if (!ba_sites::load(resource,models) || !ba_sites::build(records,models,layout))return {};
    file.resize(fileSize);
    file[7]='1';
    Map result=read(file,layout.required);
    if(result.layout)result.placement=std::move(layout);
    return result;
}
} // namespace ba_terrain
