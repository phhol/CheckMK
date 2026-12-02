# Huawei Entity Optical w S5755 0.0.8-yunshan

Huawei entity optical DOM addon for Checkmk 2.5. Patched to support S5755/YunShan signed RX/TX optical power values while keeping old VRP behaviour.

## Included checks and limitations

Temperature, voltage, bias current and RX/TX optical power with deviation monitoring. Positive power values are interpreted as legacy VRP magnitudes; signed negative values are retained. -1 is valid; -255 is rejected for RX/TX. Uses built-in temperature, current_with_item, voltage and dom rulesets.

## Attribution

Original author: thl-cmk (Th.L.; see source header).
Original project: https://thl-cmk.hopto.org/checkmk/huawei/huawei_entity_optical
Upstream download advertised: 0.0.6-20260503 (exact base revision not independently verified).
YunShan compatibility modifications: Philipp H. Deviation extension based on Checkmk PR #211 by agabellini.
Community package maintenance: Philipp H.
Developed with assistance from ChatGPT.

## Compatibility

Checkmk 2.5.0p4 or later (Check API v2). Community runtime validation pending.

## Installation

Install the corresponding MKP through Setup > Extension packages, or copy `src/local/` into the site `~/local/` directory. Do not install both ways. Validate plugins and review discovery and pending changes before activation.

## License

GPL-2.0-or-later, as declared by the upstream project. Original source notice retained. See LICENSE.
