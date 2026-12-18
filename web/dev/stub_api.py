"""
Local stand-in for the WRF Cloud API, to look at the model configuration wizard in a browser without deploying anything.

It runs the real Python code for the domain rules and namelists (PreviewModelConfiguration, WrfConfig.build_basic), and
fakes the rest: login accepts any email and password, and configurations are kept in memory only.  See README.md.

Run from the repository root:
    PYTHONPATH=python/src python web/dev/stub_api.py
"""
import base64
import json
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

from wrfcloud.api.actions import PreviewModelConfiguration
from wrfcloud.config import WrfConfig

KANSAS_BASIC = {'input_model': 'GFS', 'resolution': 1111.11, 'projection': 'mid-latitude',
                'physics_suite': 'convection-permitting',
                'domain': {'south': 37.0, 'north': 40.0, 'west': -102.05, 'east': -94.6}}
OLD_WPS = "&share\n wrf_core = 'ARW',\n max_dom = 1\n/\n&geogrid\n e_we = 700,\n e_sn = 500,\n dx = 6000,\n dy = 6000,\n ref_lat = 19.0,\n ref_lon = -75.0,\n map_proj = 'mercator',\n/\n"
OLD_WRF = "&domains\n max_dom = 1,\n e_we = 700,\n e_sn = 500,\n/\n"

CONFIGS = {}
for data in (
    {'name': 'kansas_demo', 'description': 'Basic mode, saved', 'mode': 'basic', 'basic': KANSAS_BASIC, 'cores': 0},
    {'name': 'caribbean_6km', 'description': 'Old configuration (advanced, namelists only)',
     'wps_namelist': OLD_WPS, 'wrf_namelist': OLD_WRF, 'cores': 0},
):
    config = WrfConfig(data)
    config.build_basic()
    CONFIGS[config.name] = config

USER = {'email': 'demo@example.com', 'full_name': 'Demo User', 'role_id': 'maintainer', 'active': True}


def fake_jwt() -> str:
    payload = base64.urlsafe_b64encode(json.dumps({'email': USER['email'], 'expires': int(time.time()) + 86400}).encode()).decode()
    return f'x.{payload}.x'


def sanitized(config: WrfConfig) -> dict:
    data = config.sanitized_data
    data['id'] = config.name
    return data


def save(request: dict, must_exist: bool):
    config = WrfConfig(request['model_config'])
    _, messages = config.build_basic()
    if messages:
        return {'ok': False, 'errors': messages}
    if (config.name in CONFIGS) != must_exist:
        return {'ok': False, 'errors': ['The configuration name is already in use. Please choose a unique name.'
                                        if not must_exist else 'The configuration does not exist and cannot be updated.']}
    CONFIGS[config.name] = config
    return {'ok': True, 'data': {'model_config': sanitized(config)}}


def handle(body: dict) -> dict:
    action, data = body.get('action'), body.get('data', {})
    if action == 'Login':
        return {'ok': True, 'data': {'jwt': fake_jwt(), 'refresh': 'r', 'user': USER}}
    if action == 'WhoAmI':
        return {'ok': True, 'data': {'user': USER}}
    if action == 'ListModelConfigurations':
        return {'ok': True, 'data': {'model_configs': [sanitized(c) for c in CONFIGS.values()]}}
    if action == 'PreviewModelConfiguration':
        act = PreviewModelConfiguration('ref', request=data)
        ok = act.run()
        return {'ok': ok, 'errors': act.errors, 'data': act.response}
    if action == 'AddModelConfiguration':
        return save(data, False)
    if action == 'UpdateModelConfiguration':
        return save(data, True)
    if action == 'DeleteModelConfiguration':
        CONFIGS.pop(data['configuration_name'], None)
        return {'ok': True, 'data': {}}
    if action == 'ListJobs':
        return {'ok': True, 'data': {'jobs': []}}
    return {'ok': True, 'data': {}}


class Handler(BaseHTTPRequestHandler):
    def _cors(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.send_header('Access-Control-Allow-Methods', 'POST, OPTIONS')

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        try:
            response = handle(body)
        except Exception as e:  # show the problem in the browser instead of hanging
            response = {'ok': False, 'errors': [f'stub error: {e}']}
        print(body.get('action'), '->', response.get('ok'), response.get('errors') or '', flush=True)
        payload = json.dumps(response).encode()
        self.send_response(200)
        self._cors()
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


if __name__ == '__main__':
    print('stub API on http://localhost:8765', flush=True)
    HTTPServer(('127.0.0.1', 8765), Handler).serve_forever()
