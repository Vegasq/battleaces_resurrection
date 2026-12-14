#pragma once

#include <cmath>
#include <cstdint>
#include <stdexcept>

namespace ba_ai_ladder {

constexpr int upper = 2000;
constexpr int initial = 1000;
constexpr int auto_rating = -1;

struct Match {
    int player;
    int opponent;
    bool fixed;
};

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
    if (opponent <= 1000) return interpolate(opponent, 0, 1000, easy, normal);
    return interpolate(opponent, 1000, 2000, normal, hard);
}

} // namespace ba_ai_ladder
