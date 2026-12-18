# Trying the model configuration wizard without a deployed API

The Basic tab of the model configuration editor calls the `PreviewModelConfiguration` action, which the deployed API
only has once this branch is deployed. `stub_api.py` stands in for the API so the wizard can be tried locally. It runs the
real domain and namelist code from `python/src`; login accepts anything, and saved configurations live in memory until the
stub is stopped (two samples are loaded: `kansas_demo` in basic mode and `caribbean_6km`, an old namelist-only one).

1. Start the stub from the repository root (needs the Python dependencies of `python/src`, e.g. `pip install -e python/src`):

   ```
   PYTHONPATH=python/src python web/dev/stub_api.py
   ```

   It listens on `http://localhost:8765` and prints each request.

2. Point the web app at it. In `web/src/app/client-api.ts` temporarily change

   ```
   public static API_URL = 'https://' + HostConfig.API_HOSTNAME + '/v1/action';
   ```

   to

   ```
   public static API_URL = 'http://localhost:8765/v1/action';
   ```

   Do not commit this change (`git checkout web/src/app/client-api.ts` puts it back).

3. Start the web app (`npm start` in `web/`), open `http://localhost:4200`, log in with any email and password, open the
   model configurations page and create a configuration.

Things to try on the Basic tab:

- Step 1 has the lists (input data, resolution, projection, physics suite). Next: Draw Domain opens the map.
- Hold Ctrl (Cmd on a Mac) and drag on the map, or type North/South/East/West. Kansas: 37, 40, -102.05, -94.6.
- A box that is too small, too large or too narrow turns red with the server's message.
- North 84.5, South 83.3, West -100, East -90: the 10 km outer domain would pass 85 degrees, so it is drawn as a dashed
  red outline. West 176, East -178 crosses the International Date Line and is accepted.
- Download Namelists saves `namelist.wps` and `namelist.input` for the current choices.
- Save, and the configuration appears in the list; reopening it restores the settings.

The stub has no login rules, no storage and no other actions (they return empty successes), so it is only for this wizard.
