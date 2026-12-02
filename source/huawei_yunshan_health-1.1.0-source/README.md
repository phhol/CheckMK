# Huawei YunShan Health 1.1.0

Huawei YunShan hardware health checks for Checkmk 2.5. Provides CPU, memory, chassis temperature and powersupply checks for CloudEngine S575/S675 YunShan switches with clean plugin IDs and compact model-family service names.

## Included checks and limitations

Fixed thresholds: CPU/memory 80/90%, temperature 75/85 C. Board names are grouped by model family; identical models can collide. No performance metrics emitted.

## Attribution

Community package maintenance: Philipp H.
Developed with assistance from ChatGPT.

## Compatibility

Checkmk 2.5.0p4 or later (Check API v2). Community runtime validation pending.

## Installation

Install the corresponding MKP through Setup > Extension packages, or copy `src/local/` into the site `~/local/` directory. Do not install both ways. Validate plugins and review discovery and pending changes before activation.

## License

GPL-2.0-only (proposed; confirm publication rights before release).
