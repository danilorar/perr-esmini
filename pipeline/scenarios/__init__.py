"""Scenarios: OpenSCENARIO files in data/, listed in scenarios.json.

To add one, put the .xosc and its .xodr (same name) in data/ and add a line to scenarios.json. The file needs:
- an ego ("ego" in scenarios.json, default object_1) with an ObjectController and an ActivateControllerAction in Init;
- a storyboard StopTrigger with a SimulationTimeCondition (rule greaterThan).
The IDs gidas_* keep the names of earlier results; the data are TASC data.

Scenarios imported with "python -m pipeline import-tasc" live in local/ (not in Git, see tasc.py). They do not join
the default set of a grid; name them, or use patterns such as "tasc_car_*".
"""
from dataclasses import dataclass
from fnmatch import fnmatchcase
from functools import lru_cache
import math
from pathlib import Path
import xml.etree.ElementTree as ET

from ..common import read_json

FOLDER = Path(__file__).resolve().parent
LOCAL = FOLDER / 'local'
START_WINDOW_S = 0.2   # recorded start speed = path length over the first 0.2 s of the ego trajectory


def ego_groups(root, ego):
    return [group for group in root.iter('ManeuverGroup')
            if ego in [ref.get('entityRef') for ref in group.findall('./Actors/EntityRef')]]


def recorded_start_speed(polyline):
    """Mean speed over the first START_WINDOW_S of a timed polyline (m/s), or None without times."""
    points = []
    for vertex in polyline.findall('Vertex'):
        position = vertex.find('./Position/WorldPosition')
        if vertex.get('time') is None or position is None:
            return None
        points.append((float(vertex.get('time')), float(position.get('x')), float(position.get('y'))))
    window = [p for p in points if p[0] <= points[0][0] + START_WINDOW_S + 1e-9] if points else []
    if len(window) < 2 or window[-1][0] <= window[0][0]:
        return None
    length = sum(math.dist(a[1:], b[1:]) for a, b in zip(window, window[1:]))
    return length / (window[-1][0] - window[0][0])


def hand_speed_to_controller(root, ego, source_name):
    """For controllers that choose the ego speed themselves (ACC, ALKS).

    The ego keeps its recorded path, but the path loses its timing, so the ego moves along it at the speed its
    controller sets; the ego starts at its recorded speed. Other objects stay on their recorded timing.
    The controller is switched on one step after the start: esmini runs Init activations before Init speed
    actions, and both controllers take the speed at activation as their set speed (0 would keep the ego standing).
    Without an ego trajectory (e.g. scenarios that start at constant speed) nothing changes.
    """
    groups = ego_groups(root, ego)
    actions = [action for group in groups for action in group.iter('FollowTrajectoryAction')]
    if not actions:
        return None
    polyline = actions[0].find('.//Polyline')
    speed = recorded_start_speed(polyline) if polyline is not None else None
    if speed is None:
        raise ValueError(f'{source_name}: the ego trajectory has no vertex times to take its start speed from.')
    for action in actions:
        reference = action.find('TimeReference')
        if reference is None:
            reference = ET.SubElement(action, 'TimeReference')
        for child in list(reference):
            reference.remove(child)
        ET.SubElement(reference, 'None')
    targets = root.findall(f'./Storyboard/Init/Actions/Private[@entityRef="{ego}"]//SpeedAction//AbsoluteTargetSpeed')
    if len(targets) != 1:
        raise ValueError(f'{source_name}: needs exactly one ego SpeedAction in Init to set the start speed.')
    targets[0].set('value', repr(speed))
    delay_activation(root, ego, groups[0], source_name)
    return speed


def delay_activation(root, ego, ego_group, source_name):
    """Move the ego's ActivateControllerAction from Init to an event that fires on the first step after t = 0."""
    private = root.find(f'./Storyboard/Init/Actions/Private[@entityRef="{ego}"]')
    found = [(parent, child) for parent in private.iter() for child in list(parent)
             if child.tag == 'ActivateControllerAction']
    if len(found) != 1:
        raise ValueError(f'{source_name}: needs exactly one ego ActivateControllerAction in Init.')
    parent, activation = found[0]
    parent.remove(activation)
    if parent.tag == 'PrivateAction' and len(parent) == 0:
        private.remove(parent)
    group = ET.Element('ManeuverGroup', name='activate_ego_controller', maximumExecutionCount='1')
    actors = ET.SubElement(group, 'Actors', selectTriggeringEntities='false')
    ET.SubElement(actors, 'EntityRef', entityRef=ego)
    event = ET.SubElement(ET.SubElement(group, 'Maneuver', name='activate_ego_controller'), 'Event',
                          name='activate_ego_controller', priority='parallel', maximumExecutionCount='1')
    ET.SubElement(ET.SubElement(event, 'Action', name='activate_ego_controller'), 'PrivateAction').append(activation)
    condition = ET.SubElement(ET.SubElement(ET.SubElement(event, 'StartTrigger'), 'ConditionGroup'), 'Condition',
                              name='after_start', delay='0', conditionEdge='none')
    ET.SubElement(ET.SubElement(condition, 'ByValueCondition'), 'SimulationTimeCondition', value='0', rule='greaterThan')
    act = next(act for act in root.iter('Act') if ego_group in list(act))
    act.insert(list(act).index(ego_group) + 1, group)


@dataclass(frozen=True)
class Scenario:
    key: str
    title: str
    source: Path
    ego: str
    objects: tuple      # ({'id', 'name'}, ...): ego first, then file order
    stop_time_s: float

    @property
    def targets(self):
        return [item for item in self.objects if item['name'] != self.ego]

    def duration(self, dt_s):
        """The scenario ends on the first integration tick after its stop time."""
        return round((math.floor(round(self.stop_time_s / dt_s, 8)) + 1) * dt_s, 8)

    def write_scene(self, path, controller):
        """Copy the scenario with absolute paths and the chosen controller; returns the controller properties."""
        tree = ET.parse(self.source)
        root = tree.getroot()
        root.find('./RoadNetwork/LogicFile').set('filepath', str(self.source.with_suffix('.xodr')))
        for directory in root.findall('./CatalogLocations/*/Directory'):
            directory.set('path', str((self.source.parent / directory.get('path')).resolve()))
        element = root.find(f'./Entities/ScenarioObject[@name="{self.ego}"]/ObjectController/Controller')
        if element is None:
            raise ValueError(f'{self.source.name}: {self.ego} has no ObjectController/Controller.')
        element.set('name', controller.esmini_name)
        if controller.sets_ego_speed:
            hand_speed_to_controller(root, self.ego, self.source.name)
        properties = element.find('Properties')
        if controller.properties is not None:
            if properties is not None:
                element.remove(properties)
            properties = ET.SubElement(element, 'Properties')
            for name, value in controller.properties.items():
                ET.SubElement(properties, 'Property', name=name, value=str(value))
        tree.write(path, encoding='utf-8', xml_declaration=True)
        return {p.get('name'): p.get('value') for p in properties.findall('Property')} if properties is not None else {}


def load(key, entry, folder=FOLDER / 'data'):
    source = folder / entry['file']
    root = ET.parse(source).getroot()
    names = [item.get('name') for item in root.findall('./Entities/ScenarioObject')]
    ego = entry.get('ego', 'object_1')
    if ego not in names or len(names) < 2:
        raise ValueError(f'{source.name}: needs the ego {ego!r} and at least one other object.')
    stop = root.find('./Storyboard/StopTrigger/ConditionGroup/Condition/ByValueCondition/SimulationTimeCondition')
    if stop is None or stop.get('rule') != 'greaterThan':
        raise ValueError(f'{source.name}: needs a StopTrigger with a greaterThan SimulationTimeCondition.')
    ordered = [ego] + [name for name in names if name != ego]
    return Scenario(key=key, title=entry['title'], source=source, ego=ego,
                    objects=tuple({'id': index, 'name': name} for index, name in enumerate(ordered)),
                    stop_time_s=float(stop.get('value')))


@lru_cache(maxsize=None)
def all_scenarios():
    """The shared scenarios, the default set of a grid."""
    return read_json(FOLDER / 'scenarios.json')


def local_scenarios(folder=None):
    """Imported scenarios in local/, or {} when none were imported."""
    path = Path(folder or LOCAL) / 'scenarios.json'
    return read_json(path) if path.is_file() else {}


def known():
    """Every scenario: {key: (entry, folder)}, shared first."""
    found = {key: (entry, FOLDER / 'data') for key, entry in all_scenarios().items()}
    for key, entry in local_scenarios().items():
        if key in found:
            raise ValueError(f'{key}: a local scenario has the name of a shared one.')
        found[key] = (entry, Path(LOCAL))
    return found


def match(names):
    """Scenario names with patterns (*, ?) expanded in sorted order; plain names stay as given."""
    found = list(known()) if any('*' in name or '?' in name for name in names) else []
    result = []
    for name in names:
        if '*' in name or '?' in name:
            hits = sorted(key for key in found if fnmatchcase(key, name))
            if not hits:
                raise ValueError(f'No scenario matches {name!r}. Import local scenarios with "python -m pipeline import-tasc".')
            result += [key for key in hits if key not in result]
        elif name not in result:
            result.append(name)
    return result


@lru_cache(maxsize=None)
def cached(key, local):
    entries = known()
    if key not in entries:
        shared = ', '.join(all_scenarios())
        extra = f' and {len(entries) - len(all_scenarios())} local ones' if len(entries) > len(all_scenarios()) else ''
        raise ValueError(f'Unknown scenario {key!r}. Available: {shared}{extra}.')
    entry, folder = entries[key]
    return load(key, entry, folder)


def get(key):
    return cached(key, str(LOCAL))
