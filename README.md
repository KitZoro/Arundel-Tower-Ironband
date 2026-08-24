ARUNDEL TOWER: IRONBAND
======================

A hybrid branch: Arundel Tower's 100-floor liberation campaign with an
Angband-inspired roguelike structure.  It is fully graphical; the dungeon is
never represented with ASCII characters.

RUN ON LINUX
------------
Recommended:
    ./PLAY-IRONBAND

PLAY-IRONBAND is a real native x86-64 Linux executable launcher, not a .sh file.
Terminal fallback:
    python3 arundel_tower_ironband.py

Requires Python 3.10+ and pygame 2.5+.
If pygame is missing:
    python3 -m pip install --user pygame

CONTROLS
--------
WASD / arrows       Cardinal movement / attack
Y U B N / numpad    Diagonal movement / attack
Shift + move        Rabbit Dash / Ferret Squeeze
E / Space           Race ability
F                   Free nearby indoctrinated slave
G                   Pick up floor item
I                   Inventory/equipment
H                   Quick-use a medical kit
. / numpad 5        Wait one turn
M                   Toggle music/SFX
F5 / F9             Save / load
F11 / Alt+Enter     Fullscreen
Esc                 Close inventory / quit

THE "BABY" BETWEEN THE TWO GAMES
--------------------------------
From Arundel Tower:
- Edwin Skycross's infiltration mission.
- 100 floors and the ten named Arundel bosses.
- Rabbit, Fox, Ferret, Chicken and Cat player races.
- Race abilities, freed slaves, 25% rescue healing, enemy progression.
- Existing 2:12-per-track soundtrack and the Arundel Tower setting.

From Angband / classic roguelikes:
- Larger procedural room-and-corridor floors.
- Scrolling camera rather than one tiny fixed arena.
- Fog of war and persistent explored-map memory.
- Line-of-sight awareness and ranged attacks.
- Diagonal movement and wait command.
- Ground loot, pack inventory and three equipment slots.
- Depth-scaled weapons, armor and charms.
- Loot drops from enemies and bosses.
- White Worm Masses that reproduce -- but with a hard population cap and
  one-birth-per-turn budget so they cannot recreate the old freeze problem.

PERFORMANCE DESIGN
------------------
- The renderer draws only the 28x20 visible viewport, never all 60x40 cells.
- The game blocks on pygame.event.wait() while idle instead of burning CPU at
  60/144/240 Hz doing nothing.
- Monster turns are completed before rendering begins.
- Crowded turns use a cached occupied-cell dictionary.
- White Worm Mass reproduction is capped at 36 worms and one birth per turn.
- Duplicate SFX are coalesced within each turn and unused sounds are dropped.
- Autosaves happen after real turns, not every frame.

SAVE FILE
---------
arundel_ironband_save.json
This is deliberately separate from regular Arundel Tower saves because the map,
inventory, equipment and fog-of-war state are different.
