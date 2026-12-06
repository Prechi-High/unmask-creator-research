from src.models import CreatorProfile, Post
from src.qualify import qualify


def test_nigerian_skincare_creator_can_qualify():
    p = CreatorProfile(platform="instagram", handle="x", bio="Nigerian beauty creator in Lagos", followers=10000)
    posts = [
        Post(platform="instagram", platform_post_id=str(i), caption="Nigerian skincare serum review", likes=500, comments=20)
        for i in range(20)
    ]
    q = qualify(p, posts, True)
    assert q.classification in {"A", "B", "C"}
    assert q.scores["nigeria"] >= 2
