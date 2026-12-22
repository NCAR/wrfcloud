"""
Test basic-mode model configurations and the preview action (issue #133)
"""

import copy

import f90nml
import pytest

from wrfcloud.api.actions import PreviewModelConfiguration
from wrfcloud.config import WrfConfig

BASIC = {
    'input_model': 'GFS',
    'resolution': 1111.11,
    'projection': 'mid-latitude',
    'physics_suite': 'convection-permitting',
    'domain': {'south': 37.0, 'north': 40.0, 'west': -102.05, 'east': -94.6},
}


def _config(**changes) -> WrfConfig:
    basic = copy.deepcopy(BASIC)
    basic.update(changes)
    return WrfConfig({'name': 'kansas', 'description': 'test', 'mode': 'basic', 'basic': basic})


def test_old_configuration_is_advanced_mode():
    config = WrfConfig({'name': 'old', 'wps_namelist': '&share\n/', 'wrf_namelist': '&domains\n/'})
    assert config.mode == 'advanced'
    assert config.build_basic() == (None, [])
    assert 'basic' not in config.data


def test_basic_builds_both_namelists():
    config = _config()
    plan, messages = config.build_basic()
    assert messages == []
    assert len(plan.domains) == 3
    assert f90nml.reads(config.wps_namelist)['share']['max_dom'] == 3
    assert f90nml.reads(config.wrf_namelist)['domains']['max_dom'] == 3
    assert config.data['basic'] == config.basic
    assert config.data['mode'] == 'basic'


def test_domain_center_and_size_are_the_innermost_domain():
    config = _config()
    plan, _ = config.build_basic()
    inner = plan.inner
    assert config.domain_center.latitude == pytest.approx(38.5)
    assert config.domain_size[0] == pytest.approx(inner.e_we * inner.dx, rel=0.01)
    assert config.domain_size[1] == pytest.approx(inner.e_sn * inner.dx, rel=0.01)


def test_cores_use_all_domains():
    config = _config()
    config.build_basic()
    assert 1 <= config.cores <= 96


def test_problem_with_the_box_is_reported_with_its_domain():
    config = _config(domain={'south': 37.0, 'north': 37.5, 'west': -98.5, 'east': -98.0})
    plan, messages = config.build_basic()
    assert messages and 'too small' in messages[0]
    assert plan.problems[0].domain_id == 3
    assert config.wps_namelist is None


@pytest.mark.parametrize('field,value,text', [
    ('input_model', 'ICON', 'Unknown input model'),
    ('resolution', 4000, 'not available'),
    ('projection', 'polar', 'Unknown projection'),
    ('physics_suite', 'custom', 'Unknown physics suite'),
    ('domain', {'south': 'a', 'north': 40, 'west': -102, 'east': -94}, 'must be numbers'),
    ('domain', {'south': 37}, 'south, north, west and east'),
])
def test_bad_choices_are_rejected(field, value, text):
    plan, messages = _config(**{field: value}).build_basic()
    assert any(text in message for message in messages), messages


def test_missing_choice_is_rejected():
    basic = copy.deepcopy(BASIC)
    basic.pop('projection')
    config = WrfConfig({'name': 'x', 'mode': 'basic', 'basic': basic})
    assert 'projection' in config.build_basic()[1][0]


def _preview(model_config: dict) -> PreviewModelConfiguration:
    action = PreviewModelConfiguration('ref', request={'model_config': model_config})
    assert action.run()
    return action


def test_preview_returns_domains_and_namelists():
    action = _preview({'name': 'kansas', 'mode': 'basic', 'basic': BASIC})
    assert action.response['problems'] == []
    assert [d['domain_id'] for d in action.response['domains']] == [1, 2, 3]
    assert 'max_dom' in action.response['wps_namelist']
    assert 'max_dom' in action.response['wrf_namelist']
    assert action.response['cores'] >= 1


def test_preview_reports_problems_with_the_outer_domain_to_draw():
    basic = copy.deepcopy(BASIC)
    basic['domain'] = {'south': 83.3, 'north': 84.5, 'west': -100.0, 'east': -90.0}
    action = _preview({'name': 'arctic', 'mode': 'basic', 'basic': basic})
    problem = action.response['problems'][0]
    assert problem['domain_id'] == 1
    assert 'outer domain would extend past 85' in problem['message']
    assert 'wps_namelist' not in action.response
    assert len(action.response['domains']) == 3         # the UI draws the offending one


def test_preview_rejects_advanced_mode():
    action = PreviewModelConfiguration('ref', request={'model_config': {'name': 'x', 'mode': 'advanced'}})
    assert not action.run()


def test_dynamodb_update_expressions_use_placeholders_for_attribute_names():
    # "mode" is a DynamoDB reserved word: using it directly in an update expression is rejected by DynamoDB
    from wrfcloud.dynamodb import DynamoDao
    dao = DynamoDao('table', ['name'])
    data = {'name': 'kansas', 'mode': 'basic', 'description': 'x', 'cores': None}
    assert dao._make_update_expression(data) == 'SET #mode = :mode, #description = :description'
    assert dao._make_remove_expression(data) == 'REMOVE #cores'
    assert dao._make_expression_attribute_names(data, remove=False) == {'#mode': 'mode', '#description': 'description'}
    assert dao._make_expression_attribute_names(data, remove=True) == {'#cores': 'cores'}
    assert set(dao._make_expression_attribute_values(data)) == {':mode', ':description'}


# --- basic configurations store the recipe, not the namelists ---

def _dao():
    """
    A ConfigDao that does not need AWS: DynamoDB and S3 are replaced by mocks
    """
    import os
    from unittest.mock import patch
    from wrfcloud.config.config_dao import ConfigDao
    with patch.dict(os.environ, {'CONFIG_TABLE_NAME': 'table', 'WRFCLOUD_BUCKET': 'bucket'}):
        return ConfigDao()


def test_basic_configuration_is_saved_without_namelists():
    from unittest.mock import patch
    dao = _dao()
    config = _config()
    config.build_basic()
    with patch.object(dao, '_save_namelist') as save, patch.object(dao, '_delete_namelist', return_value=True), \
            patch('wrfcloud.dynamodb.DynamoDao.put_item', return_value=True) as put, \
            patch('wrfcloud.dynamodb.DynamoDao.update_item', return_value=True) as update:
        assert dao.add_config(config)
        assert dao.update_config(config)
    save.assert_not_called()
    for stored in (put.call_args.args[0], update.call_args.args[0]):
        assert stored['mode'] == 'basic' and stored['basic'] == BASIC
        assert not {'wps_namelist', 'wrf_namelist', 'domain_center', 'domain_size'} & set(stored)


def test_updating_to_basic_removes_the_namelists_of_an_advanced_configuration():
    from unittest.mock import patch
    dao = _dao()
    with patch.object(dao, '_delete_namelist', return_value=True) as delete, \
            patch('wrfcloud.dynamodb.DynamoDao.update_item', return_value=True):
        assert dao.update_config(_config())
    assert [call.args[0] for call in delete.call_args_list] == [
        'configurations/kansas/namelist.input', 'configurations/kansas/namelist.wps']


def test_advanced_configuration_still_saves_its_namelists():
    from unittest.mock import patch
    dao = _dao()
    config = WrfConfig({'name': 'old', 'wps_namelist': '&share\n/', 'wrf_namelist': '&domains\n/'})
    with patch.object(dao, '_save_namelist', return_value=True) as save, \
            patch('wrfcloud.dynamodb.DynamoDao.put_item', return_value=True) as put:
        assert dao.add_config(config)
    assert [call.args[0] for call in save.call_args_list] == [
        'configurations/old/namelist.input', 'configurations/old/namelist.wps']
    assert 'wps_namelist' not in put.call_args.args[0]


def test_loading_a_basic_configuration_makes_the_namelists_from_the_current_code():
    from unittest.mock import patch
    from wrfcloud.config import namelists
    dao = _dao()
    stored = {'name': 'kansas', 'description': 'x', 'mode': 'basic', 'basic': BASIC, 'cores': 0}
    # the saved record has no namelists, and S3 is never asked for them
    with patch('wrfcloud.dynamodb.DynamoDao.get_item', return_value=copy.deepcopy(stored)), \
            patch.object(dao, '_load_namelist') as load:
        before = dao.get_config_by_name('kansas')
        # the system changes after the configuration was saved: the tropical suite now uses a different scheme
        with patch.dict(namelists.PHYSICS_SUITES['tropical'], {'mp_physics': 10}), \
                patch.dict(namelists.PHYSICS_SUITES, {'convection-permitting': namelists.PHYSICS_SUITES['tropical']}):
            after = dao.get_config_by_name('kansas')
    load.assert_not_called()
    assert f90nml.reads(before.wrf_namelist)['physics']['mp_physics'][0] == 8
    assert f90nml.reads(after.wrf_namelist)['physics']['mp_physics'][0] == 10


def test_loading_all_configurations_mixes_generated_and_stored_namelists():
    from unittest.mock import patch
    dao = _dao()
    items = [{'name': 'kansas', 'mode': 'basic', 'basic': BASIC}, {'name': 'old', 'wps_namelist': 'x'}]
    with patch('wrfcloud.dynamodb.DynamoDao.get_all_items', return_value=items), \
            patch.object(dao, '_load_namelist') as load:
        configs = dao.get_all_configs()
    assert [call.args[1] for call in load.call_args_list] == [
        'configurations/old/namelist.input', 'configurations/old/namelist.wps']
    assert f90nml.reads(configs[0].wps_namelist)['share']['max_dom'] == 3


def test_basic_configuration_that_is_no_longer_valid_has_no_namelists():
    from unittest.mock import patch
    dao = _dao()
    bad = {'name': 'kansas', 'mode': 'basic', 'basic': {**BASIC, 'physics_suite': 'retired-suite'}}
    with patch('wrfcloud.dynamodb.DynamoDao.get_item', return_value=bad):
        config = dao.get_config_by_name('kansas')
    assert config.wps_namelist is None and config.wrf_namelist is None
