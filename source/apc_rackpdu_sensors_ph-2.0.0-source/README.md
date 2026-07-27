# APC RackPDU Temperature/Humidity Sensors 2.0.0

Checkmk 2.5 SNMP checks for external temperature and humidity sensors connected to APC Rack PDUs.

## Attribution

- Original APC RackPDU sensor work: Marius Rieder
- Community package maintenance: Philipp H.
- Developed with assistance from ChatGPT

## Included checks

- `apc_rackpdu_sensor_temp`
  - Temperature in degrees Celsius
  - APC sensor status
  - Device-configured high warning and maximum critical thresholds
- `apc_rackpdu_sensor_humidity`
  - Relative humidity in percent
  - APC sensor status
  - Device-configured low warning and minimum critical thresholds

## Compatibility

- Checkmk 2.5
- Check API v2
- APC Rack PDU 2G devices exposing the `rPDU2SensorTempHumidity` PowerNet-MIB tables

## Install source manually

Copy both Python files from:

`src/local/lib/python3/cmk_addons/plugins/apc_rackpdu_sensors/agent_based/`

to:

`~/local/lib/python3/cmk_addons/plugins/apc_rackpdu_sensors/agent_based/`

Then run:

```bash
python3 -m py_compile \
  ~/local/lib/python3/cmk_addons/plugins/apc_rackpdu_sensors/agent_based/*.py
cmk-validate-plugins
cmk -R
```

## License

GPL-2.0-only.
