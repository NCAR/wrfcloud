"""
Build namelist.wps and namelist.input for a basic-mode configuration from its nested domains.

These replace the templates that used to live in web/src/app/model-config/default-namelists.ts.  Dates are placeholders:
the runtime (make_wps_namelist / make_wrf_namelist) overwrites them for each job, and it expects one entry per domain
in every date list, so every per-domain list below has max_dom entries.
"""

import io
from collections import OrderedDict
from typing import Any, Dict, List

import f90nml

from wrfcloud.config.domains import DomainPlan

PROJECTIONS: Dict[str, str] = {'tropical': 'mercator', 'mid-latitude': 'lambert'}

# physics suites offered in the UI.  cumulus is switched off on grids finer than CUMULUS_OFF_BELOW_M (standard WRF
# practice: the convection is resolved), so only the coarse outer domains use the cumulus scheme.
PHYSICS_SUITES: Dict[str, Dict[str, int]] = {
    'tropical': {'mp_physics': 6, 'cu_physics': 16, 'ra_lw_physics': 4, 'ra_sw_physics': 4, 'bl_pbl_physics': 1,
                 'sf_sfclay_physics': 91, 'sf_surface_physics': 2},
    'convection-permitting': {'mp_physics': 8, 'cu_physics': 6, 'ra_lw_physics': 4, 'ra_sw_physics': 4,
                              'bl_pbl_physics': 2, 'sf_sfclay_physics': 2, 'sf_surface_physics': 2},
}
CUMULUS_OFF_BELOW_M: float = 4000.0

PLACEHOLDER_START: str = '2022-06-01_00:00:00'
PLACEHOLDER_END: str = '2022-06-02_00:00:00'


def _to_text(namelist: Dict[str, Dict[str, Any]]) -> str:
    """
    Format a dictionary of namelist sections as namelist text, keeping the sections in the order given.

    The order matters: WPS programs read the groups in sequence without rewinding (geogrid reads &share and then
    &geogrid), so &share has to come before &geogrid.  f90nml sorts the sections alphabetically unless it is given an
    OrderedDict.
    """
    buffer = io.StringIO()
    f90nml.Namelist(OrderedDict((name, OrderedDict(values)) for name, values in namelist.items())).write(buffer)
    return buffer.getvalue()


def make_wps_namelist_text(plan: DomainPlan, projection: str) -> str:
    """
    Create the text of namelist.wps
    :param plan: Nested domains from build_domains()
    :param projection: 'tropical' (mercator) or 'mid-latitude' (lambert)
    :return: Namelist text
    """
    count = len(plan.domains)
    first = plan.domains[0]
    return _to_text({
        'share': {
            'wrf_core': 'ARW',
            'max_dom': count,
            'start_date': [PLACEHOLDER_START] * count,
            'end_date': [PLACEHOLDER_END] * count,
            'interval_seconds': 10800,
        },
        'geogrid': {
            'parent_id': [domain.parent_id for domain in plan.domains],
            'parent_grid_ratio': [domain.parent_grid_ratio for domain in plan.domains],
            'i_parent_start': [domain.i_parent_start for domain in plan.domains],
            'j_parent_start': [domain.j_parent_start for domain in plan.domains],
            'e_we': [domain.e_we for domain in plan.domains],
            'e_sn': [domain.e_sn for domain in plan.domains],
            'geog_data_res': ['default'] * count,
            'dx': round(first.dx, 2),
            'dy': round(first.dx, 2),
            'map_proj': PROJECTIONS[projection],
            'ref_lat': round(plan.ref_lat, 4),
            'ref_lon': round(plan.ref_lon, 4),
            'truelat1': round(plan.ref_lat, 4),
            'truelat2': round(plan.ref_lat, 4),
            'stand_lon': round(plan.ref_lon, 4),
            # replaced at run time (geogrid.py)
            'geog_data_path': '/glade/work/wrfhelp/WPS_GEOG/',
        },
        'ungrib': {'out_format': 'WPS', 'prefix': 'FILE'},
        'metgrid': {'fg_name': 'FILE'},
    })


def make_wrf_namelist_text(plan: DomainPlan, physics_suite: str) -> str:
    """
    Create the text of namelist.input
    :param plan: Nested domains from build_domains()
    :param physics_suite: 'tropical' or 'convection-permitting'
    :return: Namelist text
    """
    count = len(plan.domains)
    domains: List = plan.domains
    physics = dict(PHYSICS_SUITES[physics_suite])
    cumulus = physics.pop('cu_physics')
    outer = domains[0]

    return _to_text({
        'time_control': {
            'run_days': 0, 'run_hours': 24, 'run_minutes': 0, 'run_seconds': 0,
            'start_year': [2022] * count, 'start_month': [6] * count, 'start_day': [1] * count,
            'start_hour': [0] * count,
            'end_year': [2022] * count, 'end_month': [6] * count, 'end_day': [2] * count, 'end_hour': [0] * count,
            'interval_seconds': 3600,
            'input_from_file': [True] * count,
            # only the innermost domain writes history files: it is the only one that is post-processed
            'history_interval': [0] * (count - 1) + [60],
            'frames_per_outfile': [1] * count,
            'restart': False,
            'restart_interval': 3600,
            'io_form_history': 2, 'io_form_restart': 2, 'io_form_input': 2, 'io_form_boundary': 2,
            'auxhist23_outname': 'auxhist23_d<domain>_<date>',
            'auxhist23_interval': [60] * count,
            'io_form_auxhist23': 2,
            'frames_per_auxhist23': [1] * count,
        },
        'domains': {
            # 6 * dx(km) seconds on the outermost domain; nests run at 1/3 of the parent's time step
            'time_step': int(6 * outer.dx / 1000),
            'time_step_fract_num': 0, 'time_step_fract_den': 1,
            'max_dom': count,
            'e_we': [domain.e_we for domain in domains],
            'e_sn': [domain.e_sn for domain in domains],
            'e_vert': [45] * count,
            'dzstretch_s': 1.1,
            'p_top_requested': 5000,
            'num_metgrid_levels': 34,
            'num_metgrid_soil_levels': 4,
            'dx': [round(domain.dx, 2) for domain in domains],
            'dy': [round(domain.dx, 2) for domain in domains],
            'grid_id': [domain.domain_id for domain in domains],
            'parent_id': [0 if domain.domain_id == 1 else domain.parent_id for domain in domains],
            'i_parent_start': [domain.i_parent_start for domain in domains],
            'j_parent_start': [domain.j_parent_start for domain in domains],
            'parent_grid_ratio': [domain.parent_grid_ratio for domain in domains],
            'parent_time_step_ratio': [domain.parent_grid_ratio for domain in domains],
            'feedback': 1,
            'smooth_option': 0,
        },
        # WRF applies a single value to the first domain only, and then complains that the physics options are not equal
        # for all domains, so every per-domain option has one entry for each domain
        'physics': {
            'mp_physics': [physics.pop('mp_physics')] * count,
            'cu_physics': [cumulus if domain.dx >= CUMULUS_OFF_BELOW_M else 0 for domain in domains],
            **{name: [value] * count for name, value in physics.items()},
            'radt': [15] * count, 'bldt': [0] * count, 'cudt': [0] * count,
            'icloud': 1, 'num_land_cat': 21,
            'sf_urban_physics': [0] * count,
            'fractional_seaice': 1,
        },
        'fdda': {},
        'dynamics': {
            'hybrid_opt': 2, 'w_damping': 0, 'diff_opt': [2] * count, 'km_opt': [4] * count,
            'diff_6th_opt': [0] * count, 'diff_6th_factor': [0.12] * count,
            'base_temp': 290.0, 'damp_opt': 3, 'zdamp': [5000.0] * count, 'dampcoef': [0.2] * count,
            'khdif': [0] * count, 'kvdif': [0] * count,
            'non_hydrostatic': [True] * count, 'moist_adv_opt': [1] * count, 'scalar_adv_opt': [1] * count,
            'gwd_opt': 1,
        },
        'bdy_control': {'spec_bdy_width': 5, 'specified': True},
        'diags': {
            'p_lev_diags': 1, 'num_press_levels': 5, 'press_levels': [92500, 85000, 50000, 30000, 20000],
            'use_tot_or_hyd_p': 1,
        },
        'grib2': {},
        'namelist_quilt': {'nio_tasks_per_group': 0, 'nio_groups': 1},
    })
