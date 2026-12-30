# Robo Macro

**[Download RoboMacro.exe](https://github.com/gavinalviz-eng/RoboMacro/raw/main/RoboMacro.exe)** (87 MB, Windows)

A Bee Swarm Simulator macro that only does the Robo Bear Challenge. Windows only.

## Set up

1. Get `RoboMacro.exe` and put it in a folder of its own. It needs nothing else installed. (From source instead: install 64-bit Python 3.11 to 3.14 with "Add python.exe to PATH" ticked, then run `RoboMacro.bat`.)
2. Double-click it. It takes a few seconds to open. It makes a `settings` folder next to itself for your settings, the log and the pictures.
3. Open **Setup and path test**. Set your hive slot, movespeed, bee count, hive colour and glider.
4. In the game: be at your own hive, normal PC layout, any window size of about 1920x1080, and own a Glider or Parachute.
5. Click **Run path test**. It should end with PASSED for both Robo Bear and the drive shop.
6. Set your upgrades, materials and drives, then press F3. F4 pauses, F5 stops.

You need 35 bees for the Pepper and Coconut fields; with fewer it uses Strawberry and Dandelion.

## What it does each round

1. Buys the drives you ticked, if you have the cogs.
2. Flies to Robo Bear, starts the round, and picks a quest, a bee and your upgrades.
3. Goes to the field the quest needs and gathers until the quest is done. Goo quests use Gumdrops.
4. Uses your materials for that round.

Then it goes back to Robo Bear for the next round, or ends the challenge at the round you set.

## Good to know

- **Drives on the Digital Bee.** The game gives a drive to the Digital Bee only when that bee was picked in this challenge. With "Only use drives if I have Digital Bee" ticked, no drive is touched until the macro sees it in your active bees. It always picks the Digital Bee when it is offered. One drive of each colour goes in per reset.
- **Materials.** Eggs and jellies are refused, because changing your hive ends the challenge.
- **Cog Amulets.** When the game asks, it keeps your old one.
- **Upgrades** the macro can't afford are skipped. "Cogs to keep for upgrades" stops the drive shop from taking them all.

## Between rounds and at the end

After every round the macro goes back to Robo Bear by itself, from anywhere on the map, and starts the next one. It resets your character, which puts you at your hive, and takes the cannon from there. If Roblox disconnects it rejoins, claims a hive and carries on.

With "End the challenge at a certain round" ticked, it finishes that round, then quits and claims the rewards. The game's Quit button only shows during a round, so it starts the next round just to press it. Unticked, it keeps going until a round is lost.

## If a path misses

The macro checks for the game's own "Robo Bear" or "Shop" prompt before it does anything. If it isn't there, it resets and tries again, up to 5 times.

If the path test fails:

- Check the hive slot and movespeed first. Those cause most misses.
- Look at the pictures in `settings/captures/<date>/missed`.
- You can write your own route in `settings/paths/Robo Bear.txt` or `settings/paths/Drive Shop.txt`. One step per line: `cannon`, `w 6.5 s` (walk 6.5 tiles holding S), `down d`, `wait 1.6`, `up d`, `tap space`, `jump 0.1`, `rot r 2` (turn the camera).

Macros are used at your own risk. The log is in `settings/log.txt`.

To build the exe on Windows: `pip install -r requirements.txt pyinstaller`, then `pyinstaller build/RoboMacro.spec`.
