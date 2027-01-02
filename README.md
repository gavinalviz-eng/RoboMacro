# Robo Macro

**[Download RoboMacro.zip](https://github.com/gavinalviz-eng/RoboMacro/raw/main/RoboMacro.zip)** (92 MB, Windows)

It runs on the official, signed Python from python.org, which is in the zip, and has no exe of its own: antivirus programs often take a new, unsigned exe for a virus. If yours still blocks it, use **[RoboMacro-no-exe.zip](https://github.com/gavinalviz-eng/RoboMacro/raw/main/RoboMacro-no-exe.zip)**: the same macro with no program files at all. For that one you install Python from python.org yourself.

A Bee Swarm Simulator macro that only does the Robo Bear Challenge. Windows only.

## Set up

1. Right-click `RoboMacro.zip`, choose **Extract All**, and open the `RoboMacro` folder. Keep everything in it together. It needs nothing else installed. (With `RoboMacro-no-exe.zip` instead: extract it and install 64-bit Python 3.11 to 3.14 with "Add python.exe to PATH" ticked.)
2. Double-click `RoboMacro.bat`. (Updating? Copy your old `settings` folder next to it first.) It makes a `settings` folder next to itself for your settings, the log and the pictures.
3. Open **Setup and path test**. Set your hive slot, movespeed, bee count, hive colour, glider and sprinkler.
4. In the game: be at your own hive, normal PC layout, any window size of about 1920x1080, and own a Glider or Parachute.
5. Click **Run path test**. It should end with PASSED for both Robo Bear and the drive shop.
6. Set your upgrades, materials and drives, then press F3. F4 pauses, F5 stops.

You need 35 bees for the Pepper and Coconut fields; with fewer it uses Strawberry and Dandelion.

## What it does each round

1. Buys the drives you ticked, if you have the cogs.
2. Flies to Robo Bear, starts the round, and picks a quest, a bee and your upgrades.
3. Goes to the field the quest needs and gathers until the quest is done. Goo quests use Gumdrops: put them in your hotbar and pick that slot in the **Challenge** tab. It presses the key every 2 seconds while it walks and doesn't open your inventory. It won't start until you pick a slot or turn off goo quests.
4. Uses your materials for that round.

Then it goes back to Robo Bear for the next round, or ends the challenge at the round you set.

## Good to know

- **Drives on the Digital Bee.** The game gives a drive to the Digital Bee only when that bee was picked in this challenge. With "Only use drives if I have Digital Bee" ticked, no drive is touched until the macro sees it in your active bees. With the recommended bee order it always picks the Digital Bee when it is offered, so keep it at the top of your own order too. One drive of each colour goes in per reset.
- **Materials.** Eggs and jellies are refused, because changing your hive ends the challenge.
- **Cog Amulets.** When the game asks, it keeps your old one.
- **Upgrades** the macro can't afford are skipped. "Cogs to keep for upgrades" stops the drive shop from taking them all.

## Getting around

The macro resets only when it has to. It walks from field to field, and back to the red cannon and Robo Bear after a round, using a map of the game. It still resets when:

- it leaves Robo Bear for a field it has no way to yet (see below),
- it isn't sure where it is, or a path missed,
- a drive is due and one was already used since the last reset (the game needs a reset in between),
- the backpack is more than 60% full (a reset empties it),
- a reset is quicker than the way on foot. The log says each time why it reset.

**Paths that come with it:** Rose, Pine Tree, Cactus, Pumpkin, Strawberry and Spider. They were recorded in the real game by the macro's owner. A path you teach yourself replaces the one that came with it. If one misses twice with your glider or speed, the macro leaves it out and resets instead.

**Let it find the quickest ways:** open **Travel** and click **Find ways to all fields**. From Robo Bear it tries flying and walking to each field, the quickest option first. It checks from above that it landed in the right field, times it, and keeps the quickest way that works twice. It can also go through a nearer field when that's quicker. This can take a few hours and uses no Robo Pass. You can stop it, and it goes on from there next time. Do it on a private server without speed buffs.

**Test going from field to field:** open **Travel** and click **Test field to field**. It goes to every field once without gathering, straight from one to the next, and the log says which ways work on your PC and which miss. It takes about 10 minutes and no Robo Pass.

**Or show it a way yourself:** open **Travel**, pick a field and click **Teach it**. The macro goes to Robo Bear, then a green note at the top of the screen says it's your turn: go to the field with W A S D and Space, turn the camera only with the `,` and `.` keys, and stand still in the middle for 4 seconds. It checks the field, walks the way once by itself, and keeps it if that worked. Taught paths are in the `settings` folder, so they are still there after a restart. A path that misses twice in a row in a challenge is left out for three days; teach it again to use it sooner.

**When a way misses,** the next try takes another one: on foot instead of by cannon, or the other way round.

**Position check:** when it lands in a field it looks at the ground from above and matches it with the map. While it gathers it keeps watching for your sprinkler and for the quest going up. Your Supreme sprinkler also keeps its count of where you stand right. It corrects drift once a second while it walks, and after every lap it goes back to the middle. If the sprinkler is hidden or isn't a Supreme one, it compares the ground with a picture it took there at the start. If bubbles or walls hide a field's edges, it goes by the colours of the flowers around you. With no sign of the sprinkler or the quest for 14 seconds it looks from above again, and goes back if it's in the wrong place. The line under the buttons shows what it sees.

**Sprinkler:** pick yours and its hotbar slot in **Setup and path test**. It's placed at the start of every gather, and placed again if it doesn't show.

## Which bee it picks

The **Bee priority** tab holds an order for each hive colour. Of the bees Robo Bear offers, the macro takes the one highest in the list for your colour (set in **Setup and path test**). Move bees up and down as you like; **Recommended order** brings the ready-made one back.

The ready-made orders:

- **Blue** follows the numbered pick order in [cixgaming's blue hive guide](https://cixgaming.com/articles/bee-swarm-robo-bear-challenge-blue-hive/): Digital, Vicious and Tadpole, then the bees that make Focus, then fighters, with Buoyant last.
- **Red** follows [Output Lag](https://outputlag.com/guides/bee-swarm-robo-bear-challenge/): Digital, Vicious, then the Focus bees with Precise and Spicy, Vector late, and Festive, Baby, Puppy and Gummy at the end.
- **White**: no guide gives an order for it, so this one is put together from the general advice of Output Lag and [BSSMeta](https://bssmeta.org/database/activities/robo-bear-challenge), with Vector higher.

The guides name groups of bees, not all 46 one by one, so the places inside a group are a judgement call.

With "Prioritize bees that are in hive combos" on (**Challenge** tab), a bee that belongs to a combo moves up, the more so the closer the combo is to complete, and a bee that completes one goes before almost everything. The top bee of your list still goes first. Combos that need a mutation are left out, because the bee menu doesn't show mutations. So are The Accelerators and Walk On The Wild Side, because they halve one of your boosts. Untick it to go by the list alone.

## Mechsquitos and tokens

With "Dodge Mechsquito shots and Cogmowers" on (**Challenge** tab), the macro watches for Mechsquitos while it gathers. One that hangs still is aiming, and it shoots at the spot where you are at that moment. So when you're walking along its line of fire, the macro takes a few steps to the side, and makes up for them later. It also steps out of the way of Cogmowers in every round. It doesn't dodge while it places a sprinkler or uses items.

It can also go for the bees' tokens, the most important ones for your hive colour first. That needs a trained model that knows the tokens, and none comes with the macro. Put an `.onnx` file in `settings/models` and start again. The log then says `Tokens: using ...`.

## Going fast

To save time, the macro:
- converts only part of a full backpack while a round's clock runs, and leaves one that isn't half full alone. Between rounds it empties it.
- counts your cogs in the Inventory only when there can be enough for a drive.
- ends the challenge for its rewards when a round is as good as lost (it would need almost three times the pace).

While a round's clock runs it resets when that is quicker than walking. "Also reset between rounds" does the same there; off at first, so between rounds it resets only when it has to.

**Which field:** for each goal it weighs how much of that color grows in a field (and how big the flowers are) against the way there from where you are, Robo Bear or the last field, and takes the quickest order for the whole quest. White and blue, for example, is Pumpkin and then Pine Tree. It skips Rose, Spider and Stump unless the quest names them: the first two have mobs that kill you with only a few bees, and in Stump the bees attack the snail instead of collecting. When nothing counts for 45 seconds it tries another goal first.

**Round 10 (and 20):** the quest wants 10 Cogmowers and a lot of pollen, and those Cogmowers don't come to you. They stand in three groups: 4 in Clover, Bamboo or Pineapple, 3 in Strawberry, Dandelion or Sunflower, and 3 in Cactus, Pumpkin or Pine Tree. The macro plans the quickest tour through those fields, looks around in each, stays a few tiles from the Cogmowers it finds and never in front of them while your bees attack. If pollen the quest wants grows in that field, it farms it while it walks around them. What's still missing it collects after the last one. To play it, set "End after finishing round" to 10 or more. Stingers help there: set them on the **Materials** tab.

"Use every Robo Pass I have" keeps starting new challenges until the passes are gone. Otherwise it stops after "Robo Passes it may use".

A round finished within 3:45 gives extra cogs, so faster rounds also mean more drives. At the end of each challenge the log says where the time went.

## Robo Passes

Before every challenge it opens your Inventory, scrolls to the Robo Passes and counts them; the log shows how many you have.

**Challenge** tab: set how many Robo Passes it may use. **Robo Passes** tab: let it get more when you run out.
- **Buy with tickets:** 50 tickets each, at most as many as you set each time you press Start. It buys only as many as it still may use, and you can hold 10.
- **Free one:** it takes the free pass when its 22 hours are over.

Both dispensers stand behind the 30 Bee Gate, so you need 30 bees. Press "Test the Robo Pass path" first: it walks there until it worked 10 times in a row and never presses E. If the path misses for you, put your own in `settings/paths/Robo Pass.txt`.

## Walking speed

The macro holds the keys only as long as your speed calls for. It works that out like this:
- **Your own speed:** before each round, never in one, it reads Movespeed from the game's Settings menu, so a wrong number in the Setup tab does no harm. You can turn that off there.
- **Buffs:** it looks at the buff icons about ten times a second while you walk, counts the steps taken before it noticed a change again with the right speed, and knows Haste (each stack), Bear Morphs, Gummy Morph, Haste+, Oil, Super Smoothie and Mechsquito Toxin, also in the middle of a walk.
- **Robo Bear upgrades:** Client-Side, Overfit: Blue and Stack Overflow change your speed without an icon. When it buys one it counts that.
- **Hasty Bee:** a gifted one makes you walk 15% faster, but in a challenge only while it is picked. The macro counts the bonus from the moment it picks a gifted Hasty Bee, and takes it off when your hive has one that isn't picked.
- **Check:** the first time each of these comes up it reads your speed again at the start of the round, which takes a few seconds, and corrects itself when the game says something else.

## Between rounds and at the end

All through a round the macro watches the round's panel ten times a second, also while it walks or uses items. When the panel goes away or the end screen shows, it stops what it is doing and goes on. The log says how fast it noticed.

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
