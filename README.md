# Checkmk Extensions

Community extensions for Checkmk monitoring,
network infrastructure, power and cooling,
and extension lifecycle management.

Maintained by **Philipp H.**

## Available packages

### Extension Management

| Extension | Version | Minimum Checkmk | Download | Source |
|---|---|---|---|---|
| BA MKP Update Manager | `1.0.0-rc.3` | 2.5.0p23 | [MKP](https://raw.githubusercontent.com/phhol/CheckMK/main/mkp/ba_mkp_manager-1.0.0-rc.3.mkp) | [Source](source/ba_mkp_manager-1.0.0-rc.3) |
| MKP Maintenance - BA Fork | `1.1.1+ba.5` | 2.4.0 | [MKP](https://raw.githubusercontent.com/phhol/CheckMK/main/mkp/mkp_maintenance-1.1.1%2Bba.5.mkp) | [Source](source/mkp_maintenance-1.1.1%2Bba.5) |

### APC Power and Cooling

| Extension | Version | Minimum Checkmk | Download | Source |
|---|---|---|---|---|
| APC InRow Extended | `0.1.0` | 2.5.0p23 | [MKP](https://raw.githubusercontent.com/phhol/CheckMK/main/mkp/apc_inrow_extended_ph-0.1.0.mkp) | [Source](source/apc_inrow_extended_ph-0.1.0) |
| APC RackPDU Sensors | `2.0.0` | 2.5.0p4 | [MKP](https://raw.githubusercontent.com/phhol/CheckMK/main/mkp/apc_rackpdu_sensors_ph-2.0.0.mkp) | [Source](source/apc_rackpdu_sensors_ph-2.0.0-source) |
| APC RackPDU Sensors | `2.1.0` | 2.5.0p23 | [MKP](https://raw.githubusercontent.com/phhol/CheckMK/main/mkp/apc_rackpdu_sensors_ph-2.1.0.mkp) | [Source](source/apc_rackpdu_sensors_ph-2.1.0) |
| APC Symmetra Sensors | `1.0.0` | 2.5.0p23 | [MKP](https://raw.githubusercontent.com/phhol/CheckMK/main/mkp/apc_symmetra_sensors_ph-1.0.0.mkp) | [Source](source/apc_symmetra_sensors_ph-1.0.0) |
| APC Symmetra Sensors | `1.0.1` | 2.5.0p23 | [MKP](https://raw.githubusercontent.com/phhol/CheckMK/main/mkp/apc_symmetra_sensors_ph-1.0.1.mkp) | [Source](source/apc_symmetra_sensors_ph-1.0.1) |

### Huawei Network Monitoring

| Extension | Version | Minimum Checkmk | Download | Source |
|---|---|---|---|---|
| Huawei CE6881 Health | `1.0.1` | 2.5.0p4 | [MKP](https://raw.githubusercontent.com/phhol/CheckMK/main/mkp/huawei_ce6881_health-1.0.1.mkp) | [Source](source/huawei_ce6881_health-1.0.1-source) |
| Huawei Entity Optical DOM | `0.0.10-yunshan` | 2.5.0p4 | [MKP](https://raw.githubusercontent.com/phhol/CheckMK/main/mkp/huawei_entity_optical-0.0.10-yunshan.mkp) | [Source](source/huawei_entity_optical-0.0.10-yunshan) |
| Huawei Entity Optical DOM | `0.0.8-yunshan` | 2.5.0p4 | [MKP](https://raw.githubusercontent.com/phhol/CheckMK/main/mkp/huawei_entity_optical-0.0.8-yunshan.mkp) | [Source](source/huawei_entity_optical-0.0.8-yunshan-source) |
| Huawei OptiXtrans DC908 | `1.0.0` | 2.5.0p4 | [MKP](https://raw.githubusercontent.com/phhol/CheckMK/main/mkp/huawei_optixtrans_dc908-1.0.0.mkp) | [Source](source/huawei_optixtrans_dc908-1.0.0-source) |
| Huawei YunShan Health | `1.1.0` | 2.5.0p4 | [MKP](https://raw.githubusercontent.com/phhol/CheckMK/main/mkp/huawei_yunshan_health-1.1.0.mkp) | [Source](source/huawei_yunshan_health-1.1.0-source) |

## Installation

Download the appropriate MKP for your Checkmk version.
Install it through the Checkmk extension management
interface or as the OMD site user:

```bash
mkp add package.mkp
mkp enable package_name package_version
```

Review compatibility before installation.
Test updates before deploying them to production.

## BA MKP Update Manager

The BA MKP Update Manager integrates with the
corresponding MKP Maintenance BA fork.

- Native extension management
- Manual update checks
- Package source and version overview
- Backup and rollback safeguards
- Protected self-update handling

## Repository structure

- `mkp/` - Installable Checkmk extension packages.
- `source/` - Available extension source code.
- `LICENSE` - Repository license information.

## License and credits

See the repository license and individual package
license and copyright notices.

Original upstream authors retain their copyright.
Local extensions and modifications are maintained
by Philipp H.

## Support

Use GitHub Issues for bug reports and feature requests.
Do not include credentials, internal hostnames,
SNMP communities or confidential configuration data.
