"""
Build the nested WRF domains for a basic-mode configuration.

The user draws only the innermost domain (a latitude/longitude box) and picks a grid resolution from the choices for
the input data source. The outer domains are built automatically so that the model downscales properly from the input
data.  For GFS (about 28 km):

    10 km -> 1 domain, 3.3 km -> 2 domains, 1.1 km -> 3 domains    (all 3:1 nests)

Every domain shares the same center.  Each parent extends past its nest by a buffer on each side that is 1/6 of the
parent's width, but never fewer than MIN_BUFFER_CELLS or more than MAX_BUFFER_CELLS parent grid cells.  The NCAR/MMM
nesting tutorial gives 4 cells as the absolute minimum, and 1/3 of the parent on each side as good practice (too large
in practice: the outer domains of a big box would be enormous, so the buffer is capped).

The numbers below are settings, not rules.  Change them here.
"""

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

PARENT_GRID_RATIO: int = 3


@dataclass(frozen=True)
class DataSource:
    """
    An input data source and the resolutions that can be downscaled from it.  The outermost domain is the coarsest
    resolution, and each finer resolution is another 3:1 nest, so the choices are outer_dx_m / 3**n.
    """
    name: str
    outer_dx_m: float       # grid spacing of the outermost domain, meters
    n_resolutions: int      # number of resolutions offered (the user picks the innermost domain's)

    @property
    def resolutions_m(self) -> Tuple[float, ...]:
        """
        The resolution choices in meters, coarsest first.  Choice n (counting from 1) has n domains.
        """
        return tuple(self.outer_dx_m / PARENT_GRID_RATIO ** i for i in range(self.n_resolutions))


# Input data sources.  GFS is about 28 km, so 10 km is the coarsest domain worth running.  To add a source, add an entry
# here (and make the runtime able to fetch and ungrib it).
DATA_SOURCES: Dict[str, DataSource] = {
    'GFS': DataSource('GFS', 10000.0, 3),       # 10 km, 3.3 km, 1.1 km
}
DEFAULT_DATA_SOURCE: str = 'GFS'

# nest placement
BUFFER_FRACTION: float = 1 / 6      # of the parent's width, per side
MIN_BUFFER_CELLS: int = 12          # parent grid cells, per side.  (NCAR minimum is 4; 10-15 is safer)
MAX_BUFFER_CELLS: int = 30          # parent grid cells, per side.  1/6 of a very large domain would be too much

# limits on the box the user draws, in grid points (e_we / e_sn)
MIN_POINTS: int = 100
MAX_POINTS: int = 1000
MAX_ASPECT_RATIO: float = 3.0

# the outer domains must stay below this latitude (Mercator and Lambert both break down toward the poles)
MAX_ABS_LATITUDE: float = 85.0

KM_PER_DEGREE: float = 111.12


@dataclass
class Domain:
    """
    One nested domain, using the names of the WPS namelist geogrid section
    """
    domain_id: int                  # 1 is the outermost domain
    parent_id: int                  # 1 for the outermost domain (WPS convention)
    parent_grid_ratio: int          # 1 for the outermost domain
    dx: float                       # meters
    e_we: int
    e_sn: int
    i_parent_start: int             # 1 for the outermost domain
    j_parent_start: int
    # lat/lon corners of the domain, for drawing it on the map
    south: float = 0.0
    north: float = 0.0
    west: float = 0.0
    east: float = 0.0


@dataclass
class DomainPlan:
    """
    The nested domains for a user selection, and anything wrong with it
    """
    domains: List[Domain] = field(default_factory=list)
    ref_lat: float = 0.0
    ref_lon: float = 0.0
    problems: List['DomainProblem'] = field(default_factory=list)

    @property
    def valid(self) -> bool:
        """
        True if the selection can be run
        """
        return len(self.problems) == 0

    @property
    def inner(self) -> Domain:
        """
        The innermost domain, the one the user drew
        """
        return self.domains[-1]


@dataclass
class DomainProblem:
    """
    One reason the selection cannot be used.  The UI shows the user's box in red with the message, and draws the domain
    named by domain_id (if any) so the user can see why.
    """
    message: str
    domain_id: Optional[int] = None


def _valid_points(points: int) -> int:
    """
    Round a domain size (e_we or e_sn) to the nearest value WRF accepts for a 3:1 nest: (points - 1) divisible by 3
    """
    return int(round((points - 1) / PARENT_GRID_RATIO)) * PARENT_GRID_RATIO + 1


def _wrap_longitude(longitude: float) -> float:
    """
    Keep a longitude between -180 and 180
    """
    return (longitude + 180.0) % 360.0 - 180.0


def _longitude_span(west: float, east: float) -> float:
    """
    Width of a box in degrees of longitude.  A box whose west edge is greater than its east edge crosses the
    International Date Line (for example west=176, east=-178 is 6 degrees wide).  Returns 0 if the edges are equal.
    """
    span = east - west
    return span + 360.0 if span < 0 else span


def _extent_km(south: float, north: float, west: float, east: float) -> Tuple[float, float]:
    """
    Width and height of a lat/lon box in kilometers (same spherical approximation the map selector uses)
    """
    mid_lat = math.radians((south + north) / 2)
    width = _longitude_span(west, east) * KM_PER_DEGREE * math.cos(mid_lat)
    height = (north - south) * KM_PER_DEGREE
    return width, height


def _corners(ref_lat: float, ref_lon: float, width_km: float, height_km: float) -> Tuple[float, float, float, float]:
    """
    Lat/lon corners (south, north, west, east) of a box centered on the reference point
    """
    dlat = height_km / 2 / KM_PER_DEGREE
    south, north = ref_lat - dlat, ref_lat + dlat
    # use the latitude of the edge nearest the equator so the box is not understated
    cos_lat = math.cos(math.radians(min(abs(south), abs(north), 89.0)))
    dlon = width_km / 2 / (KM_PER_DEGREE * cos_lat)
    return south, north, ref_lon - dlon, ref_lon + dlon


def _buffer_cells(child_cells: int) -> int:
    """
    Buffer on each side of a nest, in parent grid cells.

    A buffer of BUFFER_FRACTION of the parent's width on each side means the parent is
    child / (1 - 2 * BUFFER_FRACTION) wide, so each buffer is child * fraction / (1 - 2 * fraction)
    """
    parent_cells_of_child = child_cells / PARENT_GRID_RATIO
    by_fraction = math.ceil(parent_cells_of_child * BUFFER_FRACTION / (1 - 2 * BUFFER_FRACTION))
    return min(max(by_fraction, MIN_BUFFER_CELLS), MAX_BUFFER_CELLS)


def _parent_size(child_points: int, need_valid_size: bool) -> Tuple[int, int]:
    """
    Size of a parent domain, in grid points, for a given nest, and the buffer on each side in parent cells.
    :param child_points: e_we (or e_sn) of the nest
    :param need_valid_size: The parent is itself a nest, so its size must also satisfy (points - 1) % ratio == 0
    :return: parent points, buffer cells on each side
    """
    child_cells = child_points - 1                           # the nest covers child_cells / ratio parent cells
    covered = child_cells // PARENT_GRID_RATIO
    buffer = _buffer_cells(child_cells)
    if need_valid_size:
        # move the (symmetric) buffer by a cell or two until the parent is a valid nest size, staying between the
        # minimum and the maximum.  Any run of ratio consecutive values has one, so there is always an answer.
        candidates = sorted(range(MIN_BUFFER_CELLS, MAX_BUFFER_CELLS + 1), key=lambda b: (abs(b - buffer), b < buffer))
        buffer = next(b for b in candidates if (covered + 2 * b) % PARENT_GRID_RATIO == 0)
    return covered + 2 * buffer + 1, buffer


def build_domains(south: float, north: float, west: float, east: float, resolution_m: float,
                  data_source: str = DEFAULT_DATA_SOURCE) -> DomainPlan:
    """
    Build the nested domains for the box the user drew.
    :param south: Southern edge of the box (degrees north)
    :param north: Northern edge of the box
    :param west: Western edge of the box (degrees east)
    :param east: Eastern edge of the box
    :param resolution_m: Grid spacing of the innermost domain in meters, one of the data source's resolutions
                         (the nearest is used)
    :param data_source: Name of the input data (key of DATA_SOURCES), which sets the resolutions available
    :return: The plan; check plan.valid and plan.problems before using plan.domains
    """
    # the center is halfway across the box, which for a box crossing the date line is on the other side of 180
    plan = DomainPlan(ref_lat=(south + north) / 2,
                      ref_lon=_wrap_longitude(west + _longitude_span(west, east) / 2))

    # how many domains does this resolution need?
    resolutions = DATA_SOURCES[data_source].resolutions_m
    n_domains = 1 + min(range(len(resolutions)), key=lambda i: abs(resolutions[i] - resolution_m))
    inner_dx = resolutions[n_domains - 1]

    # innermost domain: the user's box
    width_km, height_km = _extent_km(south, north, west, east)
    if width_km <= 0 or height_km <= 0:
        plan.problems.append(DomainProblem('The domain must have a positive width and height.'))
        return plan
    e_we = _valid_points(round(width_km * 1000 / inner_dx) + 1)
    e_sn = _valid_points(round(height_km * 1000 / inner_dx) + 1)

    # limits on the user's box
    if min(e_we, e_sn) < MIN_POINTS:
        plan.problems.append(DomainProblem(f'The domain is too small.  It must be at least {MIN_POINTS} x {MIN_POINTS} '
                                           f'grid points ({e_we} x {e_sn} selected).', n_domains))
    if max(e_we, e_sn) > MAX_POINTS:
        plan.problems.append(DomainProblem(f'The domain is too large.  It must be no more than {MAX_POINTS} x '
                                           f'{MAX_POINTS} grid points ({e_we} x {e_sn} selected).', n_domains))
    if max(e_we, e_sn) / max(min(e_we, e_sn), 1) > MAX_ASPECT_RATIO:
        plan.problems.append(DomainProblem(f'The domain is too narrow.  Its width and height can differ by no more '
                                           f'than {MAX_ASPECT_RATIO:g} to 1.', n_domains))

    # build from the inside out, then reverse
    domains: List[Domain] = []
    child_we, child_sn = e_we, e_sn
    domains.append(Domain(n_domains, n_domains - 1 if n_domains > 1 else 1, PARENT_GRID_RATIO if n_domains > 1 else 1,
                          inner_dx, e_we, e_sn, 1, 1))
    for domain_id in range(n_domains - 1, 0, -1):
        is_nest = domain_id > 1
        parent_we, buffer_we = _parent_size(child_we, is_nest)
        parent_sn, buffer_sn = _parent_size(child_sn, is_nest)
        domains[0].i_parent_start = buffer_we + 1
        domains[0].j_parent_start = buffer_sn + 1
        domains.insert(0, Domain(domain_id, domain_id - 1 if is_nest else 1, PARENT_GRID_RATIO if is_nest else 1,
                                 inner_dx * PARENT_GRID_RATIO ** (n_domains - domain_id), parent_we, parent_sn, 1, 1))
        child_we, child_sn = parent_we, parent_sn

    # lat/lon corners for the map.  A domain that crosses the date line has west > east.
    wraps: List[Domain] = []
    for domain in domains:
        domain.south, domain.north, domain.west, domain.east = _corners(
            plan.ref_lat, plan.ref_lon, (domain.e_we - 1) * domain.dx / 1000, (domain.e_sn - 1) * domain.dx / 1000)
        if domain.east - domain.west >= 360:
            wraps.append(domain)
        domain.west, domain.east = _wrap_longitude(domain.west), _wrap_longitude(domain.east)
    plan.domains = domains

    # the outer domains must fit on the globe, away from the poles
    for domain in wraps:
        plan.problems.append(DomainProblem(
            f'The {domain.dx / 1000:.1f} km {"outer " if domain is not domains[-1] else ""}domain would reach all the '
            f'way around the globe.', domain.domain_id))
    for domain in domains[:-1]:
        if domain.north > MAX_ABS_LATITUDE or domain.south < -MAX_ABS_LATITUDE:
            edge = domain.north if domain.north > MAX_ABS_LATITUDE else domain.south
            plan.problems.append(DomainProblem(
                f'The {domain.dx / 1000:.1f} km outer domain would extend past {MAX_ABS_LATITUDE:g}° '
                f'latitude ({abs(edge):.1f}°{"N" if edge > 0 else "S"}).', domain.domain_id))
    return plan
