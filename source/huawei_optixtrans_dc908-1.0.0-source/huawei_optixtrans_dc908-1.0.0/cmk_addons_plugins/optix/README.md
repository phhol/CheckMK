# Huawei OptiXtrans DC908 for Checkmk

Checkmk monitoring and HW/SW inventory plug-ins for Huawei OptiXtrans DC908 multiplexers.

## Attribution

- Author: **Philipp H.**
- Developed with assistance from **ChatGPT**.
- This is a community project. It is not an official Huawei or Checkmk product.

## Tested versions

- Checkmk: **2.5.0p4**
- Huawei OptiXtrans DC908 firmware: **V100R021C10SPC300**
- Reported NE software version for that firmware: **5.223.21.26**

Other versions may work, but have not been verified by the author.

## Features

- SNMP hardware detection by DC908 hardware type, not by hostname.
- Fan state services.
- Current alarm summary.
- Dedicated circuit and optical-path alarm services.
- HW/SW inventory for the chassis, boards, modules, fans, power and mapped circuits.
- Optional SSH special agent for RX/TX optical power.
- Optical-power thresholds via Checkmk's standard `dom` ruleset.
- RX/TX deviation monitoring against values saved during service discovery.

## Hardware detection

The SNMP plug-ins require both:

1. A Huawei enterprise `sysObjectID` below `.1.3.6.1.4.1.2011`.
2. The SCC board e-label OID
   `.1.3.6.1.4.1.2011.2.25.4.70.10.10.10.1.2.41`
   containing `OptiXtrans DC908`.

This removes the original site-specific hostname matching. If a different DC908 firmware exposes a different SCC e-label or OID, detection may need adjustment.

## Important hardware-profile limitation

Hardware detection is generic for a DC908, but the included circuit names and SSH optical-power port map describe the tested installation profile:

| Service | CLI port |
|---|---|
| Dark Fibre 200G L1 | `0/5/255/1` |
| Dark Fibre 200G L2 | `0/5/255/2` |
| C3 - 100G Core LAG | `0/5/255/5` |
| C5 - SAN FC32G | `0/5/255/7` |
| C6 - SAN FC32G | `0/5/255/8` |
| LIN/LOUT | `0/7/255/1` |

The dedicated alarm mapping also assumes the tested board layout, notably boards 5 and 7 and line frequencies 192.1/192.2 THz. Review `OPTIX_CIRCUITS`, `PORT_METADATA`, `CIRCUITS` and `PORTS` before using the package on a differently commissioned DC908.

## Requirements

- Checkmk 2.5.0p4 or later within the 2.5 release series.
- SNMP access to the DC908.
- For the optional optical-power special agent:
  - SSH access to the DC908.
  - A read-only CLI account is strongly recommended.
  - Paramiko must be available in the Checkmk site Python environment.

Check Paramiko as the site user:

```bash
python3 -c 'import paramiko; print(paramiko.__version__)'
```

## Installation

As the Checkmk site user:

```bash
mkp add /path/to/huawei_optixtrans_dc908-1.0.0.mkp
mkp enable huawei_optixtrans_dc908 1.0.0
cmk -R
```

The MKP command works in Checkmk Community. The graphical Extension Packages manager is available only in commercial editions.

## Host configuration

For SNMP-only checks and inventory, configure the host for SNMP monitoring.

For SSH optical-power collection, configure the host with:

- SNMP enabled.
- Checkmk agent set to **Configured API integrations, no Checkmk agent**.
- Rule: **Huawei OptiX optical power via SSH**.
- SSH username and password. Use the Checkmk password store rather than embedding a clear-text password in rules.

The special agent runs these read-only CLI commands for every configured port:

```text
display optical-inpower port <port>
display optical-outpower port <port>
```

## Service discovery

Discover SNMP services:

```bash
cmk -IIv --detect-plugins=optix_fan_probe,optix_active_alarms,optix_link_health HOST
```

Discover SSH optical-power services after configuring the special-agent rule:

```bash
cmk -IIv --detect-plugins=optix_power HOST
```

### Commissioned optical-power references

`optix_power` stores current RX and TX values as reference parameters during discovery. A later full rediscovery of `optix_power` replaces those references.

Therefore, do not run this casually when historical deviation from the commissioned values matters:

```bash
cmk -II --detect-plugins=optix_power HOST
```

Use a normal service check to refresh current measurements without resetting references:

```bash
cmk -nvp --detect-plugins=optix_power HOST
```

## Checks provided

- `optix_fan_probe`
- `optix_active_alarms`
- `optix_link_health`
- `optix_power`
- HW/SW inventory: `optix_dc908_inventory`

## Security

The special agent receives the SSH password from the Checkmk ruleset/password store and passes it to the local data-source program. Use a dedicated read-only device account and restrict management-plane access to the Checkmk server.

## Support and warranty

Provided as community software under GPL-2.0-only, without warranty. Test it on a non-production Checkmk site and compare the discovered board, alarm and optical-power data with the DC908 CLI/WebGUI before production use.
