"""Regression: the intermediate 2048 resize must not become a source crop."""
import pytest
from shapely.geometry import box
from ghai.realworld.stage5g_visibility import cached_view


def test_large_cached_crop_keeps_edge_annotations_after_intermediate_resize():
    result=cached_view({'cx':10,'cy':20,'f':.5},(1800,4096),(900,2048),(256,256,5))
    assert result['crop']==[10,20,4106,1820]
    assert result['nativePreparedToNetworkScale']==256/4096
    edge_room=box(3900,100,4100,300)
    assert box(*result['crop']).intersection(edge_room).area==edge_room.area


def test_small_crop_still_fits_network_square_with_unit_intermediate_factor():
    result=cached_view({'cx':0,'cy':0,'f':1.},(500,1000),(500,1000),(256,256,5))
    assert result['nativePreparedToNetworkScale']==.256
    assert result['crop']==[0,0,1000,500]


def test_invalid_cached_shape_is_not_reported_as_perfect_coverage():
    with pytest.raises(ValueError):cached_view({'cx':0,'cy':0,'f':1.},(0,100),(0,100),(256,256,5))
