from nametrawl.generator import keywords, normalize_label, parse_labels, rule_labels


def test_label_is_normalized_to_a_valid_dns_label() -> None:
    assert normalize_label("Brew Ly") == "brewly"
    assert normalize_label("coffee.com") == "coffee"
    assert normalize_label("-bad-") == "bad"
    assert normalize_label("é!") is None
    assert normalize_label("x" * 70) is None


def test_labels_are_read_from_a_json_array_inside_prose() -> None:
    text = 'Sure! Here you go:\n```json\n["Brewly", "bean hq", "brewly", "mug.io"]\n```'
    assert parse_labels(text) == ["brewly", "beanhq", "mug"]


def test_labels_are_read_line_by_line_without_json() -> None:
    text = "1. brewly\n2) beanhq\n- mugmate\nThis is a long sentence that is not a name"
    assert parse_labels(text) == ["brewly", "beanhq", "mugmate"]


def test_rule_labels_are_built_from_description_keywords() -> None:
    description = "A subscription service delivering eco-friendly coffee to remote workers"
    labels = rule_labels(description)

    assert "coffee" in keywords(description)
    assert "getcoffee" in labels
    assert len(labels) == len(set(labels))
    assert "getcoffee" not in rule_labels(description, avoid={"getcoffee"})
