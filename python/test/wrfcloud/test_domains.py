"""
Test building nested domains from the box the user draws (issue #133)
"""

import pytest

from wrfcloud.config import domains
from wrfcloud.config.domains import build_domains

# Kansas, about 650 km x 340 km
KANSAS = dict(south=37.0, north=40.0, west=-102.05, east=-94.6)
# a box centered at 30N, about 130 km x 130 km
SMALL = dict(south=29.415, north=30.585, west=-100.67, east=-99.33)


def _check_nesting(plan) -> None:
    """
    Every nest is a valid WRF nest, centered in its parent, with at least the minimum buffer on each side
    """
    for nest in plan.domains[1:]:
        parent = plan.domains[nest.parent_id - 1]
        assert nest.parent_grid_ratio == 3
        assert nest.dx * 3 == pytest.approx(parent.dx)
        for points, parent_points, start in ((nest.e_we, parent.e_we, nest.i_parent_start),
                                             (nest.e_sn, parent.e_sn, nest.j_parent_start)):
            assert (points - 1) % 3 == 0
            covered = (points - 1) // 3
            buffer_low = start - 1
            buffer_high = (parent_points - 1) - buffer_low - covered
            assert buffer_low == buffer_high                    # centered
            assert domains.MIN_BUFFER_CELLS <= buffer_low <= domains.MAX_BUFFER_CELLS


@pytest.mark.parametrize('resolution,count', [(10000, 1), (3333.3, 2), (1111.1, 3), (3300, 2), (1100, 3)])
def test_domain_count_follows_resolution(resolution, count):
    plan = build_domains(resolution_m=resolution, **KANSAS)
    assert len(plan.domains) == count
    assert plan.domains[0].parent_grid_ratio == 1
    assert plan.domains[0].dx == pytest.approx(10000)


def test_kansas_at_1_1_km():
    plan = build_domains(resolution_m=1111.1, **KANSAS)
    assert plan.valid, plan.problems
    d01, d02, d03 = plan.domains
    assert (d01.dx, d02.dx, d03.dx) == pytest.approx((10000, 10000 / 3, 10000 / 9))
    # the user's box, about 648 x 333 km at 1.11 km
    assert d03.e_we == pytest.approx(583, abs=3)
    assert d03.e_sn == pytest.approx(301, abs=3)
    # each parent is at most about 1.5x its nest in km (1/6 buffer on each side), less when the buffer hits its maximum
    width_km = lambda d: (d.e_we - 1) * d.dx / 1000
    assert width_km(d02) / width_km(d03) < 1.6
    assert width_km(d01) / width_km(d02) < 1.6
    _check_nesting(plan)


def test_all_domains_share_the_center_of_the_box():
    plan = build_domains(resolution_m=1111.1, **KANSAS)
    assert plan.ref_lat == pytest.approx(38.5)
    assert plan.ref_lon == pytest.approx(-98.325)
    for domain in plan.domains:
        assert (domain.south + domain.north) / 2 == pytest.approx(plan.ref_lat)
        assert (domain.west + domain.east) / 2 == pytest.approx(plan.ref_lon)


def test_small_box_uses_the_minimum_buffer_not_one_sixth():
    plan = build_domains(resolution_m=1111.1, **SMALL)
    assert plan.valid, plan.problems
    for nest in plan.domains[1:]:
        assert nest.i_parent_start - 1 == domains.MIN_BUFFER_CELLS or nest.i_parent_start - 1 > domains.MIN_BUFFER_CELLS
    _check_nesting(plan)


def test_single_domain_at_10_km():
    plan = build_domains(south=30.0, north=40.0, west=-110.0, east=-98.0, resolution_m=10000)
    assert len(plan.domains) == 1
    only = plan.domains[0]
    assert (only.parent_id, only.parent_grid_ratio, only.i_parent_start, only.j_parent_start) == (1, 1, 1, 1)
    assert plan.inner is only


def test_box_too_small():
    plan = build_domains(south=37.0, north=37.5, west=-98.5, east=-98.0, resolution_m=1111.1)
    assert not plan.valid
    assert 'too small' in plan.problems[0].message
    assert plan.problems[0].domain_id == 3


def test_box_too_large():
    plan = build_domains(south=30.0, north=40.0, west=-112.0, east=-96.0, resolution_m=1111.1)
    assert not plan.valid
    assert any('too large' in problem.message for problem in plan.problems)


def test_box_too_narrow():
    # about 800 x 150 km at 3.3 km: within the size limits but 5:1
    plan = build_domains(south=37.0, north=38.35, west=-103.5, east=-94.5, resolution_m=3333.3)
    assert not plan.valid
    assert any('narrow' in problem.message for problem in plan.problems)


def test_outer_domain_past_85_degrees_names_the_domain():
    plan = build_domains(south=83.3, north=84.5, west=-100.0, east=-90.0, resolution_m=1111.1)
    problems = [p for p in plan.problems if 'latitude' in p.message]
    assert problems, plan.problems
    assert problems[0].domain_id == 1
    assert '10.0 km outer domain would extend past 85' in problems[0].message


def test_empty_box_is_a_problem_not_an_exception():
    plan = build_domains(south=30.0, north=30.0, west=-100.0, east=-99.0, resolution_m=1111.1)
    assert not plan.valid
    assert plan.domains == []


def test_resolutions_belong_to_the_data_source():
    assert domains.DATA_SOURCES['GFS'].resolutions_m == pytest.approx((10000, 10000 / 3, 10000 / 9))


def test_another_data_source_gets_its_own_resolutions(monkeypatch):
    # a finer source: 3 km outermost, two choices (3 km, 1 km)
    monkeypatch.setitem(domains.DATA_SOURCES, 'FINE', domains.DataSource('FINE', 3000.0, 2))
    plan = build_domains(resolution_m=1000, data_source='FINE', **KANSAS)
    assert [d.dx for d in plan.domains] == pytest.approx([3000, 1000])
    assert build_domains(resolution_m=3000, data_source='FINE', **KANSAS).domains[0].dx == pytest.approx(3000)


def test_unknown_data_source_is_an_error():
    with pytest.raises(KeyError):
        build_domains(resolution_m=1000, data_source='NOPE', **KANSAS)


# Fiji, about 640 km x 555 km, across the International Date Line: west > east means the box crosses it
FIJI = dict(south=-20.0, north=-15.0, west=176.0, east=-178.0)


def test_box_across_the_date_line():
    plan = build_domains(resolution_m=1111.1, **FIJI)
    assert plan.valid, plan.problems
    # the center is halfway across, on the 179 degrees east side
    assert plan.ref_lon == pytest.approx(179.0)
    assert plan.ref_lat == pytest.approx(-17.5)
    # 6 degrees of longitude at 17.5 degrees south is about 636 km: the same size as the equivalent box on the
    # other side of the world
    same_size = build_domains(resolution_m=1111.1, south=-20.0, north=-15.0, west=-3.0, east=3.0)
    assert plan.inner.e_we == same_size.inner.e_we
    assert plan.inner.e_sn == same_size.inner.e_sn
    _check_nesting(plan)


def test_domains_across_the_date_line_have_west_greater_than_east():
    plan = build_domains(resolution_m=1111.1, **FIJI)
    for domain in plan.domains:
        assert -180 <= domain.west <= 180 and -180 <= domain.east <= 180
        assert domain.west > domain.east                      # crosses the line
        assert domain.west < 179 < domain.east + 360          # and still contains the center
    # each outer domain is wider than the one inside it
    widths = [domain.east - domain.west + 360 for domain in plan.domains]
    assert widths == sorted(widths, reverse=True)


def test_box_on_one_side_of_the_date_line_is_unchanged():
    plan = build_domains(resolution_m=1111.1, south=-20.0, north=-15.0, west=170.0, east=176.0)
    assert plan.valid, plan.problems
    assert plan.ref_lon == pytest.approx(173.0)
    assert plan.domains[0].west < plan.domains[0].east


def test_equal_west_and_east_is_not_a_box():
    plan = build_domains(resolution_m=1111.1, south=-20.0, north=-15.0, west=100.0, east=100.0)
    assert not plan.valid


def test_domain_that_would_wrap_the_globe_is_a_problem(monkeypatch):
    monkeypatch.setattr(domains, 'MAX_POINTS', 100000)
    # a box almost all the way around the globe: even with the capped buffer the outer domains reach all the way around
    plan = build_domains(resolution_m=1111.1, south=-5.0, north=5.0, west=-179.9, east=179.9)
    assert any('all the way around the globe' in problem.message for problem in plan.problems)


def test_buffer_is_capped_for_large_domains():
    # Kansas is wide enough that 1/6 of the parent is more than the maximum: the east-west buffer is capped
    plan = build_domains(resolution_m=1111.1, **KANSAS)
    d02, d03 = plan.domains[1], plan.domains[2]
    assert d03.i_parent_start - 1 == domains.MAX_BUFFER_CELLS or d03.i_parent_start - 1 == domains.MAX_BUFFER_CELLS - 1
    # without the cap the 3.3 km domain would be about 1.5 x 583 / 3 ... much wider
    capped = d02.e_we
    uncapped = _uncapped_parent_points(d03.e_we)
    assert capped < uncapped


def _uncapped_parent_points(child_points: int) -> int:
    return round((child_points - 1) / 3 * 1.5) + 1


def test_buffer_cap_leaves_the_minimum_and_one_sixth_alone(monkeypatch):
    small = build_domains(resolution_m=1111.1, **SMALL)
    assert small.domains[2].i_parent_start - 1 == domains.MIN_BUFFER_CELLS
    monkeypatch.setattr(domains, 'MAX_BUFFER_CELLS', 1000)
    wide = build_domains(resolution_m=1111.1, **KANSAS)
    # with no cap the 3.3 km domain is about 1.5x its nest again
    assert wide.domains[1].e_we == pytest.approx(_uncapped_parent_points(wide.domains[2].e_we), abs=4)
