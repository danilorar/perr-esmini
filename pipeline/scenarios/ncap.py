"""Import NCAP CA-FC 2026 scenarios as local scenarios: python -m pipeline import-ncap

The NCAP files in data/ncap/OpenSCENARIO/NCAP/CA-FC_2026/ are parametric base files; each
SingleExecution file is a ParameterValueDistribution that sets one concrete parameter point.
import_ncap() merges the two: loads the base file, applies the parameter overrides, then:
- adds an ObjectController/Controller element to the Ego ScenarioObject (required by write_scene());
- adds an ActivateControllerAction in the Ego Init Private block, in its own PrivateAction;
- removes the stop conditions in EARLY_STOPS;
- appends a SimulationTimeCondition ConditionGroup to the StopTrigger (the existing stop
  conditions, which use VariableCondition, are preserved alongside the time limit);
- copies the xodr to target/<key>.xodr and sets LogicFile filepath to <key>.xodr;
- rewrites CatalogLocations Directory paths as paths relative to target/ so that
  write_scene() resolves them to the correct absolute paths at run time.
"""
import os
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path

from ..common import read_json, write_json

NCAP_DATA = Path(__file__).resolve().parent.parent.parent / 'data' / 'ncap' / 'OpenSCENARIO' / 'NCAP'
SINGLE = NCAP_DATA / 'CA-FC_2026' / 'Variations' / 'SingleExecution'

CONTROLLER = 'HiDriveController'
# As in the TASC files: the car keeps the speed of the scenario until the AEB brakes. mode=normal would add HiDrive's
# own distance keeping, which brakes seconds earlier.
PROPERTIES = (('timeGap', '1.0'), ('mode', 'additive'), ('ADF_enabled', 'true'), ('Speed_limit', '100'))
STOP_TIME_S = '25.0'
# Stop conditions that end a run while the target can still brake or be hit, e.g. after an early false braking.
EARLY_STOPS = {'StopWhenBelowTargetSpeed', 'StopPastTarget', 'StopAtSameSpeed'}

# Euro NCAP CA-FC 2026 standard range (Variations/StandardRange), speeds up to 80 kph:
# (name, group, single execution file, ego speeds in kph, impact locations in % of the ego width)
MATRIX = [
    ('ccrs', 'ncap_ccr', 'CCRs_50kph.xosc', range(10, 51, 10), (25, 50, 75)),
    ('ccrm', 'ncap_ccr', 'CCRm_50kph.xosc', range(30, 81, 10), (25, 50, 75)),
    ('ccrb', 'ncap_ccr', 'CCRb_50kph.xosc', range(30, 81, 10), (25, 50, 75)),
    ('cbna', 'ncap_vru_cb', 'CBNA_50_50kph.xosc', range(10, 61, 10), (50, 75)),
    ('cbnao', 'ncap_vru_cb', 'CBNAO_50_50kph.xosc', range(10, 61, 10), (50, 75)),
    ('cbfa', 'ncap_vru_cb', 'CBFA_50_50kph.xosc', range(10, 61, 10), (25, 50)),
    ('cbla', 'ncap_vru_cbla', 'CBLA_50_50kph.xosc', range(20, 61, 10), (50,)),
]


def matrix():
    """(key, title, group, file, parameter overrides) of every case."""
    for name, group, file, speeds, impacts in MATRIX:
        for speed in speeds:
            for impact in impacts:
                values = {'Ego_speed_kph': speed, 'ImpactLocation': impact}
                if name == 'ccrb':
                    values['Target_init_speed_kph'] = speed  # the lead drives at the ego's speed until it brakes
                yield (f'ncap_{name}_v{speed}_i{impact}', f'NCAP {name.upper()} {speed} kph, impact at {impact}%', group,
                       SINGLE / file, values)


def _resolve_base(xosc_path, values=None):
    """Return (root, base_dir): if xosc is a ParameterValueDistribution, load the base scenario
    and apply the parameter overrides; otherwise return the scenario as-is.

    base_dir is the directory the base scenario lives in (used to resolve relative xodr/catalog paths).
    """
    xosc_path = Path(xosc_path)
    tree = ET.parse(xosc_path)
    root = tree.getroot()

    pvd = root.find('ParameterValueDistribution')
    if pvd is None:
        return root, xosc_path.parent

    # Resolve the base scenario file
    base_rel = pvd.find('ScenarioFile').get('filepath')
    base_path = (xosc_path.parent / base_rel).resolve()
    base_tree = ET.parse(base_path)
    base_root = base_tree.getroot()

    # Collect parameter overrides from DeterministicSingleParameterDistribution
    overrides = {}
    for single in pvd.findall('.//DeterministicSingleParameterDistribution'):
        name = single.get('parameterName')
        elem = single.find('.//Element')
        if elem is not None:
            overrides[name] = elem.get('value')

    # Collect from DeterministicMultiParameterDistribution (take the first value set)
    for multi in pvd.findall('.//DeterministicMultiParameterDistribution'):
        for assignment in multi.findall('.//ParameterAssignment'):
            overrides[assignment.get('parameterRef')] = assignment.get('value')

    overrides.update({name: str(value) for name, value in (values or {}).items()})
    # Apply overrides to ParameterDeclarations
    for decl in base_root.findall('./ParameterDeclarations/ParameterDeclaration'):
        param_name = decl.get('name')
        if param_name in overrides:
            decl.set('value', overrides.pop(param_name))
    if set(overrides) & set(values or {}):
        raise ValueError(f'{base_path.name}: no parameter {sorted(overrides)}')

    return base_root, base_path.parent


def _add_controller(root, ego='Ego'):
    """Add the ObjectController, and an ActivateControllerAction in its own PrivateAction (see separate_activation)."""
    item = root.find(f'./Entities/ScenarioObject[@name="{ego}"]')
    if item.find('ObjectController') is None:
        controller = ET.SubElement(ET.SubElement(item, 'ObjectController'), 'Controller', name=CONTROLLER)
        properties = ET.SubElement(controller, 'Properties')
        for name, value in PROPERTIES:
            ET.SubElement(properties, 'Property', name=name, value=value)
    private = root.find(f'./Storyboard/Init/Actions/Private[@entityRef="{ego}"]')
    if private.find('.//ActivateControllerAction') is None:
        ET.SubElement(ET.SubElement(ET.SubElement(private, 'PrivateAction'), 'ControllerAction'),
                      'ActivateControllerAction', longitudinal='true', lateral='true')


def _drop_early_stops(root):
    stop = root.find('./Storyboard/StopTrigger')
    for group in stop.findall('ConditionGroup'):
        if any(condition.get('name') in EARLY_STOPS for condition in group):
            stop.remove(group)


def _add_time_stop(root, value=STOP_TIME_S):
    """Append a SimulationTimeCondition ConditionGroup to StopTrigger without removing the existing
    conditions (VariableCondition, StandStill, etc.).  Returns True if one was added."""
    storyboard = root.find('Storyboard')
    stop = storyboard.find('StopTrigger')
    if stop is None:
        stop = ET.SubElement(storyboard, 'StopTrigger')
    if stop.find('.//SimulationTimeCondition[@rule="greaterThan"]') is not None:
        return False
    cg = ET.SubElement(stop, 'ConditionGroup')
    cond = ET.SubElement(cg, 'Condition', delay='0.0', conditionEdge='rising', name='SimTimeLimit')
    ET.SubElement(
        ET.SubElement(cond, 'ByValueCondition'),
        'SimulationTimeCondition', rule='greaterThan', value=value,
    )
    return True


def import_ncap(files=None, target=None):
    """Import NCAP scenarios into *target* (default: pipeline/scenarios/imported/).

    *files* is a list of (key, title, group, xosc_path, overrides) tuples; when omitted, matrix().
    """
    from . import LOCAL

    if target is None:
        target = LOCAL
    target = Path(target)
    target.mkdir(parents=True, exist_ok=True)

    if files is None:
        files = list(matrix())

    registry_path = target / 'scenarios.json'
    registry = {k: v for k, v in (read_json(registry_path) if registry_path.is_file() else {}).items()
                if not k.startswith('ncap_')}

    for key, title, group, xosc_path, values in files:
        root, base_dir = _resolve_base(xosc_path, values)

        ego = 'Ego'
        names = [obj.get('name') for obj in root.findall('./Entities/ScenarioObject')]
        if ego not in names:
            raise ValueError(f'{key}: ego {ego!r} not found; objects are {names}.')
        if len(names) < 2:
            raise ValueError(f'{key}: needs at least 2 objects, found {names}.')

        _add_controller(root, ego)
        _drop_early_stops(root)
        _add_time_stop(root)

        # Fix xodr: resolve relative path, copy to target, update LogicFile
        logic = root.find('./RoadNetwork/LogicFile')
        xodr_abs = (base_dir / logic.get('filepath')).resolve()
        if not xodr_abs.is_file():
            raise FileNotFoundError(f'{key}: xodr not found at {xodr_abs}')
        shutil.copyfile(xodr_abs, target / f'{key}.xodr')
        logic.set('filepath', f'{key}.xodr')

        # Fix catalog paths: store relative paths from target so write_scene() resolves them
        for directory in root.findall('./CatalogLocations/*/Directory'):
            cat_abs = (base_dir / directory.get('path')).resolve()
            rel = os.path.relpath(cat_abs, target.resolve())
            directory.set('path', rel)

        # Write modified xosc
        ET.indent(root, space='  ')
        tree = ET.ElementTree(root)
        tree.write(target / f'{key}.xosc', encoding='utf-8', xml_declaration=True)

        registry[key] = {'title': title, 'file': f'{key}.xosc', 'group': group, 'ego': ego}

    write_json(registry_path, dict(sorted(registry.items())))
    print(f'{len(files)} NCAP scenario(s) imported into {target}.', flush=True)
