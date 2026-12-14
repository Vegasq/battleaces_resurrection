#include "match_loading_state.hpp"
#include <cassert>
#include <iostream>
using namespace ba_match_loading;
int main() {
    Model model;
    const auto first=model.begin(Source::Custom,"lobby:1",Stage::Preparing);
    assert(first && model.pending && model.visible);
    assert(!model.setRatings(first,1000,1050,false)); // Ratings are private PvAI presentation only.
    assert(model.advance(first,Stage::Loading));
    assert(model.begin(Source::Custom,"lobby:1",Stage::Preparing)==first);
    assert(model.stage==Stage::Loading); // Duplicate Start cannot rewind progress.
    assert(model.error(first,"Match could not start.",100));
    assert(!model.pending && model.visible && model.notice);
    assert(!model.finish(first)); // Cleanup cannot immediately erase its notice.
    assert(!model.error(first,"late duplicate",1000));
    assert(!model.expire(10099));
    assert(model.expire(10100) && !model.visible);

    const auto retry=model.begin(Source::Custom,"lobby:1",Stage::Preparing);
    assert(retry!=first); // A rejected epoch can be tried again.
    assert(!model.error(first,"stale rejection",11000));
    assert(!model.advance(first,Stage::Waiting));
    assert(!model.finish(first) && model.pending);
    assert(model.finish(retry) && !model.visible);

    const auto normal=model.begin(Source::Dedicated,"ready:1",Stage::Waiting);
    assert(model.finish(normal)); // Explicit Cancel.
    assert(!model.advance(normal,Stage::Waiting) && !model.visible);
    const auto newer=model.begin(Source::Dedicated,"ready:2",Stage::Waiting);
    assert(!model.finish(normal) && model.owns(newer));
    assert(model.error(newer,"Connection lost.",12000));
    const auto practice=model.begin(Source::Practice,"match",Stage::Preparing);
    assert(model.pending && !model.notice);
    assert(model.setRatings(practice,0,2000,true));
    assert(model.ratingsVisible && model.playerRating==0 && model.opponentRating==2000 && model.ratingsFixed);
    assert(!model.setRatings(practice,2001,1000,false) && model.playerRating==0 && model.opponentRating==2000);
    assert(!model.expire(99999) && model.visible);
    assert(!model.error(newer,"late connection error",99999));
    assert(model.advance(practice,Stage::Starting));
    assert(model.finish(practice) && !model.visible && !model.ratingsVisible && !model.ratingsFixed);
    assert(!model.finish(practice));
    const auto ratedCancel=model.begin(Source::Practice,"cancel-rated",Stage::Loading);
    assert(model.setRatings(ratedCancel,990,1010,false));
    assert(model.finish(ratedCancel) && !model.ratingsVisible);
    const auto ratedFailure=model.begin(Source::Practice,"failure-rated",Stage::Starting);
    assert(model.setRatings(ratedFailure,990,1010,true));
    assert(model.error(ratedFailure,"Could not start.",15000) && !model.ratingsVisible && model.notice);
    const auto unrated=model.begin(Source::Practice,"next-ticket",Stage::Preparing);
    assert(!model.ratingsVisible && !model.ratingsFixed && model.playerRating==0 && model.opponentRating==0);
    assert(!model.setRatings(ratedFailure,1200,1300,true));
    const auto rejected=model.begin(Source::Public,"public-error:1",Stage::Preparing);
    assert(!model.dismissNotice(rejected) && model.owns(rejected));
    assert(model.error(rejected,"Retry this match.",20000));
    assert(!model.dismissNotice(0) && !model.dismissNotice(practice) && model.visible);
    assert(model.dismissNotice(rejected) && !model.visible && !model.notice && model.message.empty());
    assert(!model.dismissNotice(rejected) && !model.expire(99999));
    const auto next=model.begin(Source::Custom,"lobby:2",Stage::Loading);
    assert(!model.dismissNotice(rejected) && model.owns(next));
    assert(model.error(next,"A different failure.",21000));
    assert(!model.dismissNotice(rejected) && model.visible && model.message=="A different failure.");
    assert(model.expire(31000));
    std::cout << "Match loading ownership and notice checks passed\n";
}
