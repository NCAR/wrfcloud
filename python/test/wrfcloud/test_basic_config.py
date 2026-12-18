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
