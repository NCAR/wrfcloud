"""
Test namelist generation from nested domains (issue #133)
"""

import f90nml

from wrfcloud.config.domains import build_domains
from wrfcloud.config.namelists import make_wps_namelist_text, make_wrf_namelist_text

KANSAS = dict(south=37.0, north=40.0, west=-102.05, east=-94.6)


def _per_domain_lists(section: dict, count: int) -> None:
    """
    The runtime indexes the date lists by domain, so they must have one entry per domain
    """
    for key, value in section.items():
        if isinstance(value, list) and key in ('start_date', 'end_date', 'start_year', 'start_month', 'start_day',
                                               'start_hour', 'end_year', 'end_month', 'end_day', 'end_hour', 'e_we',
                                               'e_sn', 'dx', 'dy', 'grid_id', 'parent_id', 'i_parent_start',
                                               'j_parent_start', 'parent_grid_ratio', 'parent_time_step_ratio'):
            assert len(value) == count, key


def test_wps_namelist_three_domains():
    plan = build_domains(resolution_m=1111.1, **KANSAS)
    nml = f90nml.reads(make_wps_namelist_text(plan, 'mid-latitude'))
    assert nml['share']['max_dom'] == 3
    _per_domain_lists(nml['share'], 3)
    _per_domain_lists(nml['geogrid'], 3)
    assert nml['geogrid']['map_proj'] == 'lambert'
    assert nml['geogrid']['parent_id'] == [1, 1, 2]
    assert nml['geogrid']['parent_grid_ratio'] == [1, 3, 3]
    assert nml['geogrid']['e_we'] == [d.e_we for d in plan.domains]
    assert nml['geogrid']['dx'] == 10000
    assert nml['geogrid']['ref_lat'] == 38.5


def test_wps_projection_names():
    plan = build_domains(resolution_m=10000, south=10.0, north=20.0, west=-80.0, east=-68.0)
    assert f90nml.reads(make_wps_namelist_text(plan, 'tropical'))['geogrid']['map_proj'] == 'mercator'


def test_wrf_namelist_three_domains():
    plan = build_domains(resolution_m=1111.1, **KANSAS)
    nml = f90nml.reads(make_wrf_namelist_text(plan, 'convection-permitting'))
    assert nml['domains']['max_dom'] == 3
    for section in ('time_control', 'domains'):
        _per_domain_lists(nml[section], 3)
    assert nml['domains']['time_step'] == 60                      # 6 * 10 km on the outermost domain
    assert nml['domains']['parent_id'] == [0, 1, 2]               # WRF: the outermost domain has parent 0
    assert nml['domains']['grid_id'] == [1, 2, 3]
    assert nml['domains']['parent_time_step_ratio'] == [1, 3, 3]
    assert nml['domains']['dx'] == [10000, 3333.33, 1111.11]
    assert nml['time_control']['auxhist23_outname'] == 'auxhist23_d<domain>_<date>'


def test_cumulus_only_on_coarse_domain():
    plan = build_domains(resolution_m=1111.1, **KANSAS)
    nml = f90nml.reads(make_wrf_namelist_text(plan, 'tropical'))
    assert nml['physics']['cu_physics'] == [16, 0, 0]
    assert nml['physics']['mp_physics'] == [6, 6, 6]
    nml = f90nml.reads(make_wrf_namelist_text(plan, 'convection-permitting'))
    assert nml['physics']['cu_physics'] == [6, 0, 0]
    assert nml['physics']['bl_pbl_physics'] == [2, 2, 2]


def test_single_domain_keeps_cumulus():
    plan = build_domains(resolution_m=10000, south=10.0, north=20.0, west=-80.0, east=-68.0)
    nml = f90nml.reads(make_wrf_namelist_text(plan, 'tropical'))
    assert nml['domains']['max_dom'] == 1
    assert nml['physics']['cu_physics'] in (16, [16])


def _groups(text: str) -> list:
    return [line[1:].strip() for line in text.splitlines() if line.startswith('&')]


def test_wps_groups_are_in_the_order_the_wps_programs_read_them():
    # geogrid.exe reads &share then &geogrid without rewinding: with &geogrid first it hits end-of-file
    plan = build_domains(resolution_m=1111.1, **KANSAS)
    assert _groups(make_wps_namelist_text(plan, 'mid-latitude')) == ['share', 'geogrid', 'ungrib', 'metgrid']


def test_wrf_groups_are_in_the_usual_order():
    plan = build_domains(resolution_m=1111.1, **KANSAS)
    assert _groups(make_wrf_namelist_text(plan, 'tropical')) == [
        'time_control', 'domains', 'physics', 'fdda', 'dynamics', 'bdy_control', 'diags', 'grib2', 'namelist_quilt']


PER_DOMAIN_PHYSICS = ['mp_physics', 'cu_physics', 'ra_lw_physics', 'ra_sw_physics', 'bl_pbl_physics',
                      'sf_sfclay_physics', 'sf_surface_physics', 'radt', 'bldt', 'cudt', 'sf_urban_physics']
PER_DOMAIN_DYNAMICS = ['diff_opt', 'km_opt', 'diff_6th_opt', 'diff_6th_factor', 'zdamp', 'dampcoef', 'khdif', 'kvdif',
                       'non_hydrostatic', 'moist_adv_opt', 'scalar_adv_opt']


def test_physics_and_dynamics_options_have_one_value_per_domain():
    # real.exe stops with "sf_sfclay_physics must be equal for all domains" if only the first domain is given
    for resolution, count in ((10000, 1), (3333.3, 2), (1111.1, 3)):
        plan = build_domains(resolution_m=resolution, **KANSAS)
        nml = f90nml.reads(make_wrf_namelist_text(plan, 'convection-permitting'))
        for name in PER_DOMAIN_PHYSICS:
            assert len(_as_list(nml['physics'][name])) == count, name
        for name in PER_DOMAIN_DYNAMICS:
            assert len(_as_list(nml['dynamics'][name])) == count, name
        # the same scheme on every domain (cumulus is the one allowed to differ)
        for name in ('ra_lw_physics', 'ra_sw_physics', 'bl_pbl_physics', 'sf_sfclay_physics', 'sf_surface_physics'):
            assert len(set(_as_list(nml['physics'][name]))) == 1


def _as_list(value) -> list:
    return value if isinstance(value, list) else [value]


def test_only_the_innermost_domain_writes_history_files():
    plan = build_domains(resolution_m=1111.1, **KANSAS)
    nml = f90nml.reads(make_wrf_namelist_text(plan, 'tropical'))
    assert nml['time_control']['history_interval'] == [0, 0, 60]
