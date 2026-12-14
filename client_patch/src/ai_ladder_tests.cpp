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
    assert(strength(0, easy, normal, hard) == easy);
    assert(strength(1000, easy, normal, hard) == normal);
    assert(strength(2000, easy, normal, hard) == hard);
    assert(strength(500, easy, normal, hard) == 15);
    assert(strength(1500, easy, normal, hard) == 30);
    // Odd Q32 deltas use exact integer nearest rounding, with halves upward.
    assert(strength(500, 1, 2, 3) == 2);
    std::int64_t previous = strength(0, easy, normal, hard);
    for (int rating = 1; rating <= upper; ++rating) {
        const auto current = strength(rating, easy, normal, hard);
        assert(current >= previous);
        assert(current >= easy && current <= hard);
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
