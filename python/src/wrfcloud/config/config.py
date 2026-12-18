import math
import copy
import re
from typing import List, Tuple, Union
from collections import namedtuple

import f90nml
from wrfcloud.config.domains import DATA_SOURCES, DomainPlan, build_domains
from wrfcloud.config.namelists import PHYSICS_SUITES, PROJECTIONS, make_wps_namelist_text, make_wrf_namelist_text
from wrfcloud.jobs import LatLonPoint
from wrfcloud.log import Logger


class WrfConfig:
    """
    Class to contain data representing a WRF model configuration
    """
    # list of all fields supported
    ALL_KEYS: List[str] = ['name', 'description', 'mode', 'basic', 'wrf_namelist', 'wps_namelist', 'cores',
                           's3_key_geo_em', 's3_key_wrf_namelist', 's3_key_wps_namelist']

    # configuration modes: advanced uses namelists provided by the user, basic builds them from the choices in `basic`
    MODE_BASIC: str = 'basic'
    MODE_ADVANCED: str = 'advanced'

    # fields of the `basic` dictionary
    BASIC_KEYS: List[str] = ['input_model', 'resolution', 'projection', 'physics_suite', 'domain']
    DOMAIN_KEYS: List[str] = ['south', 'north', 'west', 'east']

    # list of fields to remove from the data
    SANITIZE_KEYS: List[str] = ['s3_key_geo_em', 's3_key_wrf_namelist', 's3_key_wps_namelist']

    # define a Domain type to store grid dimensions of a domain
    Domain = namedtuple('Domain', 'nx ny')

    def __init__(self, data: dict = None):
        """
        Initialize the data values
        """
        self.log: Logger = Logger(self.__class__.__name__)
        self.name: Union[str, None] = None
        self.description: Union[str, None] = None
        self.wrf_namelist: Union[str, None] = None
        self.wps_namelist: Union[str, None] = None
        self.mode: str = WrfConfig.MODE_ADVANCED
        self.basic: Union[dict, None] = None
        self._domain_center: Union[LatLonPoint, None] = None
        self._domain_size_ew_meters: Union[int, None] = None
        self._domain_size_ns_meters: Union[int, None] = None
        self._cores: int = 0

        if data:
            self.data = data

    @property
    def data(self) -> dict:
        """
        Get the data from this object represented as a dictionary
        :return: Data from this object represented as a dictionary
        """
        return {
            'name': self.name,
            'description': self.description,
            'mode': self.mode,
            's3_key_geo_em': self.s3_key_geo_em,
            's3_key_wrf_namelist': self.s3_key_wrf_namelist,
            's3_key_wps_namelist': self.s3_key_wps_namelist,
            'wrf_namelist': self.wrf_namelist,
            'wps_namelist': self.wps_namelist,
            'domain_center': self.domain_center.data if self.domain_center is not None else None,
            'domain_size': self.domain_size if self.domain_size is not None else None,
            'cores': self._cores,
            **({'basic': self.basic} if self.basic is not None else {})
        }

    @data.setter
    def data(self, data: dict) -> None:
        """
        Set the object's internal data values to match provided values in the dictionary
        :param data: New values for the object
        """
        self.name = data['name'] if 'name' in data else None
        self.description = data['description'] if 'description' in data else None
        # configurations saved before basic mode existed have only namelists, which is advanced mode
        self.mode = data['mode'] if 'mode' in data else WrfConfig.MODE_ADVANCED
        self.basic = data['basic'] if 'basic' in data else None
        self.wrf_namelist = data['wrf_namelist'] if 'wrf_namelist' in data else None
        self.wps_namelist = data['wps_namelist'] if 'wps_namelist' in data else None
        self.domain_center = LatLonPoint(data['domain_center']) if 'domain_center' in data else None
        self.domain_size = data['domain_size'] if 'domain_size' in data else None
        self.cores = data['cores'] if 'cores' in data else 0

    @property
    def sanitized_data(self) -> Union[dict, None]:
        """
        Remove any fields that should not be passed back to the user client
        :return: Data dictionary with some fields redacted
        """
        # get a copy of the data dictionary
        data = copy.deepcopy(self.data)

        try:
            # remove all the fields that should not be returned to the user
            for field in self.SANITIZE_KEYS:
                if field in data:
                    data.pop(field)
        except Exception as e:
            self.log.error('Failed to sanitize WRF configuration data', e)
            return None
        return data

    @property
    def s3_key_wrf_namelist(self) -> str:
        """
        Get the S3 key for the wrf namelist
        :return: S3 key
        """
        return f'configurations/{self.name}/namelist.input'

    @property
    def s3_key_wps_namelist(self) -> str:
        """
        Get the S3 key for the wps namelist
        :return: S3 key
        """
        return f'configurations/{self.name}/namelist.wps'

    @property
    def s3_key_geo_em(self) -> str:
        """
        Get the S3 key for the geo grid file
        :return: S3 key
        """
        return f'configurations/{self.name}/geo_em.d01.nc'

    def s3_key_geo_em_domain(self, domain: int) -> str:
        """
        Get the S3 key for the geo grid file of one domain
        :param domain: Domain number, 1 is the outermost domain
        :return: S3 key
        """
        return f'configurations/{self.name}/geo_em.d{domain:02d}.nc'

    @property
    def domain_count(self) -> int:
        """
        Get the number of domains, from max_dom in the WPS namelist
        :return: Number of domains (1 if it cannot be read)
        """
        try:
            max_dom = f90nml.reads(self.wps_namelist).get('share', {}).get('max_dom', 1)
            return int(max_dom[0] if isinstance(max_dom, list) else max_dom)
        except Exception as e:
            self.log.error('Failed to read max_dom from namelist.wps', e)
            return 1

    @property
    def cores(self) -> int:
        """
        Get the number of compute cores
        :return: Number of compute cores to use, or <= 0 to calculate number automatically
        """
        return self._calculate_optimal_core_count() if self._cores <= 0 else self._cores

    @cores.setter
    def cores(self, core_count: int) -> None:
        """
        Set the number of cores
        :param core_count: Number of cores to use
        """
        self._cores = core_count

    @property
    def domain_center(self) -> LatLonPoint:
        """
        Get the domain center of this configuration
        :return: Domain center as a LatLonPoint
        """
        if not self._domain_center:
            self._compute_domain_center_and_size()
        return self._domain_center

    @domain_center.setter
    def domain_center(self, domain_center: Union[LatLonPoint, None]) -> None:
        """
        Set the domain center
        :param domain_center: The domain center
        :return: None
        """
        self._domain_center = domain_center

    @property
    def domain_size(self) -> List[int]:
        """
        Get the domain size of this configuration
        :return: Domain size in meters as an array of integers 0=east-west 1=north-south
        """
        if not self._domain_size_ew_meters or not self._domain_size_ns_meters:
            self._compute_domain_center_and_size()
        return [self._domain_size_ew_meters, self._domain_size_ns_meters]

    @domain_size.setter
    def domain_size(self, domain_size: Union[List[int], None]) -> None:
        """
        Set the domain size
        :param domain_size: Array of two integers 0=east-west 1=north-south
        :return: None
        """
        if domain_size is not None:
            self._domain_size_ew_meters = domain_size[0]
            self._domain_size_ns_meters = domain_size[1]
        else:
            self._domain_size_ew_meters = None
            self._domain_size_ns_meters = None

    def _compute_domain_center_and_size(self):
        """
        Compute the domain center and size
        """
        try:
            # parse the WPS namelist content
            wps_namelist = f90nml.reads(self.wps_namelist)
            geogrid = wps_namelist.get('geogrid')
            center_lat: float = geogrid.get('ref_lat', 0)
            center_lon: float = geogrid.get('ref_lon', 0)
            projection: str = geogrid.get('map_proj', 'mercator')
            dx: int = geogrid.get('dx', 0)
            dy: int = geogrid.get('dy', 0)
            nx: int = geogrid.get('e_we', 0)
            ny: int = geogrid.get('e_sn', 0)

            # the domain is the innermost one.  dx/dy in namelist.wps is for the outermost domain, and each nest is
            # finer by its parent_grid_ratio
            ratios = geogrid.get('parent_grid_ratio', 1)
            ratios = ratios if isinstance(ratios, list) else [ratios]
            for ratio in ratios[1:]:
                dx /= ratio
                dy /= ratio
            nx = nx[-1] if isinstance(nx, list) else nx
            ny = ny[-1] if isinstance(ny, list) else ny

            # convert degrees to meters for lat/lon projections -- does not need to be exact
            if projection == 'lat-lon':
                dx *= math.cos(center_lat*math.pi/180) * 111120
                dy *= 111120

            # calculate the horizontal domain dimensions
            meridional_distance = ny * dy
            latitudinal_distance = nx * dx

            # save the computed values
            self._domain_center = LatLonPoint({'latitude': center_lat, 'longitude': center_lon})
            self._domain_size_ew_meters = latitudinal_distance
            self._domain_size_ns_meters = meridional_distance
        except Exception as e:
            self.log.error('Failed to compute the domain center and size from namelist.wps', e)

    def validate(self) -> bool:
        """
        Validate the model configuration data
        :return: True if data are valid, otherwise False
        """
        # name must match a patter because we use it for an S3 prefix
        name_pattern = re.compile('[a-zA-Z0-9_-]+')
        match = re.fullmatch(name_pattern, self.name)
        if match is None:
            self.log.error(f'name is invalid: {self.name}')
            return False
        if self.mode not in (WrfConfig.MODE_BASIC, WrfConfig.MODE_ADVANCED):
            self.log.error(f'mode is invalid: {self.mode}')
            return False
        return True

    def build_basic(self) -> Tuple[Union[DomainPlan, None], List[str]]:
        """
        In basic mode, build the nested domains and the WPS/WRF namelists from the choices in `basic`, and set the
        namelists on this configuration.  Does nothing in advanced mode.
        :return: The domain plan (None if the choices are incomplete) and a list of messages for the user
        """
        if self.mode != WrfConfig.MODE_BASIC:
            return None, []

        basic = self.basic or {}
        errors: List[str] = []
        missing = [key for key in WrfConfig.BASIC_KEYS if key not in basic]
        if missing:
            return None, [f'Missing basic configuration setting: {", ".join(missing)}.']
        box = basic['domain'] if isinstance(basic['domain'], dict) else {}
        if any(key not in box for key in WrfConfig.DOMAIN_KEYS):
            return None, ['The domain must have south, north, west and east boundaries.']

        # each choice must be one of the offered options
        data_source = DATA_SOURCES.get(basic['input_model'])
        if data_source is None:
            errors.append(f'Unknown input model: {basic["input_model"]}.')
        elif min(abs(res - basic['resolution']) for res in data_source.resolutions_m) > 1:
            errors.append(f'The resolution {basic["resolution"]} m is not available for {basic["input_model"]}.')
        if basic['projection'] not in PROJECTIONS:
            errors.append(f'Unknown projection: {basic["projection"]}.')
        if basic['physics_suite'] not in PHYSICS_SUITES:
            errors.append(f'Unknown physics suite: {basic["physics_suite"]}.')
        if errors:
            return None, errors

        try:
            bounds = {key: float(box[key]) for key in WrfConfig.DOMAIN_KEYS}
        except (TypeError, ValueError):
            return None, ['The domain boundaries must be numbers.']

        plan = build_domains(resolution_m=basic['resolution'], data_source=basic['input_model'], **bounds)
        if not plan.valid:
            return plan, [problem.message for problem in plan.problems]

        self.wps_namelist = make_wps_namelist_text(plan, basic['projection'])
        self.wrf_namelist = make_wrf_namelist_text(plan, basic['physics_suite'])
        # forget values computed from any earlier namelists
        self._domain_center = None
        self._domain_size_ew_meters = None
        self._domain_size_ns_meters = None
        return plan, []

    def _calculate_optimal_core_count(self) -> int:
        """
        Calculate the optimal number of cores to use for this configuration.
        Assumes 1 node will be used. If more than 96 cores are suggested, use 96.
        :return: Number of cores
        """
        # read nx/ny info from WPS namelist geogrid section
        wps_namelist = f90nml.reads(self.wps_namelist)
        geogrid = wps_namelist.get('geogrid')
        nx = geogrid.get('e_we')
        ny = geogrid.get('e_sn')

        # format nx/ny values into lists
        if isinstance(nx, int):
            nx = [nx]
            ny = [ny]
        elif not isinstance(nx, list):
            self.log.warn('Could not read e_we/e_sn from WPS namelist')
            return 96

        domain_list = [WrfConfig.Domain(x, y) for x, y in zip(nx, ny)]
        core_estimate = self._estimate_core_count(domain_list)
        self.log.info(f'Estimate core count: {core_estimate}')
        # TODO: if more than 1 node is supported, factor that into result
        return min(96, core_estimate)

    @staticmethod
    def _estimate_core_count(domain_list: list):
        """
        Estimate the optimal number of cores to use for this configuration.
        Estimation based on advice from:
        https://forum.mmm.ucar.edu/threads/how-many-processors-should-i-use-to-run-wrf.5082
        Assumes 1 node will be used. If more than 96 cores are suggested, use 96.
        :param domain_list: List of tuples with nx/ny pairs (integers)
        :return: Number of cores (integer)
        """
        (min_nx, min_ny), (max_nx, max_ny) = WrfConfig._get_min_max_grids(domain_list)
        min_proc = (max_nx / 100) * (max_ny / 100)
        max_proc = (min_nx / 25) * (min_ny / 25)
        return int((min_proc + max_proc) / 2)

    @staticmethod
    def _get_min_max_grids(domain_list: list):
        """
        Get indices of smallest and largest grids.
        :param domain_list: List of tuples with nx/ny pairs (integers)
        :return: tuple with 2 WrfConfig.Domain for min and max grid sizes
        """
        min_grid = max_grid = None
        min_idx = max_idx = 0
        for idx, (nx, ny) in enumerate(domain_list):
            grid_size = nx * ny
            if min_grid is None or grid_size < min_grid:
                min_grid = grid_size
                min_idx = idx
            if max_grid is None or grid_size > max_grid:
                max_grid = grid_size
                max_idx = idx

        return domain_list[min_idx], domain_list[max_idx]
