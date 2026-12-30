# Robo Macro

**[Download RoboMacro.zip](https://github.com/gavinalviz-eng/RoboMacro/raw/main/RoboMacro.zip)** (91 MB, Windows)

If your antivirus blocks that one, use **[RoboMacro-no-exe.zip](https://github.com/gavinalviz-eng/RoboMacro/raw/main/RoboMacro-no-exe.zip)**. It has no exe in it: it runs the same macro with Python, which you install from python.org.

A Bee Swarm Simulator macro that only does the Robo Bear Challenge. Windows only.

## Set up

1. Right-click `RoboMacro.zip`, choose **Extract All**, and open the `RoboMacro` folder. Keep `RoboMacro.exe` and the `_internal` folder together. It needs nothing else installed. (With `RoboMacro-no-exe.zip` instead: extract it, install 64-bit Python 3.11 to 3.14 with "Add python.exe to PATH" ticked, then run `RoboMacro.bat`.)
2. Double-click `RoboMacro.exe`. (Updating? Copy your old `settings` folder next to it first.) It makes a `settings` folder next to itself for your settings, the log and the pictures.
3. Open **Setup and path test**. Set your hive slot, movespeed, bee count, hive colour, glider and sprinkler.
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

## Getting around

The macro resets only when it has to. It walks from field to field, and back to the red cannon and Robo Bear after a round, using a map of the game. It still resets when:

- it leaves Robo Bear for a field it has no way to yet (see below),
- it isn't sure where it is, or a path missed,
- a drive is due and one was already used since the last reset (the game needs a reset in between),
- the way on foot would take much longer, or the round is running out of time.

**Let it find the quickest ways:** open **Travel** and click **Find ways to all fields**. From Robo Bear it tries flying and walking to each field, the quickest option first. It checks from above that it landed in the right field, times it, and keeps the quickest way that works twice. It can also go through a nearer field when that's quicker. This can take a few hours and uses no Robo Pass. You can stop it, and it goes on from there next time. Do it on a private server without speed buffs.

**Or show it a way yourself:** open **Travel**, pick a field and click **Teach it**. The macro goes to Robo Bear, then a green note at the top of the screen says it's your turn: go to the field with W A S D and Space, turn the camera only with the `,` and `.` keys, and stand still in the middle for 4 seconds. It checks the field, walks the way once by itself, and keeps it if that worked. Taught paths are in the `settings` folder, so they are still there after a restart. A path that misses twice in a row in a challenge is left out for three days; teach it again to use it sooner.

**Position check:** when it lands in a field it looks at the ground from above and matches it with the map. While it gathers it keeps watching for your sprinkler and for the quest going up. With no sign of either for 14 seconds it looks from above again, and goes back if it's in the wrong place. The line under the buttons shows what it sees.

**Sprinkler:** pick yours and its hotbar slot in **Setup and path test**. It's placed at the start of every gather, and placed again if it doesn't show.

## Hive combos

With "Prioritize bees that are in hive combos" on (**Challenge** tab), the bee it picks each round is the one that brings a hive combo closest to complete with the bees already picked. Digital Bee still goes first, because the drives go onto it. Combos that need a mutation are left out, because the bee menu doesn't show mutations. So are The Accelerators and Walk On The Wild Side, because they halve one of your boosts. Untick it to pick by the normal bee ranking.

## Between rounds and at the end

After every round the macro goes back to Robo Bear by itself and starts the next one. If Roblox disconnects it rejoins, claims a hive and carries on.

With "End the challenge at a certain round" ticked, it finishes that round, then quits and claims the rewards. The game's Quit button only shows during a round, so it starts the next round just to press it. Unticked, it keeps going until a round is lost.

## If a path misses

The macro checks for the game's own "Robo Bear" or "Shop" prompt before it does anything. If it isn't there, it resets and tries again, up to 5 times.

If the path test fails:

- Check the hive slot and movespeed first. Those cause most misses.
- Look at the pictures in `settings/captures/<date>/missed`.
- You can write your own route in `settings/paths/Robo Bear.txt` or `settings/paths/Drive Shop.txt`. One step per line: `cannon`, `w 6.5 s` (walk 6.5 tiles holding S), `down d`, `wait 1.6`, `up d`, `tap space`, `jump 0.1`, `rot r 2` (turn the camera).

Macros are used at your own risk. The log is in `settings/log.txt`.

To build the exe on Windows: `pip install -r requirements.txt pyinstaller`, then `pyinstaller build/RoboMacro.spec`. That makes the folder `dist/RoboMacro`.
