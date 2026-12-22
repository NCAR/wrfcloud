"""
Test the shared DataObject base class, and WrfConfig which uses it
"""

from typing import List

from wrfcloud.config import WrfConfig
from wrfcloud.dynamodb import DataObject


class Thing(DataObject):
    ALL_KEYS: List[str] = ['name', 'secret', 'color', 'kind']
    SANITIZE_KEYS: List[str] = ['secret']
    READ_ONLY: List[str] = ['kind']

    @property
    def kind(self) -> str:
        return 'thing'


def test_data_has_every_field():
    thing = Thing({'name': 'a', 'secret': 's', 'color': 'red'})
    assert thing.data == {'name': 'a', 'secret': 's', 'color': 'red', 'kind': 'thing'}


def test_sanitized_data_drops_the_sanitize_keys_and_leaves_the_object_alone():
    thing = Thing({'name': 'a', 'secret': 's'})
    assert 'secret' not in thing.sanitized_data
    assert thing.sanitized_data['name'] == 'a'
    assert thing.secret == 's' and 'secret' in thing.data


def test_read_only_fields_are_not_set_and_unknown_keys_are_ignored():
    thing = Thing({'name': 'a', 'kind': 'other', 'extra': 1})
    assert thing.kind == 'thing'
    assert not hasattr(thing, 'extra')


def test_update_changes_only_the_fields_given():
    thing = Thing({'name': 'a', 'color': 'red'})
    thing.update({'color': 'blue'})
    assert thing.name == 'a' and thing.color == 'blue'


def test_data_objects_inside_fields_become_dictionaries():
    class Box(DataObject):
        ALL_KEYS = ['one', 'many', 'named']
    box = Box({'one': Thing({'name': 'x'}), 'many': [Thing({'name': 'y'})], 'named': {'k': Thing({'name': 'z'})}})
    data = box.data
    assert data['one']['name'] == 'x' and data['many'][0]['name'] == 'y' and data['named']['k']['name'] == 'z'


def test_wrf_config_sanitized_data_has_no_s3_keys():
    config = WrfConfig({'name': 'kansas', 'wps_namelist': '&share\n/', 'wrf_namelist': '&domains\n/', 'cores': 8})
    assert isinstance(config, DataObject)
    assert {'s3_key_geo_em', 's3_key_wrf_namelist', 's3_key_wps_namelist'} <= set(config.data)
    sanitized = config.sanitized_data
    assert not set(WrfConfig.SANITIZE_KEYS) & set(sanitized)
    assert sanitized['name'] == 'kansas' and sanitized['cores'] == 8 and sanitized['mode'] == 'advanced'


def test_wrf_config_fields_missing_from_the_data_get_their_defaults():
    config = WrfConfig({'name': 'a', 'mode': 'basic', 'cores': 4, 's3_key_geo_em': 'ignored'})
    config.data = {'name': 'b'}
    assert config.name == 'b'
    assert config.mode == 'advanced' and config.basic is None
    assert config._cores == 0
    assert config.s3_key_geo_em == 'configurations/b/geo_em.d01.nc'


def test_wrf_config_update_keeps_the_other_fields():
    config = WrfConfig({'name': 'a', 'description': 'd', 'mode': 'basic'})
    config.update({'description': 'new'})
    assert (config.name, config.description, config.mode) == ('a', 'new', 'basic')
