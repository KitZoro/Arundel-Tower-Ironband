from __future__ import annotations

import json
import math
import os
import random
from dataclasses import asdict, dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

MAP_W = 60
MAP_H = 40
SAVE_VERSION = 2

# Cell values.  The renderer decides how these look; the core never uses ASCII.
FLOOR = 0
WALL = 1

RACES = {
    "Rabbit": {"hp": 70, "attack": 9, "defense": 2, "speed": 5, "skill": "Dash"},
    "Fox": {"hp": 90, "attack": 14, "defense": 3, "speed": 4, "skill": "Feint"},
    "Ferret": {"hp": 85, "attack": 12, "defense": 4, "speed": 4, "skill": "Slip Away / Squeeze"},
    "Chicken": {"hp": 78, "attack": 10, "defense": 2, "speed": 4, "skill": "Scramble"},
    "Cat": {"hp": 82, "attack": 13, "defense": 2, "speed": 4, "skill": "Nine Lives"},
}

BOSSES = {
    10: ("Warden Brakk", "Cat", "Intake Warden"),
    20: ("The Chain Sisters", "Ferret", "Transport Overseers"),
    30: ("Quartermaster Vuld", "Bear", "Warehouse Master"),
    40: ("Matron Hale", "Fox", "Conditioning Director"),
    50: ("Captain Rook", "Wolf", "Barracks Commander"),
    60: ("Sister Bellweather", "Sheep", "Industrial Supervisor"),
    70: ('Dr. Glebachnik', "Ferret", 'Head of "Science" & "Marketing"'),
    80: ("Lady Vespera", "Cat", "Director of Intelligence"),
    90: ("Sir Thornon", "Rabbit", "Knight of Arundel"),
    100: ("Sir John Arundel", "Fox", "Master of the Network"),
}

ZONES = [
    (1, 10, "Front Companies & Intake"),
    (11, 20, "Security & Transport"),
    (21, 30, "Warehouses"),
    (31, 40, "Slave Processing"),
    (41, 50, "Barracks"),
    (51, 60, "Industrial Levels"),
    (61, 70, 'Glebachnik "Science" & Propaganda'),
    (71, 80, "Executive Intelligence"),
    (81, 90, "Private Military"),
    (91, 99, "Inner Fortress"),
    (100, 100, "Arundel Penthouse"),
]


def zone_name(floor: int) -> str:
    for a, b, name in ZONES:
        if a <= floor <= b:
            return name
    return "Arundel Tower"


def clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


@dataclass
class Item:
    uid: int
    name: str
    kind: str
    x: int = -1
    y: int = -1
    attack: int = 0
    defense: int = 0
    max_hp: int = 0
    heal: int = 0
    value: int = 0
    tier: int = 0
    flavor: str = ""

    @property
    def slot(self) -> Optional[str]:
        return self.kind if self.kind in ("weapon", "armor", "charm") else None

    def summary(self) -> str:
        parts: List[str] = []
        if self.attack:
            parts.append(f"ATK +{self.attack}")
        if self.defense:
            parts.append(f"DEF +{self.defense}")
        if self.max_hp:
            parts.append(f"HP +{self.max_hp}")
        if self.heal:
            parts.append(f"heal {self.heal}")
        return ", ".join(parts) if parts else self.flavor


@dataclass
class Entity:
    x: int
    y: int
    name: str
    hp: int
    max_hp: int
    attack: int
    defense: int
    kind: str
    race: str = ""
    hostile: bool = True
    boss: bool = False
    stunned: int = 0
    awake: bool = False
    multiply: bool = False
    ranged: bool = False
    role: str = ""

    @property
    def alive(self) -> bool:
        return self.hp > 0


@dataclass
class Player(Entity):
    floor: int = 1
    level: int = 1
    xp: int = 0
    gold: int = 0
    freed: int = 0
    kills: int = 0
    cooldown: int = 0
    nine_lives_used: bool = False
    scramble_ready: bool = True
    attack_bonus: int = 0
    defense_bonus: int = 0
    message: str = "Edwin Skycross entrusted you with the mission."
    inventory: List[Item] = field(default_factory=list)
    equipment: Dict[str, Optional[Item]] = field(default_factory=lambda: {"weapon": None, "armor": None, "charm": None})

    @classmethod
    def create(cls, race: str) -> "Player":
        stats = RACES[race]
        return cls(1, 1, "Elite Soldier", stats["hp"], stats["hp"], stats["attack"], stats["defense"], "player", race, False)

    def need_xp(self) -> int:
        return 35 + self.level * 20

    @property
    def gear_attack(self) -> int:
        return sum(i.attack for i in self.equipment.values() if i)

    @property
    def gear_defense(self) -> int:
        return sum(i.defense for i in self.equipment.values() if i)

    @property
    def gear_hp(self) -> int:
        return sum(i.max_hp for i in self.equipment.values() if i)

    @property
    def effective_max_hp(self) -> int:
        return self.max_hp + self.gear_hp

    @property
    def effective_attack(self) -> int:
        return self.attack + self.gear_attack + self.attack_bonus

    @property
    def effective_defense(self) -> int:
        return self.defense + self.gear_defense + self.defense_bonus


class Game:
    """Pure game logic for Arundel Tower: Ironband.

    The renderer is deliberately separate so crowded turns do not spend time
    drawing while monster AI is running.  A small event queue tells the UI what
    sounds/notifications occurred.
    """

    def __init__(self, race: str, seed: Optional[int] = None):
        if race not in RACES:
            raise ValueError(f"Unknown race: {race}")
        self.rng = random.Random(seed)
        self.seed = seed
        self.player = Player.create(race)
        self.state = "play"
        self.turn = 0
        self.grid: List[List[int]] = [[WALL] * MAP_W for _ in range(MAP_H)]
        self.obstacles: Set[Tuple[int, int]] = set()
        self.stairs: Tuple[int, int] = (MAP_W - 2, MAP_H - 2)
        self.enemies: List[Entity] = []
        self.items: List[Item] = []
        self.discovered: Set[Tuple[int, int]] = set()
        self.visible: Set[Tuple[int, int]] = set()
        self.messages: List[str] = []
        self.events: List[str] = []
        self.next_uid = 1
        self.generate_floor(first=True)

    # ---------- utility / serialization ----------
    def log(self, message: str, event: Optional[str] = None) -> None:
        self.player.message = message
        self.messages.append(message)
        self.messages = self.messages[-8:]
        if event:
            self.events.append(event)

    def pop_events(self) -> List[str]:
        out, self.events = self.events, []
        return out

    def music_track(self) -> str:
        if self.state == "victory":
            return "victory"
        if self.state == "gameover":
            return "defeat"
        floor = self.player.floor
        if floor == 100:
            return "final"
        if floor in BOSSES:
            return "boss"
        if floor <= 30:
            return "tower_low"
        if floor <= 60:
            return "tower_mid"
        return "tower_high"

    def enemy_rank(self, floor: Optional[int] = None) -> Tuple[str, int]:
        floor = self.player.floor if floor is None else floor
        if floor <= 20:
            return "Recruit", 0
        if floor <= 40:
            return "Trained", 1
        if floor <= 60:
            return "Veteran", 2
        if floor <= 80:
            return "Elite", 3
        if floor <= 99:
            return "Blackguard", 4
        return "Inner Guard", 5

    def progression_stats(self, floor: int, kind: str = "guard", boss: bool = False) -> Tuple[int, int, int]:
        _, tier = self.enemy_rank(floor)
        if boss:
            hp = 220 + floor * 12 + tier * 75
            attack = 19 + floor // 2 + tier * 5
            defense = 5 + floor // 8 + tier * 2
            if floor == 100:
                hp, attack, defense = 1650, 62, 21
            return hp, attack, defense
        if kind == "slave":
            return 24 + floor * 2 + tier * 10, 5 + floor // 5 + tier * 2, 1 + floor // 15 + tier
        if kind == "worm":
            return 12 + floor + tier * 4, 4 + floor // 7 + tier, max(0, tier - 1)
        return 34 + floor * 3 + tier * 28, 8 + floor // 3 + tier * 4, 1 + floor // 8 + tier * 2

    def ranked_guard_name(self, race: str, floor: int) -> str:
        rank, tier = self.enemy_rank(floor)
        base = "Rabbit Collaborator" if race == "Rabbit" else f"{race} Enforcer"
        return base if tier == 0 else f"{rank} {base}"

    def to_dict(self) -> dict:
        p = self.player
        pdata = {
            "x": p.x, "y": p.y, "race": p.race, "hp": p.hp, "max_hp": p.max_hp,
            "attack": p.attack, "defense": p.defense, "floor": p.floor, "level": p.level,
            "xp": p.xp, "gold": p.gold, "freed": p.freed, "kills": p.kills,
            "cooldown": p.cooldown, "nine_lives_used": p.nine_lives_used,
            "scramble_ready": p.scramble_ready,
            "inventory": [asdict(i) for i in p.inventory],
            "equipment": {k: (asdict(v) if v else None) for k, v in p.equipment.items()},
        }
        return {
            "version": SAVE_VERSION,
            "state": self.state,
            "turn": self.turn,
            "next_uid": self.next_uid,
            "grid": self.grid,
            "obstacles": [list(v) for v in sorted(self.obstacles)],
            "stairs": list(self.stairs),
            "discovered": [list(v) for v in sorted(self.discovered)],
            "player": pdata,
            "enemies": [asdict(e) for e in self.enemies if e.alive],
            "items": [asdict(i) for i in self.items],
            "messages": self.messages[-8:],
        }

    def save(self, path: str, quiet: bool = False) -> None:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, indent=2)
        os.replace(tmp, path)
        if not quiet:
            self.log("Mission saved.", "save")

    @classmethod
    def load(cls, path: str) -> "Game":
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if data.get("version") != SAVE_VERSION:
            raise ValueError("This save belongs to a different Ironband version.")
        pd = data["player"]
        g = cls(pd["race"], seed=0)
        p = g.player
        for attr in ("x", "y", "hp", "max_hp", "attack", "defense", "floor", "level", "xp", "gold", "freed", "kills", "cooldown", "nine_lives_used", "scramble_ready"):
            setattr(p, attr, pd[attr])
        p.inventory = [Item(**i) for i in pd.get("inventory", [])]
        p.equipment = {k: (Item(**v) if v else None) for k, v in pd.get("equipment", {}).items()}
        for slot in ("weapon", "armor", "charm"):
            p.equipment.setdefault(slot, None)
        g.state = data.get("state", "play")
        g.turn = int(data.get("turn", 0))
        g.next_uid = int(data.get("next_uid", 1))
        g.grid = data["grid"]
        g.obstacles = {tuple(v) for v in data.get("obstacles", [])}
        g.stairs = tuple(data["stairs"])
        g.discovered = {tuple(v) for v in data.get("discovered", [])}
        g.enemies = [Entity(**e) for e in data.get("enemies", [])]
        g.items = [Item(**i) for i in data.get("items", [])]
        g.messages = list(data.get("messages", []))[-8:]
        g.update_fov()
        g.log("Save loaded.", "load")
        return g

    # ---------- map generation / FOV ----------
    def carve_room(self, rect: Tuple[int, int, int, int]) -> None:
        x, y, w, h = rect
        for yy in range(y, y + h):
            for xx in range(x, x + w):
                self.grid[yy][xx] = FLOOR

    def carve_h(self, x1: int, x2: int, y: int) -> None:
        for x in range(min(x1, x2), max(x1, x2) + 1):
            self.grid[y][x] = FLOOR

    def carve_v(self, y1: int, y2: int, x: int) -> None:
        for y in range(min(y1, y2), max(y1, y2) + 1):
            self.grid[y][x] = FLOOR

    @staticmethod
    def rooms_overlap(a: Tuple[int, int, int, int], b: Tuple[int, int, int, int], margin: int = 1) -> bool:
        ax, ay, aw, ah = a
        bx, by, bw, bh = b
        return not (ax + aw + margin <= bx or bx + bw + margin <= ax or ay + ah + margin <= by or by + bh + margin <= ay)

    @staticmethod
    def room_center(r: Tuple[int, int, int, int]) -> Tuple[int, int]:
        x, y, w, h = r
        return x + w // 2, y + h // 2

    def generate_floor(self, first: bool = False) -> None:
        p = self.player
        p.nine_lives_used = False
        p.scramble_ready = True
        p.cooldown = max(0, p.cooldown - 1)
        self.grid = [[WALL] * MAP_W for _ in range(MAP_H)]
        self.obstacles = set()
        self.enemies = []
        self.items = []
        self.discovered = set()

        rooms: List[Tuple[int, int, int, int]] = []
        target_rooms = 10 + min(5, p.floor // 20)
        for _ in range(180):
            if len(rooms) >= target_rooms:
                break
            w = self.rng.randint(5, 10)
            h = self.rng.randint(4, 8)
            x = self.rng.randint(2, MAP_W - w - 3)
            y = self.rng.randint(2, MAP_H - h - 3)
            room = (x, y, w, h)
            if any(self.rooms_overlap(room, r) for r in rooms):
                continue
            self.carve_room(room)
            if rooms:
                x1, y1 = self.room_center(rooms[-1])
                x2, y2 = self.room_center(room)
                if self.rng.random() < 0.5:
                    self.carve_h(x1, x2, y1)
                    self.carve_v(y1, y2, x2)
                else:
                    self.carve_v(y1, y2, x1)
                    self.carve_h(x1, x2, y2)
            rooms.append(room)

        # Extremely defensive fallback: the generator should never produce fewer than two rooms.
        if len(rooms) < 2:
            rooms = [(2, 2, 10, 8), (MAP_W - 13, MAP_H - 10, 10, 8)]
            self.grid = [[WALL] * MAP_W for _ in range(MAP_H)]
            for r in rooms:
                self.carve_room(r)
            x1, y1 = self.room_center(rooms[0]); x2, y2 = self.room_center(rooms[1])
            self.carve_h(x1, x2, y1); self.carve_v(y1, y2, x2)

        p.x, p.y = self.room_center(rooms[0])
        self.stairs = self.room_center(rooms[-1])

        # Furniture/cover.  Keep it sparse so corridors remain readable and movement fast.
        floor_cells = [
            (x, y) for y in range(2, MAP_H - 2) for x in range(2, MAP_W - 2)
            if self.grid[y][x] == FLOOR
            and all(self.grid[y + dy][x + dx] == FLOOR for dx, dy in ((1,0),(-1,0),(0,1),(0,-1)))
        ]
        self.rng.shuffle(floor_cells)
        for x, y in floor_cells[: 18 + min(20, p.floor // 4)]:
            if (x, y) in (self.stairs, (p.x, p.y)):
                continue
            if self.chebyshev((x, y), (p.x, p.y)) < 3 or self.chebyshev((x, y), self.stairs) < 2:
                continue
            self.obstacles.add((x, y))

        boss_floor = p.floor in BOSSES
        enemy_count = 7 + min(15, p.floor // 6)
        if boss_floor:
            enemy_count = max(6, enemy_count - 2)

        enemy_races = ["Fox", "Fox", "Cat", "Cat", "Ferret", "Ferret", "Rabbit"]
        prey_slave_races = ["Rabbit", "Rabbit", "Chicken", "Chicken", "Deer", "Mouse", "Sheep", "Goat"]
        for _ in range(enemy_count):
            spot = self.free_spot(min_dist=7)
            if not spot:
                break
            x, y = spot
            roll = self.rng.random()
            # Angband nod: reproducing white worm masses appear on early/mid floors,
            # but have a hard population cap and one birth budget per turn.
            if 3 <= p.floor <= 35 and roll < 0.07:
                hp, atk, de = self.progression_stats(p.floor, "worm")
                self.enemies.append(Entity(x, y, "White Worm Mass", hp, hp, atk, de, "worm", "Worm", True, False, multiply=True))
            elif roll < 0.27:
                race = self.rng.choice(prey_slave_races)
                hp, atk, de = self.progression_stats(p.floor, "slave")
                self.enemies.append(Entity(x, y, "Indoctrinated Slave", hp, hp, atk, de, "slave", race))
            else:
                race = self.rng.choice(enemy_races)
                hp, atk, de = self.progression_stats(p.floor, "guard")
                ranged = race == "Fox" and p.floor >= 35
                self.enemies.append(Entity(x, y, self.ranked_guard_name(race, p.floor), hp, hp, atk, de, "guard", race, ranged=ranged))

        if boss_floor:
            name, race, role = BOSSES[p.floor]
            spot = self.free_spot(min_dist=14) or self.free_spot(0) or self.stairs
            hp, atk, de = self.progression_stats(p.floor, "boss", True)
            self.enemies.append(Entity(spot[0], spot[1], name, hp, hp, atk, de, "boss", race, True, True, ranged=True, role=role))

        # Angband-like floor loot: equipment gets stronger with depth.
        for _ in range(3 + self.rng.randint(0, 2)):
            spot = self.free_item_spot()
            if spot:
                self.items.append(self.generate_item(p.floor, *spot))
        # Ensure medical supplies are not vanishingly rare.
        if self.rng.random() < 0.75:
            spot = self.free_item_spot()
            if spot:
                self.items.append(self.make_medkit(p.floor, *spot))

        self.update_fov()
        self.log(f"Floor {p.floor}: {zone_name(p.floor)}" + (f" — {BOSSES[p.floor][0]} is here." if boss_floor else ""), "stairs" if not first else None)

    def passable(self, x: int, y: int, ignore_obstacle: bool = False) -> bool:
        return 0 <= x < MAP_W and 0 <= y < MAP_H and self.grid[y][x] == FLOOR and (ignore_obstacle or (x, y) not in self.obstacles)

    def free_spot(self, min_dist: int = 0) -> Optional[Tuple[int, int]]:
        for _ in range(500):
            x = self.rng.randint(1, MAP_W - 2)
            y = self.rng.randint(1, MAP_H - 2)
            if not self.passable(x, y):
                continue
            if self.chebyshev((x, y), (self.player.x, self.player.y)) < min_dist:
                continue
            if (x, y) == self.stairs or self.enemy_at(x, y):
                continue
            return x, y
        return None

    def free_item_spot(self) -> Optional[Tuple[int, int]]:
        for _ in range(300):
            spot = self.free_spot(3)
            if spot and not any((i.x, i.y) == spot for i in self.items):
                return spot
        return None

    @staticmethod
    def bresenham(x0: int, y0: int, x1: int, y1: int) -> Iterable[Tuple[int, int]]:
        dx = abs(x1 - x0); sx = 1 if x0 < x1 else -1
        dy = -abs(y1 - y0); sy = 1 if y0 < y1 else -1
        err = dx + dy
        while True:
            yield x0, y0
            if x0 == x1 and y0 == y1:
                return
            e2 = 2 * err
            if e2 >= dy:
                err += dy; x0 += sx
            if e2 <= dx:
                err += dx; y0 += sy

    def line_of_sight(self, x0: int, y0: int, x1: int, y1: int) -> bool:
        first = True
        for x, y in self.bresenham(x0, y0, x1, y1):
            if first:
                first = False
                continue
            if (x, y) == (x1, y1):
                return True
            if self.grid[y][x] == WALL or (x, y) in self.obstacles:
                return False
        return True

    def update_fov(self, radius: int = 9) -> None:
        p = self.player
        vis: Set[Tuple[int, int]] = set()
        for y in range(max(0, p.y - radius), min(MAP_H, p.y + radius + 1)):
            for x in range(max(0, p.x - radius), min(MAP_W, p.x + radius + 1)):
                if (x - p.x) ** 2 + (y - p.y) ** 2 > radius * radius:
                    continue
                if self.line_of_sight(p.x, p.y, x, y):
                    vis.add((x, y))
        self.visible = vis
        self.discovered.update(vis)

    # ---------- items / inventory ----------
    def new_uid(self) -> int:
        uid = self.next_uid
        self.next_uid += 1
        return uid

    def generate_item(self, floor: int, x: int, y: int) -> Item:
        tier = min(6, 1 + floor // 18)
        quality_roll = self.rng.random()
        quality = 0 if quality_roll < 0.48 else (1 if quality_roll < 0.78 else (2 if quality_roll < 0.94 else 3))
        power = tier + quality
        kind = self.rng.choices(["weapon", "armor", "charm", "medkit"], weights=[34, 31, 20, 15])[0]
        prefixes = ["Service", "Tempered", "Veteran", "Heroic", "Skyforged", "Liberator's", "Veritas"]
        prefix = prefixes[min(len(prefixes) - 1, max(0, power - 1))]
        if kind == "weapon":
            base = self.rng.choice(["Baton", "Sabre", "Short Blade", "Shock Truncheon", "Officer's Sword"])
            return Item(self.new_uid(), f"{prefix} {base}", kind, x, y, attack=2 + power * 2, value=12 * power, tier=power, flavor="A weapon taken from Arundel's own stores.")
        if kind == "armor":
            base = self.rng.choice(["Field Coat", "Chain Vest", "Guard Plate", "Padded Jacket", "Tower Harness"])
            return Item(self.new_uid(), f"{prefix} {base}", kind, x, y, defense=1 + power, max_hp=max(0, power - 2) * 3, value=13 * power, tier=power, flavor="Protective gear scavenged in the tower.")
        if kind == "charm":
            base = self.rng.choice(["Ring of Resolve", "Veritas Badge", "Skycross Token", "Silver Charm", "Liberation Seal"])
            atk = power // 2
            defense = (power + 1) // 2
            hp = max(0, power - 1) * 2
            return Item(self.new_uid(), f"{prefix} {base}", kind, x, y, attack=atk, defense=defense, max_hp=hp, value=15 * power, tier=power, flavor="A small symbol that steadies the hand.")
        return self.make_medkit(floor, x, y)

    def make_medkit(self, floor: int, x: int, y: int) -> Item:
        heal = 28 + floor // 3
        return Item(self.new_uid(), "Field Medical Kit", "medkit", x, y, heal=heal, value=15, flavor="Restores health immediately.")

    def ground_items_at(self, x: int, y: int) -> List[Item]:
        return [i for i in self.items if (i.x, i.y) == (x, y)]

    def pickup(self) -> bool:
        p = self.player
        here = self.ground_items_at(p.x, p.y)
        if not here:
            self.log("There is nothing here to pick up.")
            return False
        if len(p.inventory) >= 20:
            self.log("Your pack is full.")
            return False
        item = here[0]
        self.items.remove(item)
        item.x = item.y = -1
        p.inventory.append(item)
        self.log(f"Picked up {item.name} ({item.summary()}).", "pickup")
        return True

    def equip_or_use(self, index: int) -> bool:
        p = self.player
        if not (0 <= index < len(p.inventory)):
            return False
        item = p.inventory[index]
        if item.kind == "medkit":
            if p.hp >= p.effective_max_hp:
                self.log("You are already at full health.")
                return False
            p.hp = min(p.effective_max_hp, p.hp + item.heal)
            p.inventory.pop(index)
            self.log(f"You use {item.name} and recover {item.heal} HP.", "heal")
            self.advance_turn()
            return True
        slot = item.slot
        if slot:
            old = p.equipment.get(slot)
            p.equipment[slot] = item
            p.inventory.pop(index)
            if old:
                p.inventory.append(old)
            p.hp = min(p.hp, p.effective_max_hp)
            self.log(f"Equipped {item.name} ({item.summary()}).", "equip")
            return True
        return False

    def drop_item(self, index: int) -> bool:
        p = self.player
        if not (0 <= index < len(p.inventory)):
            return False
        item = p.inventory.pop(index)
        item.x, item.y = p.x, p.y
        self.items.append(item)
        self.log(f"Dropped {item.name}.", "drop")
        return True

    def quick_heal(self) -> bool:
        for idx, item in enumerate(self.player.inventory):
            if item.kind == "medkit":
                return self.equip_or_use(idx)
        self.log("You have no medical kit in your pack.")
        return False

    # ---------- player actions ----------
    @staticmethod
    def chebyshev(a: Tuple[int, int], b: Tuple[int, int]) -> int:
        return max(abs(a[0] - b[0]), abs(a[1] - b[1]))

    def enemy_at(self, x: int, y: int) -> Optional[Entity]:
        # Enemy counts are capped, but use a tight loop with alive first for the hot path.
        for e in self.enemies:
            if e.alive and e.x == x and e.y == y:
                return e
        return None

    def occupied(self, x: int, y: int, ignore: Optional[Entity] = None) -> bool:
        if (x, y) == (self.player.x, self.player.y):
            return True
        return any(e.alive and e is not ignore and e.x == x and e.y == y for e in self.enemies)

    def blocked(self, x: int, y: int, entities: bool = True) -> bool:
        if not self.passable(x, y):
            return True
        return entities and self.occupied(x, y)

    def move_player(self, dx: int, dy: int, shifted: bool = False) -> bool:
        if self.state != "play" or (dx == 0 and dy == 0):
            return False
        p = self.player
        nx, ny = p.x + dx, p.y + dy
        target = self.enemy_at(nx, ny)
        if target:
            self.attack(target)
            self.advance_turn()
            return True

        if not self.passable(nx, ny):
            # Rabbit vaults furniture; Ferret can squeeze through one wall/obstacle.
            bx, by = nx + dx, ny + dy
            if p.race == "Rabbit" and (nx, ny) in self.obstacles and self.passable(bx, by) and not self.occupied(bx, by):
                p.x, p.y = bx, by
                self.log("Rabbit Vault! You clear the obstacle.", "move")
                self.advance_turn(); return True
            if p.race == "Ferret" and shifted:
                if p.cooldown > 0:
                    self.log(f"Squeeze is ready in {p.cooldown} turns.")
                    return False
                if 0 < bx < MAP_W - 1 and 0 < by < MAP_H - 1 and self.grid[by][bx] == FLOOR and (bx, by) not in self.obstacles and not self.occupied(bx, by):
                    p.x, p.y = bx, by
                    p.cooldown = 3
                    self.log("Ferret Squeeze! You slip through the barrier.", "move")
                    self.advance_turn(); return True
            self.log("Something blocks your path.")
            return False

        if self.occupied(nx, ny):
            return False
        p.x, p.y = nx, ny
        self.events.append("move")
        # Angband-style items stay on the floor until explicitly picked up.
        here = self.ground_items_at(nx, ny)
        if here:
            self.log(f"You see {here[0].name}. Press G to pick it up.")
        if (nx, ny) == self.stairs:
            if any(e.alive and e.boss for e in self.enemies):
                self.log("The security lift is locked while the floor commander lives.", "locked")
            elif p.floor == 100:
                self.state = "victory"
                self.log("Sir John is dead. Arundel Tower is liberated.", "victory")
                return True
            else:
                p.floor += 1
                self.generate_floor()
                return True
        self.advance_turn()
        return True

    def dash(self, dx: int, dy: int) -> bool:
        p = self.player
        if p.race != "Rabbit":
            return self.move_player(dx, dy)
        if p.cooldown > 0:
            self.log(f"Dash is ready in {p.cooldown} turns.")
            return False
        moved = 0
        for _ in range(3):
            nx, ny = p.x + dx, p.y + dy
            if self.enemy_at(nx, ny) or self.grid[ny][nx] == WALL:
                break
            if (nx, ny) in self.obstacles:
                bx, by = nx + dx, ny + dy
                if not self.passable(bx, by) or self.occupied(bx, by):
                    break
                p.x, p.y = bx, by; moved += 2
            elif self.passable(nx, ny) and not self.occupied(nx, ny):
                p.x, p.y = nx, ny; moved += 1
            else:
                break
        if not moved:
            self.log("No room to dash.")
            return False
        p.cooldown = 4
        self.log(f"Rabbit Dash! You burst {moved} tiles through the tower.", "move")
        self.advance_turn()
        return True

    def attack(self, e: Entity) -> None:
        p = self.player
        # Angband-like hit roll: depth matters, but misses never dominate the game.
        hit_chance = clamp(82 + p.level - e.defense * 2, 55, 96)
        if self.rng.randrange(100) >= hit_chance:
            self.log(f"You miss {e.name}.", "miss")
            return
        dmg = max(1, p.effective_attack - e.defense + self.rng.randint(-2, 4))
        if p.race == "Fox":
            nearby = sum(1 for o in self.enemies if o.alive and o is not e and self.chebyshev((o.x, o.y), (e.x, e.y)) <= 2)
            if nearby == 0:
                dmg += 4 + p.level
        crit = p.race == "Cat" and self.rng.random() < 0.18
        if crit:
            dmg *= 2
            self.log(f"Critical pounce! {dmg} damage to {e.name}.", "critical")
        else:
            self.log(f"You hit {e.name} for {dmg}.", "hit")
        e.hp -= dmg
        if e.hp <= 0:
            self.kill_enemy(e)

    def kill_enemy(self, e: Entity) -> None:
        p = self.player
        p.kills += 1
        p.gold += 35 if e.boss else (10 if e.kind == "guard" else 5)
        xp = 45 if e.boss else (13 if e.kind == "guard" else 8)
        self.gain_xp(xp)
        if e.kind == "slave":
            self.log("The indoctrinated slave collapses. Arundel forced you to fight one of his victims.", "defeat_enemy")
        elif e.boss:
            self.log(f"{e.name} is defeated! The security lift unlocks.", "boss_down")
        else:
            self.log(f"{e.name} defeated.", "defeat_enemy")
        # Loot drop: a single object, never a pile of per-monster effects.
        if self.rng.random() < (0.75 if e.boss else 0.24):
            item = self.generate_item(self.player.floor + (8 if e.boss else 0), e.x, e.y)
            self.items.append(item)

    def gain_xp(self, amount: int) -> None:
        p = self.player
        p.xp += amount
        leveled = False
        while p.xp >= p.need_xp():
            need = p.need_xp()
            p.xp -= need
            p.level += 1
            p.max_hp += 8
            p.attack += 2
            p.defense += 1
            p.hp = p.effective_max_hp
            leveled = True
        if leveled:
            self.log(f"Level {p.level}! Your wounds close and your skills improve.", "level")

    def try_free(self) -> bool:
        p = self.player
        candidates = [e for e in self.enemies if e.alive and e.kind == "slave" and self.chebyshev((e.x, e.y), (p.x, p.y)) <= 2]
        if not candidates:
            self.log("No indoctrinated slave is close enough to reach.")
            return False
        e = min(candidates, key=lambda q: self.chebyshev((q.x, q.y), (p.x, p.y)))
        chance = 0.50 + min(0.30, p.freed * 0.015)
        if self.rng.random() < chance:
            e.hp = 0
            p.freed += 1
            self.gain_xp(16)
            heal = max(1, math.ceil(p.effective_max_hp * 0.25))
            before = p.hp
            p.hp = min(p.effective_max_hp, p.hp + heal)
            self.log(f"You free the {e.race}. The rescue restores {p.hp - before} HP.", "free")
        else:
            self.log("You reach out, but the conditioning still holds.", "fail")
        self.advance_turn()
        return True

    def use_skill(self) -> bool:
        p = self.player
        if p.cooldown > 0:
            self.log(f"{RACES[p.race]['skill']} is ready in {p.cooldown} turns.")
            return False
        if p.race == "Rabbit":
            self.log("Dash ready: hold Shift while moving.")
            return False
        if p.race == "Fox":
            near = [e for e in self.enemies if e.alive and self.chebyshev((e.x, e.y), (p.x, p.y)) <= 2]
            if not near:
                self.log("No enemy is close enough to feint.")
                return False
            e = min(near, key=lambda q: self.chebyshev((q.x, q.y), (p.x, p.y)))
            e.stunned = 1; p.cooldown = 5
            self.log(f"You feint. {e.name} loses its next action.", "skill")
        elif p.race == "Ferret":
            p.defense_bonus = 5; p.cooldown = 5
            self.log("Slip Away: +5 defense for the next monster turn.", "skill")
        elif p.race == "Chicken":
            p.scramble_ready = True; p.cooldown = 6
            self.log("Scramble reset: the next incoming hit may be dodged.", "skill")
        elif p.race == "Cat":
            self.log("Nine Lives is passive: once per floor, a fatal blow leaves you at 1 HP.")
            return False
        self.advance_turn()
        return True

    def wait(self) -> None:
        self.log("You wait and listen.")
        self.advance_turn()

    # ---------- enemy AI ----------
    def advance_turn(self) -> None:
        if self.state != "play":
            return
        p = self.player
        self.turn += 1
        if p.cooldown > 0:
            p.cooldown -= 1
        p.defense_bonus = max(0, p.defense_bonus - 1)
        self.enemy_turns()
        self.update_fov()

    def enemy_turns(self) -> None:
        p = self.player
        _, tier = self.enemy_rank()
        aggro = 8 + tier
        # Cache occupied cells once, then update it as enemies move.  This avoids
        # repeated O(n²) scans in worm/guard-heavy rooms.
        occupied: Dict[Tuple[int, int], Entity] = {(e.x, e.y): e for e in self.enemies if e.alive}
        worm_count = sum(1 for e in self.enemies if e.alive and e.multiply)
        birth_budget = 1  # hard budget per player action: no exponential CPU spike
        newborns: List[Entity] = []

        for e in list(self.enemies):
            if not e.alive:
                continue
            if e.stunned > 0:
                e.stunned -= 1
                continue
            dist = self.chebyshev((e.x, e.y), (p.x, p.y))
            if dist <= aggro or (e.x, e.y) in self.visible:
                e.awake = True
            if not e.awake:
                continue
            if dist <= 1:
                self.enemy_attack(e)
                if self.state == "gameover":
                    return
                continue

            if e.ranged and 3 <= dist <= 6 and self.line_of_sight(e.x, e.y, p.x, p.y):
                chance = 0.16 if not e.boss else 0.21
                if self.rng.random() < chance:
                    dmg = max(1, e.attack // 2 - p.effective_defense // 3 + self.rng.randint(0, 4))
                    self.damage_player(dmg, f"{e.name} lands a ranged strike for {dmg}.")
                    if self.state == "gameover":
                        return
                    continue

            if e.multiply and birth_budget and worm_count < 36 and self.rng.random() < 0.11:
                options = [(e.x + dx, e.y + dy) for dx, dy in ((1,0),(-1,0),(0,1),(0,-1))]
                self.rng.shuffle(options)
                for nx, ny in options:
                    if self.passable(nx, ny) and (nx, ny) not in occupied and (nx, ny) != (p.x, p.y):
                        hp, atk, de = self.progression_stats(p.floor, "worm")
                        baby = Entity(nx, ny, "White Worm Mass", hp, hp, atk, de, "worm", "Worm", multiply=True, awake=True)
                        newborns.append(baby); occupied[(nx, ny)] = baby
                        worm_count += 1; birth_budget -= 1
                        break

            # Greedy 8-direction pursuit.  It is cheap, readable, and good enough
            # for a room/corridor roguelike without A* on every monster every turn.
            dx = 0 if e.x == p.x else (1 if p.x > e.x else -1)
            dy = 0 if e.y == p.y else (1 if p.y > e.y else -1)
            candidates = [(dx, dy)]
            if dx and dy:
                candidates += [(dx, 0), (0, dy)]
            elif dx:
                candidates += [(dx, 1), (dx, -1), (0, 1), (0, -1)]
            else:
                candidates += [(1, dy), (-1, dy), (1, 0), (-1, 0)]
            if e.multiply and self.rng.random() < 0.35:
                self.rng.shuffle(candidates)
            moved = False
            for mx, my in candidates:
                if mx == 0 and my == 0:
                    continue
                nx, ny = e.x + mx, e.y + my
                if (nx, ny) == (p.x, p.y):
                    continue
                if self.passable(nx, ny) and (nx, ny) not in occupied:
                    occupied.pop((e.x, e.y), None)
                    e.x, e.y = nx, ny
                    occupied[(nx, ny)] = e
                    moved = True
                    break
                # Species tricks from Arundel Tower.
                bx, by = nx + mx, ny + my
                if e.race == "Rabbit" and (nx, ny) in self.obstacles and self.passable(bx, by) and (bx, by) not in occupied and (bx, by) != (p.x, p.y):
                    occupied.pop((e.x, e.y), None); e.x, e.y = bx, by; occupied[(bx, by)] = e; moved = True; break
                if e.race == "Ferret" and 0 < bx < MAP_W - 1 and 0 < by < MAP_H - 1 and self.grid[by][bx] == FLOOR and (bx, by) not in self.obstacles and (bx, by) not in occupied and (bx, by) != (p.x, p.y):
                    occupied.pop((e.x, e.y), None); e.x, e.y = bx, by; occupied[(bx, by)] = e; moved = True; break
            if not moved and self.rng.random() < 0.18:
                # Tiny wander fallback so crowds don't spin on expensive pathfinding.
                for mx, my in self.rng.sample([(1,0),(-1,0),(0,1),(0,-1)], 4):
                    nx, ny = e.x + mx, e.y + my
                    if self.passable(nx, ny) and (nx, ny) not in occupied and (nx, ny) != (p.x, p.y):
                        occupied.pop((e.x, e.y), None); e.x, e.y = nx, ny; occupied[(nx, ny)] = e; break

        self.enemies.extend(newborns)

    def enemy_attack(self, e: Entity) -> None:
        p = self.player
        if p.race == "Chicken" and p.scramble_ready and self.rng.random() < 0.65:
            p.scramble_ready = False
            self.log(f"Scramble! You dodge {e.name}'s attack.", "miss")
            return
        miss = 0.05 + (0.12 if p.race == "Rabbit" else 0) + (0.08 if p.race == "Ferret" else 0)
        if self.rng.random() < miss:
            self.log(f"{e.name} misses you.", "miss")
            return
        dmg = max(1, e.attack - p.effective_defense + self.rng.randint(-2, 4))
        _, tier = self.enemy_rank()
        if e.race == "Cat" and self.rng.random() < 0.10 + tier * 0.025:
            dmg = max(1, math.ceil(dmg * 1.55))
            self.damage_player(dmg, f"{e.name} pounces critically for {dmg}!")
        else:
            self.damage_player(dmg, f"{e.name} hits you for {dmg}.")

    def damage_player(self, dmg: int, msg: str) -> None:
        p = self.player
        p.hp -= dmg
        self.log(msg, "hurt")
        if p.hp <= 0:
            if p.race == "Cat" and not p.nine_lives_used:
                p.nine_lives_used = True; p.hp = 1
                self.log("Nine Lives! A fatal blow leaves you barely standing at 1 HP.", "revive")
            else:
                self.state = "gameover"
                self.log("The infiltration ends here. The fight for freedom lives on.", "death")
