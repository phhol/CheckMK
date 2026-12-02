# Huawei CE6881 Health 1.0.1

Huawei CE6881 stack health checks for Checkmk 2.5. Provides CPU, memory, board temperature and PSU checks for CE6881-48S6CQ stack members using fixed OIDs to avoid slow entity walks.

## Included checks and limitations

Fixed thresholds: CPU/memory 80/90%, temperature 70/80 C. Fixed indices for up to four stack members. PSU discovery requires presence. No performance metrics emitted.

## Attribution

Community package maintenance: Philipp H.
Developed with assistance from ChatGPT.

## Compatibility

Checkmk 2.5.0p4 or later (Check API v2). Community runtime validation pending.

## Installation

Install the corresponding MKP through Setup > Extension packages, or copy `src/local/` into the site `~/local/` directory. Do not install both ways. Validate plugins and review discovery and pending changes before activation.

## License

GPL-2.0-only (proposed; confirm publication rights before release).
