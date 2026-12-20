#include "ai_ladder.hpp"
#include <cassert>
#include <iostream>
#include <stdexcept>

using namespace ba_ai_ladder;

static void rejects(void (*operation)()) {
    bool failed = false;
    try { operation(); }
    catch (const std::invalid_argument&) { failed = true; }
    assert(failed);
}

static void badPlayerLow() { (void)match(-1); }
static void badPlayerHigh() { (void)match(2001); }
static void badFixedLow() { (void)match(1000, -2); }
static void badFixedHigh() { (void)match(1000, 2001); }
static void badStrengthRatingLow() { (void)strength(-1, 1, 2, 3); }
static void badStrengthRatingHigh() { (void)strength(2001, 1, 2, 3); }
static void badStrengthRange() { (void)strength(500, 1, max_strength + 1, max_strength + 1); }
static void badStrengthOrder() { (void)strength(500, 3, 2, 4); }

int main() {
    static_assert(upper == 2000 && initial == 1000);
    assert(league(0)==1 && league(upper)==8);
    for(int i=1;i<8;++i)assert(league(250*i-1)==i && league(250*i)==i+1);
    Match learner{initial,initial,false,0};
    for(int wins=0;wins<=graduation;++wins) {
        int level=0;
        for(uint32_t key:{217u,74u,75u,96u}) {
            ++level;
            assert(seriesAllows(wins,key)==(wins>=level));
        }
        assert(seriesAllows(wins,118)==(wins==graduation)); // Wasp
    }
    for(unsigned profile:{7u,10u,11u,57u,61u}) {
        assert(provingProfile(learner,1)==profile);
        assert(playRoute(learner,1)==PlayRoute::ProvingGrounds);
        assert(playRoute(learner,2)==PlayRoute::TeamLocked);
        assert(playRoute(learner,5)==PlayRoute::TeamLocked);
        assert(playRoute(learner,4)==PlayRoute::Standard);
        assert(!provingProfile(learner,2) && !provingProfile(learner,5));
        assert(afterSolo(learner,1,false).wins==learner.wins);
        assert(afterSolo(learner,2,true).wins==learner.wins);
        assert(afterSolo(learner,4,true).player==learner.player);
        Match practice=learner;practice.fixed=true;
        for(int mode:{1,2,4,5})assert(playRoute(practice,mode)==PlayRoute::Standard);
        assert(!provingProfile(practice,1) && afterSolo(practice,1,true).wins==learner.wins);
        learner=afterSolo(learner,1,true);
    }
    assert(!provingProfile(learner,1) && afterSolo(learner,1,true).wins==graduation);
    for(int mode:{1,2,4,5})assert(playRoute(learner,mode)==PlayRoute::Standard);
    Roster duel{2,{1000,1200}};
    assert(duel.after(0,0)==1049 && duel.after(1,0)==1151 && duel.after(0,1)==985);
    Roster teams{4,{950,800,1050,1200}};
    assert(teams.after(0,0)==982 && teams.after(2,0)==1082);
    assert(teams.after(1,0)==768 && teams.after(3,0)==1168);
    rejects([]{Roster{2,{1000,2001}}.after(0,0);});
    rejects([]{Roster{4}.after(4,0);});
    rejects([]{Roster{2}.after(1,31);});

    const Match opening = match(initial);
    assert(opening.player == 1000 && opening.opponent == 1000 && !opening.fixed);
    assert(match(0).opponent == 0 && match(2000).opponent == 2000);
    assert(match(24).opponent == 0 && match(25).opponent == 0);
    assert(match(26).opponent == 50 && match(1975).opponent == 1950);
    assert(match(1976).opponent == 2000);

    for (int player = 0; player <= upper; ++player) {
        const Match game = match(player);
        assert(game.opponent >= 0 && game.opponent <= upper);
        assert(game.opponent % 50 == 0);
        const int distance = game.opponent > player ? game.opponent - player : player - game.opponent;
        assert(distance <= 25);
    }
    const Match fixed = match(1234, 1777);
    assert(fixed.player == 1234 && fixed.opponent == 1777 && fixed.fixed);
    assert(ratingAfter(fixed, true) == 1234 && ratingAfter(fixed, false) == 1234);

    assert(ratingAfter(opening, true) == 1032);
    assert(ratingAfter(opening, false) == 968);
    assert(ratingAfter({1000, 1200, false}, true) == 1049);
    assert(ratingAfter({1000, 1200, false}, false) == 985);
    assert(ratingAfter(match(1999), true) == upper);
    assert(ratingAfter(match(0), false) == 0);
    for (int player = 0; player <= upper; ++player) {
        const int won = ratingAfter(match(player), true);
        const int lost = ratingAfter(match(player), false);
        assert(player == upper || won > player);
        assert(player == 0 || lost < player);
        assert(won >= 0 && won <= upper && lost >= 0 && lost <= upper);
    }

    constexpr std::int64_t easy = 10;
    constexpr std::int64_t normal = 20;
    constexpr std::int64_t hard = 40;
    assert(strength(0, easy, normal, hard) == 1);
    assert(strength(1000, easy, normal, hard) == normal);
    assert(strength(2000, easy, normal, hard) == hard);
    assert(strength(900, easy, normal, hard) == easy);
    assert(strength(950, easy, normal, hard) == 15);
    const auto authored = INT64_C(3865470464);
    for (int i=1;i<=10;++i) {
        const auto delta=10*strength(100*i, authored, q32, q32)-q32*i;
        assert(delta>=-1100 && delta<=1100);
    }
    auto prior=strength(0, authored, q32, q32);
    assert(prior > q32/21 && strength(5,authored,q32,q32)<q32/18);
    for(int target=0;target<=2000;++target) {
        auto value=strength(target, authored, q32, q32);
        assert(value>=prior && value<=q32);
        prior=value;
    }
    assert(strength(1500, easy, normal, hard) == 30);
    // Odd Q32 deltas use exact integer nearest rounding, with halves upward.
    assert(strength(950, 1, 2, 3) == 2);
    std::int64_t previous = strength(0, easy, normal, hard);
    for (int rating = 1; rating <= upper; ++rating) {
        const auto current = strength(rating, easy, normal, hard);
        assert(current >= previous);
        assert(current >= 1 && current <= hard);
        previous = current;
    }

    rejects(badPlayerLow);
    rejects(badPlayerHigh);
    rejects(badFixedLow);
    rejects(badFixedHigh);
    rejects(badStrengthRatingLow);
    rejects(badStrengthRatingHigh);
    rejects(badStrengthRange);
    rejects(badStrengthOrder);
    std::cout << "AI ladder policy bounds, Elo and interpolation passed\n";
}
