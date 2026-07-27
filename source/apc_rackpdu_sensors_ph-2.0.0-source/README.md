# APC RackPDU sensor check 2.0.0 source

This archive contains the recovered source for the APC RackPDU temperature sensor Checkmk extension.

## Credits

- Original plugin copyright: Marius Rieder, 2021
- Community package maintenance: Philipp H.
- Prepared with assistance from ChatGPT

## Included source

`src/local/lib/check_mk/base/plugins/agent_based/apc_rackpdu_sensor_temp.py`

The plugin discovers APC RackPDU temperature sensors through SNMP and uses the warning and critical thresholds configured on the APC device.

## Important

This source archive was reconstructed from the recoverable plugin source associated with the earlier package. No additional humidity source file was present in the available material. Verify the file list against the installed 2.0.0 MKP before publishing it as an exact byte-for-byte source release.

## License

GNU General Public License version 2 or later, matching the original source header.
