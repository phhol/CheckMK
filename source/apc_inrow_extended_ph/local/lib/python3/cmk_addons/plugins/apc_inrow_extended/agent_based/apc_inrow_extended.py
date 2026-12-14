"""Additional read-only APC PowerNet cooling telemetry, Checkmk agent API v2."""
from math import isfinite
from cmk.agent_based.v2 import (CheckPlugin, SNMPSection, SNMPTree, Service,
    Result, Metric, State, startswith)

BASE = '.1.3.6.1.4.1.318.1.1.27.1'
TABLES = ('status', 'extended', 'config')
# (table, exact description, exact unit, metric, output multiplier)
GROUPS = {
    'Hydraulics': [('extended','Chilled Water Flow','L/s','apc_cooling_water_flow',1),
                   ('extended','Chilled Water Valve Position','%','apc_cooling_valve',1)],
    'Capacity': [('status','Cool Output','kW','apc_cooling_output_w',1000),
                 ('status','Cool Demand','kW','apc_cooling_demand_w',1000)],
    'Electrical': [('status','Unit Power','W','apc_cooling_power_w',1),
                   ('status','Unit Energy','kWh','apc_cooling_energy_kwh',1)],
    'Filter': [('extended','Filter Differential Pressure','Pa','apc_cooling_filter_pa',1),
               ('status','Air Filter','hr','apc_cooling_filter_hours',1)],
    'Runtime': [('status','Unit','hr','apc_cooling_unit_hours',1)] + [
        ('status',f'Fan {i}','hr',f'apc_cooling_fan_{i}_hours',1) for i in range(1,9)],
    'Setpoints': [('config','Supply Air Setpoint','C','apc_cooling_supply_setpoint',1),
                  ('config','Maximum Chilled Water Flow','L/s','apc_cooling_max_water_flow',1),
                  ('config','Percent Glycol','%','apc_cooling_glycol',1)],
    'Group Capacity': [('status','Group Cool Output','kW','apc_cooling_group_output_w',1000),
                       ('status','Group Cool Demand','kW','apc_cooling_group_demand_w',1000)],
}
# Group values are per-device observations of the group, never additive.
def parse(tables):
    result = {}
    conflicts = set()
    for table, rows in zip(TABLES, tables, strict=True):
        for row in rows:
            if len(row) != 4:
                continue
            desc, raw, unit, scale = row
            try:
                divisor = float(scale)
                value = float(raw) / divisor
            except (ValueError, ZeroDivisionError, TypeError):
                continue
            if divisor <= 0 or not isfinite(value):
                continue
            key = (table, desc.strip(), unit.strip())
            if key in result and result[key] != value:
                conflicts.add(key)
            result[key] = value
    for key in conflicts:
        result.pop(key, None)
    return result

def discover(section):
    for name, fields in GROUPS.items():
        if any(tuple(f[:3]) in section for f in fields):
            yield Service(item=name)

def check(item, section):
    fields = GROUPS.get(item, ())
    values = []
    for table, desc, unit, metric, multiplier in fields:
        value = section.get((table, desc, unit))
        if value is None:
            continue
        if (unit == '%' and not 0 <= value <= 100) or (unit != 'C' and value < 0):
            continue
        values.append((desc, value, unit))
        yield Metric(metric, value * multiplier)
    if not values:
        yield Result(state=State.UNKNOWN, summary='No valid readings')
        return
    if item == 'Hydraulics':
        a = section.get(('extended','Entering Chilled Water Temperature','C'))
        b = section.get(('extended','Leaving Chilled Water Temperature','C'))
        if a is not None and b is not None:
            yield Metric('apc_cooling_water_delta_k', b-a)
            values.append(('Water delta T',b-a,'K'))
    yield Result(state=State.OK, summary=', '.join(f'{d}: {v:g} {u}' for d,v,u in values))

snmp_section_apc_inrow_extended = SNMPSection(
    name='apc_inrow_extended',
    detect=startswith('.1.3.6.1.2.1.1.1.0', 'APC Web/SNMP Management Card'),
    fetch=[SNMPTree(base=BASE+suffix, oids=['2','3','4','5']) for suffix in
           ('.4.1.2.1','.6.1.2.1','.5.1.2.1')],
    parse_function=parse,
)
check_plugin_apc_inrow_extended = CheckPlugin(
    name='apc_inrow_extended', service_name='Cooling %s',
    discovery_function=discover, check_function=check,
)
