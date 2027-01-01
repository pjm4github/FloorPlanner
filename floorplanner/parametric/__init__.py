"""Parametric furnishings: a furnishing whose shape follows parameters stored
with it in the plan (the furnishing record's `state`).

Layers, each usable without the one after it:

    params, findings      what a parameter is, what a validation result is
    registry              kind -> its definition
    stair_geometry        the stair calculator (no imports; the viewer loads
                          it by path)
    stairs                the STAIRS kind: parameters, validation, summary
    dormer_geometry       the dormer calculator (no imports; the viewer loads
                          it by path)
    dormers               the DORMER kind (0352)
    cabinet_geometry      cabinets and appliances as parts, and the style
                          vocabulary (no imports; viewer and generator load
                          it by path)
    cabinets              the cabinet and appliance kinds
    pyramid_geometry      the pyramid-roof calculator (no imports; the viewer
                          loads it by path)
    pyramids              the PYRAMID-ROOF kind (0367)
    post_geometry         the post calculator (no imports; the viewer loads it
                          by path)
    posts                 the POST kind (0492)
    sauna_geometry        the sauna calculator (no imports; the viewer loads it
                          by path)
    sauna                 the SAUNA kind (0493)
    dialog, stair_view,   PyQt6 -- imported only when a dialog is opened
    cabinet_view

Importing this package imports NO Qt.
"""
from floorplanner.parametric import (  # noqa: F401
    cabinet_geometry, cabinets, dormer_geometry, dormers, post_geometry, posts,
    pyramid_geometry, pyramids, registry, sauna, sauna_geometry, stair_geometry,
    stairs)
from floorplanner.parametric.findings import Finding  # noqa: F401
from floorplanner.parametric.registry import get, is_parametric  # noqa: F401
