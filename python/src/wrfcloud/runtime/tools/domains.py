"""
Find out how many nested domains a job has.  Post-processing is done for the innermost domain only, because it is the
one the user drew; the outer domains only exist to downscale the input data properly.
"""

import os

import f90nml

from wrfcloud.jobs import WrfJob


def get_domain_count(namelist_wrf: str) -> int:
    """
    Read the number of domains from a namelist.input file
    :param namelist_wrf: Full path to namelist.input
    :return: Number of domains (1 if the file is missing or has no max_dom)
    """
    if not os.path.exists(namelist_wrf):
        return 1
    with open(namelist_wrf, encoding='utf-8') as namelist_file:
        max_dom = f90nml.read(namelist_file).get('domains', {}).get('max_dom', 1)
    return int(max_dom[0] if isinstance(max_dom, list) else max_dom)


def get_innermost_domain(job: WrfJob) -> int:
    """
    Get the number of the innermost domain of a job
    :param job: WRF job, whose configuration namelists are in its static directory
    :return: Domain number, 1 for a single domain
    """
    return get_domain_count(os.path.join(job.static_dir, 'namelist.input'))
