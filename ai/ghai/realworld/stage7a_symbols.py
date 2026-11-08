"""Research taxonomy and conservative native CubiCasa category mapping."""
FAMILIES={
 'wall':('Structural boundary band or centerline; role/material require explicit evidence.', 'solid|hatched|double_line|single_line|curved|diagonal|exterior|interior|partition|load_bearing|retaining|demolition|proposed', 'dimension lines, cabinets, railings, hatching', 'polygon,polyline', 'line weights; poche; dashed existing/proposed conventions vary'),
 'door':('Door leaf/symbol; aperture is a separately related object.', 'single_swing|double_swing|sliding|pocket|folding|pivot|revolving|overhead|fire_exit|unknown_swing', 'window, swing arc, furniture arc', 'polygon,oriented_box', 'quarter-circle swing is common but not necessary; dashed leaves and sliding tracks'),
 'opening':('Traversable or glazed aperture in a supported boundary.', 'door_aperture|window_aperture|open_passage|archway|wall_void|unknown', 'missing wall prediction, open-plan transition', 'polygon,interval', 'gap, jamb marks, lintel dashes; never require a swing arc'),
 'window':('Glazed opening symbol; frame/leaf and aperture are distinct.', 'fixed|casement|sliding|awning|hopper|louver|bay|corner|ribbon|curtain_wall|skylight', 'door, radiator, dimension chain', 'polygon,oriented_box', 'parallel thin strokes, crosses, interrupted wall bands; convention varies'),
 'stair':('Vertical circulation with explicit direction/level evidence when known.', 'straight|l_shaped|u_shaped|spiral|curved|winder|landing|external|ramp|escalator|elevator', 'hatching, shelving, repeated windows', 'polygon,polyline', 'tread repetition, break lines, up/down arrows; spiral center not a column assumption'),
 'column':('Independent support footprint; structural material is unknown unless stated.', 'square|rectangular|circular|irregular|pier|pile|pilaster', 'wall junction, furniture leg, filled symbol', 'polygon,points', 'filled/outlined circles or rectangles; grid intersections are context only'),
 'roof':('Roof-plan/elevation evidence; not inferable from every floor plan.', 'gable|hip|flat|shed|mansard|ridge|valley|eave|parapet|dormer|skylight|gutter|downpipe|slope_arrow', 'floor boundary, site line, dimension leader', 'polygon,polyline', 'ridge/valley/slope arrows; dashed overhangs on floor plans'),
 'room':('Spatial region; enclosure, use and floor registration are separate attributes.', 'living|bedroom|kitchen|bathroom|toilet|dining|office|hall|corridor|entry|storage|closet|utility|laundry|garage|sauna|service|commercial|meeting|retail|classroom|unknown', 'outdoor area, merged open-plan space, disconnected room island', 'polygon_with_holes', 'room names, floor finishes and boundaries; names are not sufficient geometry'),
 'open_area':('Partially bounded or outdoor space; do not invent enclosing walls.', 'porch|veranda|balcony|terrace|courtyard|patio|undercroft|carport|open_plan|garden|unknown', 'interior room, missing segmentation, building footprint', 'polygon_with_holes', 'railings/posts instead of walls; shared open transitions'),
 'fixture':('Installed architectural or plumbing object; does not itself define a partition.', 'toilet|basin|sink|shower|bathtub|urinal|bidet|floor_drain|cooktop|oven|refrigerator|dishwasher|washing_machine|dryer|sauna_bench|fireplace|chimney|water_heater|counter|cabinet|electrical_panel|light|switch|socket|hvac|duct|fan', 'wall bands, window rectangles, stair treads', 'polygon,oriented_box,points', 'plan-view pictograms, abbreviated labels, fixture-specific arcs'),
 'furniture':('Movable furniture evidence; no automatic structural interpretation.', 'bed|sofa|chair|armchair|table|dining_table|desk|wardrobe|shelf|bench|stool|bookcase|tv|rug|unknown', 'partitions, stairs, plumbing fixtures', 'polygon,oriented_box', 'faint/thin outline, rounded cushions, repeated seating; built-in status may be unknown'),
 'annotation':('Nonstructural drawing information; preserve overlap with structural evidence.', 'text|room_label|linear_dimension|angular_dimension|dimension_chain|extension_line|leader|scale_bar|scale_text|north_arrow|grid|level_marker|section_marker|elevation_marker|detail_marker|hatch|revision_cloud|break_line|title_block|legend|door_tag|window_tag|sheet_boundary', 'walls, columns, curved rooms, fixtures', 'polygon,polyline,points,text', 'metric/imperial notation, rotated text, decimal commas, ticks/arrowheads; not a universal legend'),
 'site':('Site-plan context; separate from building-floor geometry.', 'boundary|fence|gate|path|driveway|road|parking|tree|contour|drainage|septic|water_tank|well|pool|retaining_wall', 'exterior walls, rooms, roof lines', 'polygon,polyline,points', 'dashed setbacks, contours, tree circles and utility abbreviations'),
 'structure':('Other building evidence requiring explicit category and provenance.', 'beam|foundation|slab|railing|balustrade|shaft|void|expansion_joint|unknown', 'wall, window, room hole, annotation', 'polygon,polyline', 'overhead dashes, section hatching, safety rails; floor/view identity matters'),
}

def taxonomy():
    categories=[]
    for family,(definition,variants,confusions,geometry,conventions) in FAMILIES.items():
        for subtype in ['unspecified']+variants.split('|'):
            categories.append({'id':family+'.'+subtype,'family':family,'subtype':subtype,
                'definition':definition+' Variant: '+subtype.replace('_',' ')+'.',
                'geometry':geometry.split(','),'conventions':conventions,'commonConfusions':confusions.split(', '),
                'productionRecognition':'coarse-only' if family in ('wall','door','window','room') else 'unsupported',
                'subtypeRecognition':'unsupported','defaultReviewStatus':'needs_review'})
    categories.append({'id':'unknown','family':'unknown','subtype':'unknown','definition':'Unmapped evidence retained without guessing.',
        'geometry':['source_geometry'],'conventions':'unresolved','commonConfusions':[], 'productionRecognition':'unsupported','subtypeRecognition':'unsupported','defaultReviewStatus':'needs_review'})
    return {'schema':'ghx.architectural-symbol-catalog/1','version':'7a.1','researchOnly':True,'productionTaxonomyReplaced':False,
        'unknownPolicy':'Unknown is not absent. Preserve original labels, geometry, holes, transforms and model provenance.',
        'attributes':{'structuralRole':['load_bearing','nonstructural','unknown'],'wallLocation':['exterior','interior','unknown'],
            'material':['explicit_source_value','unknown'],'orientation':'degrees with coordinate-frame reference or null',
            'scale':'value, unit, source, status; unknown by default','uncertainty':'raw score + score meaning; calibrated probability null unless validated'},
        'relationships':['aperture_in','leaf_for','bounds','adjacent_to','traversable_via','contains','connects_levels','labels','dimension_measures','same_element_across_views'],
        'categories':categories}

SPACE={'LivingRoom':'room.living','Bedroom':'room.bedroom','Kitchen':'room.kitchen','Bath':'room.bathroom','Toilet':'room.toilet',
 'Dining':'room.dining','Office':'room.office','Entry':'room.entry','Hall':'room.hall','Storage':'room.storage','Closet':'room.closet',
 'Utility':'room.utility','Garage':'room.garage','Sauna':'room.sauna','Outdoor':'open_area.unknown','Balcony':'open_area.balcony','Terrace':'open_area.terrace'}
FIXTURES={'Toilet':'fixture.toilet','Sink':'fixture.sink','Shower':'fixture.shower','Bathtub':'fixture.bathtub',
 'SaunaBench':'fixture.sauna_bench','Fireplace':'fixture.fireplace','Chimney':'fixture.chimney','Closet':'fixture.cabinet',
 'CounterTop':'fixture.counter','ElectricalAppliance':'fixture.unspecified','GasStove':'fixture.cooktop','WoodStove':'fixture.unspecified'}
SPACE.update({'CarPort':'open_area.carport','RetailSpace':'room.retail','TechnicalRoom':'room.service','DraughtLobby':'room.entry','DressingRoom':'room.closet'})
OUTDOOR={'Balcony':'balcony','Terrace':'terrace','Porch':'porch','Veranda':'veranda','Patio':'patio','Garden':'garden'}
FIXTURES.update({'BaseCabinet':'fixture.cabinet','WallCabinet':'fixture.cabinet','Dishwasher':'fixture.dishwasher',
 'Refrigerator':'fixture.refrigerator','DoubleRefrigerator':'fixture.refrigerator','WashingMachine':'fixture.washing_machine',
 'TumbleDryer':'fixture.dryer','IntegratedStove':'fixture.cooktop','Stove':'fixture.cooktop','Fan':'fixture.fan',
 'Urinal':'fixture.urinal','DoubleSink':'fixture.sink','RoundSink':'fixture.sink','SideSink':'fixture.sink'})
def map_source(label):
    """Map explicit source semantics only. Unrecognized tokens are retained verbatim."""
    tokens=label.split();first=tokens[0] if tokens else '';target='unknown';basis='unmapped-source-label'
    if first=='Space':
        subtype=tokens[1] if len(tokens)>1 else ''
        target=SPACE.get(subtype,'room.unknown');basis='source-space-subtype'
        if subtype=='Outdoor':target='open_area.'+OUTDOOR.get(tokens[2] if len(tokens)>2 else '', 'unknown')
        if tokens[1:]==['Hall','Corridor']:target='room.corridor'
        if tokens[1:]==['Utility','Laundry']:target='room.laundry'
        if subtype=='OpenToBelow':target='structure.void'
    elif first=='Wall':target='wall.exterior' if 'External' in tokens else 'wall.unspecified';basis='explicit-source-wall-role-only'
    elif first in ('Door','Window'):target='opening.'+first.lower()+'_aperture';basis='native-source-aperture-not-swing-artwork'
    elif first in ('Stair','Stairs'):target='stair.unspecified';basis='subtype-not-verified'
    elif first=='Column':target='column.'+{'Circle':'circular','Rectangle':'rectangular','FreeShape':'irregular'}.get(tokens[1] if len(tokens)>1 else '', 'unspecified');basis='source-shape-material-unknown'
    elif first=='Railing':target='structure.railing';basis='explicit-source-category'
    elif first=='FixedFurniture':
        subtype=tokens[1] if len(tokens)>1 else ''
        if subtype=='ElectricalAppliance' and len(tokens)>2:subtype=tokens[2]
        target=FIXTURES.get(subtype,'fixture.unspecified');basis='source-fixed-object-subtype-partial'
        if subtype.startswith(('PlaceFor','SpaceFor')):target='unknown';basis='placeholder-not-actual-object'
    elif first=='Furniture':target='furniture.unspecified';basis='unverified-subtype'
    elif first in ('NameLabel','Dimension','DimensionLine'):target='annotation.room_label' if first=='NameLabel' else 'annotation.linear_dimension';basis='annotation-group-not-structural'
    elif first=='TextLabel':target='annotation.room_label' if 'NameLabel' in tokens else 'annotation.text';basis='text-group-content-unparsed'
    elif first in ('SpaceDimensionsLabel','DimensionMark'):target='annotation.linear_dimension';basis='dimension-evidence-not-parsed-scale'
    return {'sourceLabel':label,'target':target,'basis':basis,'uninterpretedTokens':tokens[1:],
        'trainingAuthorized':False,'geometryPolicy':'Keep native geometry and grouping; mapping alone does not authorize reconstruction or complete negatives.'}
