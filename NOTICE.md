# Where this comes from

Robo Macro is licensed GPL-3.0 (LICENSE.md). If you share it, keep these files with it.

- `hivemind/` and `models/` come from [Hive Mind](https://github.com/HiveMindMacro/HiveMindMacro), commit 944bfec (GPL-3.0), including the routes to Robo Bear and the drive shop. `hivemind/rbc.py` was changed on 2026-12-30; its first lines say how. Hive Mind's window, Discord, updater and other features were left out.
- Hive Mind contains templates and walking routes from [Natro Macro](https://github.com/NatroTeam/NatroMacro) (GPL-3.0).
- `models/PP-OCRv6_*.onnx` are PaddleOCR models by Baidu, converted by RapidOCR (Apache-2.0). `models/field_hivemind.onnx` was trained from Ultralytics YOLO11n (AGPL-3.0).
- `hivemind/data/beequip_stats.json` comes from the Bee Swarm Simulator Wiki (CC BY-SA).
- `robo/routes.json` (paths) and `hivemind/seek.py` (token detection) come from Diamond Bee Macro 1.1 (GPL-3.0), added 2026-12-30. The paths in it were converted from [Natro Macro](https://github.com/NatroTeam/NatroMacro) v1.1.2 by the Natro Team and its contributors (GPL-3.0).
- `hivemind/drift.py` (drift correction), added 2027-01-02: the sprinkler finder is from [Natro Macro](https://github.com/NatroTeam/NatroMacro) v1.2.0 by the Natro Team (GPL-3.0), the correction on the way and the picture of the middle from Diamond Bee Macro 1.1 (GPL-3.0), both changed.
- The upgrade names in `robo/plan.py` come from [ROBO_GUIDE](https://github.com/Edgar-GIT/ROBO_GUIDE) (MIT).
