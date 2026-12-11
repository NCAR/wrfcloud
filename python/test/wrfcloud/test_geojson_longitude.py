"""
Test longitude handling when reading UPP GRIB2 fields in wrfcloud-geojson (issue #249)
"""

from unittest.mock import MagicMock, patch

import numpy
import pytest
from numpy.ma import MaskedArray

from wrfcloud.runtime.tools.geojson import GeoJson


def _fake_grib(lon_0_360: numpy.ndarray) -> MagicMock:
    """
    Build a stand-in for an open pygrib file with CAPE, nlat and elon messages
    :param lon_0_360: UPP-style east longitude grid (0-360)
    :return: Mock of the pygrib file object
    """
    lat = numpy.tile(numpy.linspace(20, 30, lon_0_360.shape[0])[:, None], (1, lon_0_360.shape[1]))
    fields = {'cape': numpy.ones(lon_0_360.shape), 'nlat': lat, 'elon': lon_0_360}

    def select(shortName: str, **_kwargs) -> list:
        message = MagicMock()
        message.values = fields[shortName]
        return [message]

    grib = MagicMock()
    grib.select.side_effect = select
    return grib


def _read_lon(lon_0_360: numpy.ndarray) -> MaskedArray:
    """
    Run the GRIB2 reader against fake UPP data and return the longitude grid
    """
    converter = GeoJson('unused.grib2', 'grib2', 'cape', [0, 100], 10, 'cape')
    with patch('wrfcloud.runtime.tools.geojson.pygrib.open', return_value=_fake_grib(lon_0_360)):
        _, _, lon = converter._read_from_grib()  # pylint: disable=W0212
    return lon


@pytest.mark.parametrize('lon_in, lon_out', [
    (36.0, 36.0),        # Dubai area: east of the prime meridian (was -324)
    (50.0, 50.0),
    (0.0, 0.0),
    (179.5, 179.5),
    (180.0, -180.0),
    (190.0, -170.0),     # across the date line
    (260.0, -100.0),     # western hemisphere (the case that always worked)
    (359.5, -0.5),
])
def test_normalize_longitude(lon_in: float, lon_out: float) -> None:
    """
    Longitudes of any range end up in [-180, 180)
    """
    result = GeoJson._normalize_longitude(MaskedArray([lon_in]))  # pylint: disable=W0212
    assert result[0] == pytest.approx(lon_out)


def test_grib_east_hemisphere() -> None:
    """
    A domain over the Middle East keeps its +32..+50 longitudes
    """
    lon = _read_lon(numpy.tile(numpy.linspace(32, 50, 6), (4, 1)))
    assert lon.min() == pytest.approx(32)
    assert lon.max() == pytest.approx(50)


def test_grib_west_hemisphere() -> None:
    """
    A domain over the Caribbean still reads as negative west longitudes
    """
    lon = _read_lon(numpy.tile(numpy.linspace(280, 300, 6), (4, 1)))
    assert lon.min() == pytest.approx(-80)
    assert lon.max() == pytest.approx(-60)


def test_grib_dateline() -> None:
    """
    A domain across the date line is normalized, then the IDL logic can shift it
    """
    lon = _read_lon(numpy.tile(numpy.linspace(170, 190, 6), (4, 1)))
    assert lon[0][0] == pytest.approx(170)
    assert lon[-1][-1] == pytest.approx(-170)
