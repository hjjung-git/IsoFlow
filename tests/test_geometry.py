from isoflow.geometry import AXIS_VEC, classify_direction, project, segments_intersect


def test_projection_matches_axis_table():
    for name, v in AXIS_VEC.items():
        x, y = project(v, 10)
        axis, err = classify_direction(x, y)
        assert axis == name and err < 0.01


def test_classify_tolerates_small_angle_error():
    axis, err = classify_direction(0.9, 0.48)   # +X 근처
    assert axis == "+X" and err < 3


def test_segments_intersect_ignores_shared_end():
    assert segments_intersect((0, 0), (10, 10), (0, 10), (10, 0))
    assert not segments_intersect((0, 0), (10, 0), (10, 0), (10, 10))
