from dronesec.vision.bubble_reference import BubbleReference


def test_empty_reference_directory_is_optional(make_rt, tmp_path):
    assert make_rt().settings["mode"] == "sim"
    assert not BubbleReference(tmp_path / "absent").matches(None)


def test_reference_uses_toy_details_and_refreshes_local_photos(tmp_path):
    import pytest
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    matcher = BubbleReference(tmp_path)
    # Distinctive two-color textured fixture. The reference photo and query
    # have different backgrounds, sizes and object positions.
    toy = np.full((120, 170, 3), (30, 30, 30), np.uint8)
    cv2.rectangle(toy, (10, 12), (140, 72), (250, 175, 18), -1)
    cv2.rectangle(toy, (115, 28), (160, 82), (170, 35, 15), -1)
    cv2.rectangle(toy, (40, 57), (78, 107), (230, 160, 10), -1)
    for x in range(24, 114, 14):
        cv2.circle(toy, (x, 25 + x % 20), 4 + x % 3, (45, 45, 45), -1)
    cv2.putText(toy, "12", (26, 65), cv2.FONT_HERSHEY_SIMPLEX, .8, (235, 235, 235), 2)
    scene = np.full((240, 360, 3), (175, 175, 175), np.uint8)
    query = cv2.resize(toy, (136, 96))
    visible = np.any(query != 30, axis=2)
    scene[90:186, 150:286][visible] = query[visible]
    assert not matcher.matches(scene)
    enrolled = tmp_path / "unrelated-name.png"
    assert cv2.imwrite(str(enrolled), toy)
    assert matcher.matches(scene)
    plain = np.full_like(scene, (230, 170, 20))
    cv2.rectangle(plain, (30, 30), (90, 90), (170, 35, 15), -1)
    assert not matcher.matches(plain)
    enrolled.unlink()
    assert not matcher.matches(scene)
