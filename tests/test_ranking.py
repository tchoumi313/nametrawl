from nametrawl.ranking import pronounceability, score


def test_short_pronounceable_com_names_score_higher() -> None:
    assert pronounceability("brewly") > pronounceability("xkqzrt")
    assert score("brewly.com") > score("brewly.xyz")
    assert score("brewly.com") > score("my-coffee-123-shop.com")
