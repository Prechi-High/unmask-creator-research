from src.filters import filter_creator
from src.models import CreatorProfile
from config import MIN_FOLLOWERS


def test_below_follower_floor_is_rejected():
    profile = CreatorProfile(platform="tiktok", handle="small", followers=MIN_FOLLOWERS - 1)
    result = filter_creator(profile, [])
    assert not result.allowed
    assert any("follower minimum" in r for r in result.reasons)


def test_follower_floor_is_allowed_before_other_rules():
    profile = CreatorProfile(platform="tiktok", handle="big", followers=MIN_FOLLOWERS)
    result = filter_creator(profile, [])
    assert result.allowed
