# APC InRow Extended for Checkmk

Development snapshot 0.1.0. Target Checkmk 2.5 agent-based API v2. Read-only PowerNet-MIB analog telemetry, complementing native APC checks. No SNMP SET operations. No site-specific data included.

Seven service groups: hydraulics, capacity, electrical, filter, runtime, setpoints, group capacity. Exact descriptions and units are matched; invalid and conflicting readings are excluded. Energy is an absolute device counter (kWh), not interval consumption. Group readings must never be summed across units. No alarm thresholds in this telemetry-only prototype. The broad APC sysDescr detection may query other APC devices; restrict testing to known cooling hosts and refine detection before rollout.

## Tests
`python3 tests/test_parser.py` tests parsing and metric conversion with API doubles. Real Checkmk import, stored-walk discovery, graph units and MKP packaging still require site validation. Do not install in production yet. The dashboard renderer and graphing definitions are not included in this snapshot.

## Proposed upstream
https://github.com/phhol/CheckMK (publication not performed).
