"""
Test that the runtime handles nested domains: geo_em for every domain, post-processing on the innermost domain only
(issue #133)
"""

import os
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from wrfcloud.config import WrfConfig
from wrfcloud.config.domains import build_domains
from wrfcloud.config.namelists import make_wps_namelist_text, make_wrf_namelist_text
from wrfcloud.runtime.geogrid import GeoGrid
from wrfcloud.runtime.postproc import Derive, UPP
from wrfcloud.runtime.tools.domains import get_domain_count, get_innermost_domain

KANSAS = dict(south=37.0, north=40.0, west=-102.05, east=-94.6)


def _job(tmp_path, domains: int):
    """
    A job whose static directory holds the namelists for the given number of domains
    """
    resolution = {1: 10000, 2: 3333.3, 3: 1111.1}[domains]
    plan = build_domains(resolution_m=resolution, **KANSAS)
    static = tmp_path / 'static'
    static.mkdir()
    (static / 'namelist.input').write_text(make_wrf_namelist_text(plan, 'tropical'))
    (static / 'namelist.wps').write_text(make_wps_namelist_text(plan, 'tropical'))
    return SimpleNamespace(static_dir=str(static), wrf_dir=str(tmp_path / 'wrf'), derive_dir=str(tmp_path / 'derive'),
                           upp_dir=str(tmp_path / 'upp'), exists='skip')


@pytest.mark.parametrize('domains', [1, 2, 3])
def test_innermost_domain(tmp_path, domains):
    job = _job(tmp_path, domains)
    assert get_innermost_domain(job) == domains
    assert get_domain_count(os.path.join(job.static_dir, 'namelist.input')) == domains


def test_missing_namelist_means_one_domain(tmp_path):
    assert get_domain_count(str(tmp_path / 'nope')) == 1


def test_derive_only_the_innermost_domain(tmp_path):
    job = _job(tmp_path, 3)
    os.makedirs(job.wrf_dir)
    for domain in (1, 2, 3):
        for hour in (0, 1):
            (tmp_path / 'wrf' / f'wrfout_d{domain:02d}_2026-01-01_0{hour}:00:00').write_text('')
    job.exists = 'remove'
    derived = []
    with patch('wrfcloud.runtime.postproc.derive_fields',
               side_effect=lambda in_file, out_dir: derived.append(os.path.basename(in_file)) or in_file):
        assert Derive(job).run()
    assert sorted(derived) == ['wrfout_d03_2026-01-01_00:00:00', 'wrfout_d03_2026-01-01_01:00:00']


def test_upp_reads_the_innermost_domain(tmp_path):
    from datetime import datetime
    job = _job(tmp_path, 2)
    job.exists = 'remove'
    job.job_id = 'WTEST'
    job.start_dt = datetime(2026, 1, 1, 0)
    job.end_dt = datetime(2026, 1, 1, 0)
    job.output_freq_sec = 3600
    upp = UPP(job)
    with patch.object(UPP, '_get_files', return_value=True), patch.object(UPP, '_run_upp', return_value=False):
        upp.run()                       # stops after writing itag for the first hour
    itag = (tmp_path / 'upp' / 'fhr_000' / 'itag').read_text().splitlines()[0]
    assert itag == f'{job.wrf_dir}/wrfout_d02_2026-01-01_00:00:00'


def _geogrid(tmp_path, domains: int) -> GeoGrid:
    job = _job(tmp_path, domains)
    job.geogrid_dir = str(tmp_path / 'geogrid')
    job.configuration_name = 'kansas'
    job.wps_code_dir = str(tmp_path / 'wps')
    with patch.dict(os.environ, {'WRFCLOUD_BUCKET': 'bucket'}):
        geogrid = GeoGrid(job)
    geogrid.num_domains = domains
    return geogrid


def test_geogrid_is_skipped_only_when_every_domain_has_a_geo_em_file(tmp_path):
    geogrid = _geogrid(tmp_path, 3)
    static = tmp_path / 'static'
    assert not geogrid._all_geo_em_files_exist_local()
    (static / 'geo_em.d01.nc').write_text('')
    assert not geogrid._all_geo_em_files_exist_local()           # d02 and d03 are missing: run geogrid again
    (static / 'geo_em.d02.nc').write_text('')
    (static / 'geo_em.d03.nc').write_text('')
    assert geogrid._all_geo_em_files_exist_local()


def test_config_geo_em_keys_and_domain_count():
    plan = build_domains(resolution_m=1111.1, **KANSAS)
    config = WrfConfig({'name': 'kansas', 'wps_namelist': make_wps_namelist_text(plan, 'tropical')})
    assert config.domain_count == 3
    assert config.s3_key_geo_em == 'configurations/kansas/geo_em.d01.nc'
    assert config.s3_key_geo_em_domain(3) == 'configurations/kansas/geo_em.d03.nc'
    assert WrfConfig({'name': 'x', 'wps_namelist': '&share\n max_dom = 1\n/\n'}).domain_count == 1


def test_run_downloads_geo_em_for_every_domain(tmp_path):
    from unittest.mock import MagicMock
    from wrfcloud.runtime import run

    plan = build_domains(resolution_m=1111.1, **KANSAS)
    config = WrfConfig({'name': 'kansas', 'wps_namelist': make_wps_namelist_text(plan, 'tropical'),
                        'wrf_namelist': make_wrf_namelist_text(plan, 'tropical')})
    job = SimpleNamespace(static_dir=str(tmp_path / 'static'), configuration_name='kansas')
    s3 = MagicMock()
    # the file for domain 2 is not on S3 yet
    s3.download_file.side_effect = lambda bucket, key, file: (_ for _ in ()).throw(Exception()) if 'd02' in key else None
    with patch.object(run, 'get_config_from_system', return_value=config), \
            patch.object(run, 'get_aws_session') as session, patch.dict(os.environ, {'WRFCLOUD_BUCKET': 'bucket'}):
        session.return_value.client.return_value = s3
        run._load_model_configuration(job)
    keys = [call.args[1] for call in s3.download_file.call_args_list]
    assert keys == [f'configurations/kansas/geo_em.d0{n}.nc' for n in (1, 2, 3)]


@pytest.mark.parametrize('domains', [1, 3])
def test_only_the_innermost_domain_writes_history_files(tmp_path, domains, monkeypatch):
    # with a single value WRF writes wrfout files for the first domain only (the nests had no output).  Only the
    # innermost domain is post-processed, so it is the only one that writes history files.
    from wrfcloud.runtime.tools.make_wrf_namelist import make_wrf_namelist
    job = _job(tmp_path, domains)
    job.job_id = 'WTEST'
    for field, value in (('start_date', '2026-01-01_00:00:00'), ('end_date', '2026-01-01_06:00:00'),
                         ('start_year', '2026'), ('start_month', '01'), ('start_day', '01'), ('start_hour', '00'),
                         ('end_year', '2026'), ('end_month', '01'), ('end_day', '01'), ('end_hour', '06'),
                         ('run_hours', 6), ('input_freq_sec', 10800), ('output_freq_min', 60)):
        setattr(job, field, value)
    out = tmp_path / 'out'
    out.mkdir()
    monkeypatch.chdir(out)
    namelist = make_wrf_namelist(job)
    assert namelist['time_control']['history_interval'] == [0] * (domains - 1) + [60]
    assert len(namelist['time_control']['start_hour']) == domains


# --- the namelists are made from the saved settings when the job starts, so the domains can change after geogrid ran

def _prepared_geogrid(tmp_path, box: dict) -> GeoGrid:
    """
    A GeoGrid that has read a namelist.wps made for the box
    """
    geogrid = _geogrid(tmp_path, 3)
    plan = build_domains(resolution_m=1111.1, **box)
    (tmp_path / 'static' / 'namelist.wps').write_text(make_wps_namelist_text(plan, 'tropical'))
    (tmp_path / 'geogrid').mkdir()
    geogrid._update_and_write_namelist()
    return geogrid


def _s3_with_fingerprint(saved):
    from unittest.mock import MagicMock
    s3 = MagicMock()
    if saved is None:
        s3.get_object.side_effect = Exception('NoSuchKey')
    else:
        s3.get_object.return_value = {'Body': MagicMock(read=lambda: saved.encode())}
    return s3


def test_geo_em_files_are_stale_only_when_the_saved_fingerprint_differs(tmp_path):
    geogrid = _prepared_geogrid(tmp_path, KANSAS)
    same = geogrid._fingerprint()
    other = _prepared_geogrid(tmp_path / 'other', {**KANSAS, 'east': -90.0})._fingerprint() \
        if (tmp_path / 'other').mkdir() is None else None
    assert same != other
    for saved, stale in ((same, False), (other, True), (None, False)):    # no fingerprint: made before it existed
        with patch('wrfcloud.runtime.geogrid.get_aws_session') as session:
            session.return_value.client.return_value = _s3_with_fingerprint(saved)
            assert geogrid._geo_em_files_are_stale() is stale


def test_stale_geo_em_files_are_replaced_by_running_geogrid_again(tmp_path):
    geogrid = _prepared_geogrid(tmp_path, KANSAS)
    static = tmp_path / 'static'
    for domain in (1, 2, 3):
        (static / f'geo_em.d0{domain}.nc').write_text('old')
    with patch('wrfcloud.runtime.geogrid.get_aws_session') as session, \
            patch.object(geogrid, '_all_geo_em_files_exist_s3', return_value=True) as from_s3, \
            patch.object(geogrid, '_setup_geogrid'), patch.object(geogrid, '_get_input_file', return_value=True), \
            patch.object(geogrid, '_run_geogrid', return_value=True) as run_geogrid, \
            patch.object(geogrid, '_move_geo_em_to_static'), patch.object(geogrid, '_upload_geo_em_to_s3', return_value=True), \
            patch.object(geogrid, '_upload_fingerprint_to_s3', return_value=True) as save_fingerprint:
        session.return_value.client.return_value = _s3_with_fingerprint('fingerprint of different domains')
        assert geogrid.run()
    run_geogrid.assert_called_once()
    from_s3.assert_not_called()
    save_fingerprint.assert_called_once()
    assert not list(static.glob('geo_em.d*.nc'))


def test_run_fails_clearly_when_a_basic_configuration_cannot_make_its_namelists(tmp_path):
    from wrfcloud.log import ModelProcessError
    from wrfcloud.runtime import run
    config = WrfConfig({'name': 'kansas', 'mode': 'basic', 'basic': {}})
    config.build_basic()
    job = SimpleNamespace(static_dir=str(tmp_path / 'static'), configuration_name='kansas')
    with patch.object(run, 'get_config_from_system', return_value=config):
        with pytest.raises(ModelProcessError, match='namelists for configuration kansas'):
            run._load_model_configuration(job)
