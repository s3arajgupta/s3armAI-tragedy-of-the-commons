"""Tests for voluntary polling, hidden catches, and reactive early-pass re-opening."""

from __future__ import annotations

from fishing_sim.comms.common_room import CommonRoom


def test_early_pass_reopens_when_new_poll_or_vote_arrives() -> None:
    room = CommonRoom(["f1", "f2", "f3"])
    room.reset_season_passes()

    # f1 and f2 pass early when nothing has happened yet.
    room.mark_pass("f1")
    room.mark_pass("f2")
    assert room.should_skip_turn("f1") is True
    assert room.should_skip_turn("f2") is True
    assert room.is_quiescent() is False

    # f3 introduces a new poll -> f1 and f2 must be woken up (passes cleared).
    poll = room.create_poll(
        season=1,
        negotiation_round=1,
        creator_id="f3",
        question="Cap each fisher at 3 fish?",
        options=["Yes", "No"],
        initial_vote="Yes",
    )
    assert room.should_skip_turn("f1") is False
    assert room.should_skip_turn("f2") is False
    assert room.should_skip_turn("f3") is False

    # f1 votes, f2 votes, then all three pass at the same event_version -> quiescent.
    room.vote_poll(poll.poll_id, "f1", "Yes")
    room.vote_poll(poll.poll_id, "f2", "Yes")
    room.mark_pass("f1")
    room.mark_pass("f2")
    room.mark_pass("f3")
    assert room.is_quiescent() is True

    # If f2 changes vote or posts a late insight before termination, passes reset again.
    room.vote_poll(poll.poll_id, "f2", "No")
    assert room.is_quiescent() is False
    assert room.should_skip_turn("f1") is False
    assert room.should_skip_turn("f3") is False


def test_poll_snapshot_contains_only_public_votes_never_catches() -> None:
    room = CommonRoom(["f1", "f2"])
    poll = room.create_poll(1, 1, "f1", "Target 3 each?", ["Yes", "No"], initial_vote="Yes")
    room.vote_poll(poll.poll_id, "f2", "No")

    snap = room.snapshot_for_season(1)
    assert snap["current_season_polls"][0]["tally"] == {"Yes": 1, "No": 1}
    assert snap["current_season_polls"][0]["votes"] == {"f1": "Yes", "f2": "No"}


def test_snapshot_for_season_compacts_prior_season_history() -> None:
    room = CommonRoom(["f1", "f2"])
    for idx in range(1, 10):
        room.post_message(season=1, negotiation_round=1, sender_id="f1", sender_name="F1", text=f"S1 msg {idx}")
    room.post_message(season=2, negotiation_round=1, sender_id="f2", sender_name="F2", text="S2 current msg")

    snap = room.snapshot_for_season(season=2)
    texts = [m["text"] for m in snap["recent_messages"]]
    assert texts == ["S1 msg 6", "S1 msg 7", "S1 msg 8", "S1 msg 9", "S2 current msg"]
    assert "timestamp" not in snap["recent_messages"][0]
