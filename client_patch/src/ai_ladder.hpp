#pragma once

#include <cmath>
#include <array>
#include <cstdint>
#include <stdexcept>

namespace ba_ai_ladder {

constexpr int upper = 2000;
constexpr int initial = 1000;
constexpr int auto_rating = -1;
constexpr int graduation = 5;
// Build 37822, ProvingGroundsDefinition levels 1..4 resolved via UnitTable.
// The legacy series opens the roster at graduation. Contracts layer the
// new unit track over the first four rewards for enrolled profiles.
constexpr std::array<uint32_t,graduation-1> provingKeys={217,74,75,96};
inline bool seriesAllows(int wins,uint32_t key) {
    if(wins>=graduation)return true;
    for(int i=0;i<wins;++i)if(provingKeys[i]==key)return true;
    return false;
}

// CommonPb.MatchmakingLeague in build 37822. The bands are local policy.
inline int league(int rating) {
    if(rating<0 || rating>upper)throw std::invalid_argument("invalid league rating");
    return rating==upper ? 8 : 1+rating/250;
}

struct Match {
    int player;
    int opponent;
    bool fixed;
    int wins = graduation; // Old two-field records are already past onboarding.
};

inline unsigned provingProfile(const Match& game,int mode) {
    constexpr unsigned profiles[]={7,10,11,57,61};
    return mode==1 && !game.fixed && game.wins>=0 && game.wins<graduation ? profiles[game.wins] : 0;
}

enum class PlayRoute { Standard, ProvingGrounds, TeamLocked };
inline PlayRoute playRoute(const Match& game,int mode) {
    if(!provingProfile(game,1))return PlayRoute::Standard;
    if(mode==1)return PlayRoute::ProvingGrounds;
    if(mode==2 || mode==5)return PlayRoute::TeamLocked;
    return PlayRoute::Standard;
}

inline void validateRating(int rating) {
    if (rating < 0 || rating > upper) {
        throw std::invalid_argument("AI ladder rating outside 0..2000");
    }
}

inline Match match(int player, int fixedRating = auto_rating) {
    validateRating(player);
    if (fixedRating == auto_rating) {
        const int lower = (player / 50) * 50;
        const int remainder = player - lower;
        // Exact midpoint ties choose the lower interval deterministically.
        const int opponent = remainder > 25 ? lower + 50 : lower;
        return Match{player, opponent, false};
    }
    validateRating(fixedRating);
    return Match{player, fixedRating, true};
}

inline int ratingAfter(const Match& game, bool won) {
    validateRating(game.player);
    validateRating(game.opponent);
    if (game.fixed) return game.player;

    const double exponent = static_cast<double>(game.opponent - game.player) / 400.0;
    const double expected = 1.0 / (1.0 + std::pow(10.0, exponent));
    const double score = won ? 1.0 : 0.0;
    double updated = static_cast<double>(game.player) + 64.0 * (score - expected);
    if (updated < 0.0) updated = 0.0;
    if (updated > static_cast<double>(upper)) updated = static_cast<double>(upper);
    return static_cast<int>(std::floor(updated + 0.5));
}

inline Match afterSolo(const Match& game,int mode,bool won) {
    if(game.fixed || (mode!=1 && mode!=2 && mode!=5))return game;
    auto next=match(ratingAfter(game,won));
    next.wins=game.wins+(won && provingProfile(game,mode)!=0);
    return next;
}

// Human alliances alternate by army ID. Both teammates earn the same Elo
// adjustment, subject to their own rating bounds. Round the team means once.
struct Roster {
    int count=0;
    std::array<int,4> ratings{};

    int after(int seat,int winner) const {
        if((count!=2 && count!=4) || seat<0 || seat>=count || (winner!=0 && winner!=1))
            throw std::invalid_argument("invalid network ladder result");
        int sum[2]={};
        for(int i=0;i<count;++i) {
            validateRating(ratings[i]);
            sum[i%2]+=ratings[i];
        }
        const int size=count/2;
        const int team=seat%2;
        Match teams{(sum[team]+size/2)/size,(sum[1-team]+size/2)/size,false};
        const int next=ratings[seat]+ratingAfter(teams,seat%2==winner)-teams.player;
        return next<0?0:next>upper?upper:next;
    }
};

constexpr std::int64_t q32 = INT64_C(4294967296);
constexpr std::int64_t max_strength = INT64_C(4) * q32;

inline void validateStrengths(std::int64_t easy, std::int64_t normal, std::int64_t hard) {
    if (easy <= 0 || normal <= 0 || hard <= 0 ||
        easy > max_strength || normal > max_strength || hard > max_strength) {
        throw std::invalid_argument("AI ladder strength outside (0, 4 Q32]");
    }
    if (easy > normal || normal > hard) {
        throw std::invalid_argument("AI ladder strengths must be monotone");
    }
}

inline std::int64_t interpolate(int rating, int lowRating, int highRating,
                                std::int64_t low, std::int64_t high) {
    const std::int64_t offset = rating - lowRating;
    const std::int64_t span = highRating - lowRating;
    const std::int64_t difference = high - low;
    // All terms are bounded by 4 Q32 * 1000, so integer arithmetic is safe.
    const std::int64_t rounded = (difference * offset + span / 2) / span;
    return low + rounded;
}

inline std::int64_t strength(int opponent, std::int64_t easy,
                             std::int64_t normal, std::int64_t hard) {
    validateRating(opponent);
    validateStrengths(easy, normal, hard);
    // Keep this integer curve identical to BotCatalog.rated_strength.
    // The shipped Easy preset anchors 900. Reserve the bottom for beginners.
    if (opponent <= 900) {
        const auto first = (easy + 4) / 9;
        const auto low = first > 0 ? first : INT64_C(1);
        if(opponent <= 100) return interpolate(opponent, 0, 100, (low+1)/2, low);
        return interpolate(opponent, 100, 900, low, easy);
    }
    if (opponent <= 1000) return interpolate(opponent, 900, 1000, easy, normal);
    return interpolate(opponent, 1000, 2000, normal, hard);
}

} // namespace ba_ai_ladder
