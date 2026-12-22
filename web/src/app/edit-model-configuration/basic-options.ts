/**
 * The choices offered in basic mode.  They must match the server (python/src/wrfcloud/config/domains.py DATA_SOURCES and
 * namelists.py PROJECTIONS / PHYSICS_SUITES): the server rejects anything it does not know.
 */

export interface ResolutionOption
{
  label: string;
  meters: number;
}

export interface DataSourceOption
{
  name: string;
  label: string;
  description: string;
  resolutions: Array<ResolutionOption>;
}

export interface NamedOption
{
  value: string;
  label: string;
  description: string;
}


/**
 * Input data sources.  Each one has its own resolution choices, from the coarsest (the outermost domain) to the finest
 * (the box the user draws).  Add a source here when the server gets one.
 */
export const DATA_SOURCES: Array<DataSourceOption> = [
  {
    name: 'GFS',
    label: 'GFS',
    description: 'NOAA Global Forecast System, 0.25 degree',
    resolutions: [
      {label: '10 km', meters: 10000},
      {label: '3.3 km', meters: 10000 / 3},
      {label: '1.1 km', meters: 10000 / 9},
    ],
  },
];


export const PROJECTIONS: Array<NamedOption> = [
  {value: 'tropical', label: 'Tropical (Mercator)', description: 'For areas in the tropics'},
  {value: 'mid-latitude', label: 'Mid-latitude (Lambert)', description: 'For areas in the mid-latitudes'},
];


export const PHYSICS_SUITES: Array<NamedOption> = [
  {
    value: 'convection-permitting',
    label: 'Convection-permitting',
    description: 'Thompson microphysics, Tiedtke cumulus (coarse domain only), MYJ boundary layer',
  },
  {
    value: 'tropical',
    label: 'Tropical',
    description: 'WSM6 microphysics, new Tiedtke cumulus (coarse domain only), YSU boundary layer',
  },
];


export const DEFAULT_BASIC = {
  input_model: DATA_SOURCES[0].name,
  resolution: DATA_SOURCES[0].resolutions[DATA_SOURCES[0].resolutions.length - 1].meters,
  projection: PROJECTIONS[1].value,
  physics_suite: PHYSICS_SUITES[0].value,
};


/**
 * Get a data source by name
 */
export function getDataSource(name: string): DataSourceOption
{
  return DATA_SOURCES.find(source => source.name === name) ?? DATA_SOURCES[0];
}


/**
 * Find the resolution of a data source nearest to a value in meters (the stored value may be rounded)
 */
export function nearestResolution(source: DataSourceOption, meters: number): number
{
  return source.resolutions.reduce((best, option) =>
    Math.abs(option.meters - meters) < Math.abs(best.meters - meters) ? option : best).meters;
}
