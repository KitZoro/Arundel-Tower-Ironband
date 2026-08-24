#!/usr/bin/env python3
from __future__ import annotations

import math
import os
import sys
from pathlib import Path

try:
    import pygame
except ImportError:
    print("Arundel Tower: Ironband requires pygame 2.5 or newer.")
    print("Install it with:  python3 -m pip install --user pygame")
    raise SystemExit(1)

from game_core import BOSSES, MAP_H, MAP_W, RACES, WALL, Game, Item, zone_name

pygame.init()
BASE_DIR = Path(__file__).resolve().parent
SAVE_PATH = BASE_DIR / "arundel_ironband_save.json"

WIDTH, HEIGHT = 1280, 800
TILE = 32
VIEW_W, VIEW_H = 28, 20
MAP_X, MAP_Y = 18, 92
PANEL_X = MAP_X + VIEW_W * TILE + 18
PANEL_W = WIDTH - PANEL_X - 18
FPS = 60

# Palette: dark fantasy + industrial tower.
BG = (11, 13, 18)
PANEL = (24, 28, 37)
PANEL2 = (32, 37, 48)
TEXT = (235, 238, 245)
MUTED = (156, 166, 181)
ACCENT = (209, 183, 91)
DANGER = (211, 72, 75)
GOOD = (76, 194, 118)
BLUE = (83, 151, 224)
PURPLE = (164, 105, 216)
ORANGE = (226, 142, 68)
WHITE = (248, 248, 248)
BLACK = (7, 8, 10)
FLOOR_A = (48, 52, 60)
FLOOR_B = (42, 46, 54)
WALL_A = (68, 73, 85)
WALL_B = (56, 61, 72)
DISC_FLOOR = (25, 28, 34)
DISC_WALL = (34, 38, 45)
OBST = (105, 82, 57)

fullscreen = False
screen = None
clock = pygame.time.Clock()


def make_display():
    global screen
    flags = pygame.SCALED | (pygame.FULLSCREEN if fullscreen else pygame.RESIZABLE)
    try:
        screen = pygame.display.set_mode((WIDTH, HEIGHT), flags, vsync=1)
    except (TypeError, pygame.error):
        screen = pygame.display.set_mode((WIDTH, HEIGHT), flags)
    pygame.display.set_caption("Arundel Tower: Ironband")
    return screen


def toggle_fullscreen():
    global fullscreen
    fullscreen = not fullscreen
    make_display()


make_display()

FONT_CACHE = {}
def font(size, bold=False):
    key = (size, bold)
    if key not in FONT_CACHE:
        FONT_CACHE[key] = pygame.font.SysFont("dejavusans", size, bold=bold)
    return FONT_CACHE[key]

FONT = font(21)
SMALL = font(16)
TINY = font(13)
BIG = font(38, True)
TITLE = font(59, True)


def text(s, x, y, f=FONT, color=TEXT, center=False):
    surf = f.render(str(s), True, color)
    rect = surf.get_rect(center=(x, y)) if center else surf.get_rect(topleft=(x, y))
    screen.blit(surf, rect)
    return rect


def text_fit(s, x, y, max_w, size=21, color=TEXT, center=False, min_size=10, bold=False):
    size = int(size)
    f = font(size, bold)
    while size > min_size and f.size(str(s))[0] > max_w:
        size -= 1; f = font(size, bold)
    return text(s, x, y, f, color, center)


def wrap_lines(s, f, width):
    words = str(s).split()
    lines, current = [], ""
    for word in words:
        trial = word if not current else current + " " + word
        if f.size(trial)[0] <= width:
            current = trial
        else:
            if current: lines.append(current)
            current = word
    if current: lines.append(current)
    return lines


class Audio:
    def __init__(self):
        self.ok = False
        self.muted = False
        self.current_music = None
        self.sfx = {}
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=512)
            pygame.mixer.set_num_channels(8)
            self.ok = True
            for name in ("hit", "critical", "miss", "hurt", "pickup", "equip", "heal", "stairs", "free", "level", "death", "boss_down", "victory", "skill", "locked"):
                p = BASE_DIR / "sfx" / (name + ".wav")
                if p.exists():
                    self.sfx[name] = pygame.mixer.Sound(str(p))
                    self.sfx[name].set_volume(0.42 if name not in ("death", "victory") else 0.58)
        except pygame.error:
            self.ok = False

    def music(self, track):
        if not self.ok or self.muted or self.current_music == track:
            return
        path = BASE_DIR / "music" / (track + ".ogg")
        if not path.exists(): return
        try:
            pygame.mixer.music.fadeout(180)
            pygame.mixer.music.load(str(path))
            pygame.mixer.music.set_volume(0.30)
            pygame.mixer.music.play(-1, fade_ms=260)
            self.current_music = track
        except pygame.error:
            pass

    def play_events(self, events):
        if not self.ok or self.muted:
            return
        # Coalesce duplicate events in one turn.  A worm crowd should never make
        # 30 identical sounds or stall the mixer.
        seen = set()
        for event in events:
            if event in seen: continue
            seen.add(event)
            snd = self.sfx.get(event)
            if snd:
                channel = pygame.mixer.find_channel(False)
                if channel:
                    channel.play(snd)

    def toggle(self):
        if not self.ok: return
        self.muted = not self.muted
        if self.muted:
            pygame.mixer.music.pause()
        else:
            pygame.mixer.music.unpause()

AUDIO = Audio()


def camera_for(game):
    p = game.player
    left = max(0, min(MAP_W - VIEW_W, p.x - VIEW_W // 2))
    top = max(0, min(MAP_H - VIEW_H, p.y - VIEW_H // 2))
    return left, top


def cell_rect(wx, wy, camx, camy):
    return pygame.Rect(MAP_X + (wx - camx) * TILE, MAP_Y + (wy - camy) * TILE, TILE, TILE)


def draw_floor_tile(rect, wall, visible, parity):
    if visible:
        if wall:
            pygame.draw.rect(screen, WALL_A if parity else WALL_B, rect)
            # Brick lines are graphical decoration, not text/ASCII.
            pygame.draw.line(screen, (84, 88, 98), (rect.x, rect.y + TILE // 2), (rect.right, rect.y + TILE // 2), 1)
            off = TILE // 2 if (rect.y // TILE) % 2 else 0
            pygame.draw.line(screen, (49, 53, 63), (rect.x + off, rect.y), (rect.x + off, rect.bottom), 1)
        else:
            pygame.draw.rect(screen, FLOOR_A if parity else FLOOR_B, rect)
            pygame.draw.circle(screen, (58, 62, 70), (rect.x + 7, rect.y + 8), 1)
    else:
        pygame.draw.rect(screen, DISC_WALL if wall else DISC_FLOOR, rect)
    pygame.draw.rect(screen, (35, 39, 47), rect, 1)


def draw_stairs(rect, visible):
    c = ACCENT if visible else (91, 82, 48)
    for i in range(4):
        x = rect.x + 6 + i * 4
        y = rect.bottom - 7 - i * 5
        pygame.draw.rect(screen, c, (x, y, TILE - 12 - i * 4, 4), border_radius=1)
    pygame.draw.rect(screen, (30, 27, 20), rect.inflate(-8, -8), 1, border_radius=3)


def race_color(race):
    return {
        "Rabbit": (213, 214, 224), "Fox": (219, 116, 53), "Ferret": (174, 133, 91),
        "Chicken": (231, 217, 155), "Cat": (125, 135, 159), "Deer": (167, 119, 72),
        "Mouse": (156, 145, 143), "Sheep": (225, 220, 202), "Goat": (182, 173, 159),
        "Bear": (125, 90, 61), "Wolf": (129, 140, 151), "Worm": (235, 235, 222),
    }.get(race, (180, 180, 190))


def draw_entity_sprite(e, rect, player=False):
    if e.race == "Worm":
        # A many-lobed white worm mass inspired by Angband, but fully graphical.
        pts = [(rect.x + 7, rect.y + 20), (rect.x + 11, rect.y + 14), (rect.x + 16, rect.y + 18), (rect.x + 21, rect.y + 12), (rect.x + 26, rect.y + 18)]
        for px, py in pts:
            pygame.draw.circle(screen, (226, 228, 217), (px, py), 6)
            pygame.draw.circle(screen, (122, 124, 116), (px, py), 6, 1)
        pygame.draw.circle(screen, (30, 30, 30), (rect.x + 27, rect.y + 16), 1)
        return
    c = race_color(e.race)
    cx = rect.centerx
    # shadow
    pygame.draw.ellipse(screen, (17, 18, 21), (rect.x + 5, rect.bottom - 8, TILE - 10, 7))
    # legs/body/head
    pygame.draw.rect(screen, c, (cx - 8, rect.y + 15, 16, 13), border_radius=5)
    pygame.draw.circle(screen, c, (cx, rect.y + 11), 8)
    pygame.draw.rect(screen, c, (cx - 8, rect.y + 25, 5, 6), border_radius=2)
    pygame.draw.rect(screen, c, (cx + 3, rect.y + 25, 5, 6), border_radius=2)
    if e.race == "Rabbit":
        pygame.draw.ellipse(screen, c, (cx - 7, rect.y - 2, 5, 12))
        pygame.draw.ellipse(screen, c, (cx + 2, rect.y - 2, 5, 12))
    elif e.race in ("Fox", "Cat", "Wolf"):
        pygame.draw.polygon(screen, c, [(cx - 8, rect.y + 7), (cx - 5, rect.y), (cx - 1, rect.y + 6)])
        pygame.draw.polygon(screen, c, [(cx + 1, rect.y + 6), (cx + 5, rect.y), (cx + 8, rect.y + 7)])
        if e.race == "Fox":
            pygame.draw.polygon(screen, c, [(rect.x + 7, rect.y + 22), (rect.x + 1, rect.y + 17), (rect.x + 8, rect.y + 26)])
    elif e.race == "Ferret":
        pygame.draw.ellipse(screen, c, (cx - 7, rect.y + 1, 5, 8)); pygame.draw.ellipse(screen, c, (cx + 2, rect.y + 1, 5, 8))
    elif e.race == "Chicken":
        pygame.draw.circle(screen, (191, 55, 55), (cx, rect.y + 2), 3)
        pygame.draw.polygon(screen, ACCENT, [(cx + 7, rect.y + 10), (cx + 13, rect.y + 12), (cx + 7, rect.y + 14)])
    # face + status marker
    pygame.draw.circle(screen, BLACK, (cx - 3, rect.y + 10), 1); pygame.draw.circle(screen, BLACK, (cx + 3, rect.y + 10), 1)
    if e.boss:
        pygame.draw.polygon(screen, ACCENT, [(cx - 8, rect.y + 2), (cx - 4, rect.y - 5), (cx, rect.y + 1), (cx + 4, rect.y - 5), (cx + 8, rect.y + 2)])
    if player:
        pygame.draw.rect(screen, GOOD, rect.inflate(-2, -2), 2, border_radius=5)
    elif e.kind == "slave":
        pygame.draw.rect(screen, PURPLE, rect.inflate(-4, -4), 1, border_radius=5)
    if not player:
        ratio = max(0.0, e.hp / max(1, e.max_hp))
        pygame.draw.rect(screen, (29, 30, 34), (rect.x + 3, rect.bottom - 4, TILE - 6, 3))
        pygame.draw.rect(screen, GOOD if ratio > .35 else DANGER, (rect.x + 3, rect.bottom - 4, int((TILE - 6) * ratio), 3))


def draw_item(item, rect):
    cx, cy = rect.center
    if item.kind == "weapon":
        pygame.draw.line(screen, (214, 218, 229), (cx - 7, cy + 8), (cx + 7, cy - 8), 4)
        pygame.draw.line(screen, ACCENT, (cx - 7, cy + 2), (cx - 1, cy + 8), 3)
    elif item.kind == "armor":
        pygame.draw.polygon(screen, BLUE, [(cx - 8, cy - 8), (cx - 4, cy - 11), (cx, cy - 7), (cx + 4, cy - 11), (cx + 8, cy - 8), (cx + 6, cy + 9), (cx - 6, cy + 9)])
        pygame.draw.polygon(screen, (182, 205, 236), [(cx - 8, cy - 8), (cx - 4, cy - 11), (cx, cy - 7), (cx + 4, cy - 11), (cx + 8, cy - 8), (cx + 6, cy + 9), (cx - 6, cy + 9)], 1)
    elif item.kind == "charm":
        pygame.draw.circle(screen, ACCENT, (cx, cy), 8, 3)
        pygame.draw.circle(screen, (102, 83, 35), (cx, cy), 3)
    else:
        pygame.draw.rect(screen, (224, 226, 218), (cx - 8, cy - 8, 16, 16), border_radius=3)
        pygame.draw.rect(screen, DANGER, (cx - 2, cy - 6, 4, 12)); pygame.draw.rect(screen, DANGER, (cx - 6, cy - 2, 12, 4))


def draw_game(game, inventory=False, inv_index=0):
    AUDIO.music(game.music_track())
    screen.fill(BG)
    p = game.player
    text("ARUNDEL TOWER: IRONBAND", 18, 17, BIG, WHITE)
    text_fit(f"Floor {p.floor}/100 — {zone_name(p.floor)}", 450, 31, 520, 20, MUTED)
    rank, _ = game.enemy_rank()
    text_fit(f"Threat: {rank}", 1045, 31, 210, 16, DANGER if p.floor > 40 else MUTED)

    camx, camy = camera_for(game)
    viewport = pygame.Rect(MAP_X, MAP_Y, VIEW_W * TILE, VIEW_H * TILE)
    pygame.draw.rect(screen, (7, 8, 11), viewport)

    # Terrain first. Only the viewport is drawn: <=560 cells per frame regardless of map size.
    for sy in range(VIEW_H):
        wy = camy + sy
        for sx in range(VIEW_W):
            wx = camx + sx
            rect = pygame.Rect(MAP_X + sx*TILE, MAP_Y + sy*TILE, TILE, TILE)
            pos = (wx, wy)
            if pos not in game.discovered:
                pygame.draw.rect(screen, BLACK, rect)
                continue
            visible = pos in game.visible
            draw_floor_tile(rect, game.grid[wy][wx] == WALL, visible, (wx + wy) & 1)
            if pos in game.obstacles and visible:
                inner = rect.inflate(-10, -10)
                pygame.draw.rect(screen, OBST, inner, border_radius=3)
                pygame.draw.line(screen, (155, 124, 81), inner.topleft, inner.bottomright, 2)
            if pos == game.stairs:
                draw_stairs(rect, visible)

    for item in game.items:
        if (item.x, item.y) in game.visible and camx <= item.x < camx + VIEW_W and camy <= item.y < camy + VIEW_H:
            draw_item(item, cell_rect(item.x, item.y, camx, camy))
    for e in game.enemies:
        if e.alive and (e.x, e.y) in game.visible and camx <= e.x < camx + VIEW_W and camy <= e.y < camy + VIEW_H:
            draw_entity_sprite(e, cell_rect(e.x, e.y, camx, camy))
    draw_entity_sprite(p, cell_rect(p.x, p.y, camx, camy), True)

    # Border/panel.
    pygame.draw.rect(screen, (77, 83, 96), viewport, 2)
    pygame.draw.rect(screen, PANEL, (PANEL_X, MAP_Y, PANEL_W, VIEW_H*TILE), border_radius=8)
    x = PANEL_X + 16
    text(p.race.upper(), x, 105, font(30, True), ACCENT)
    text(f"Elite Soldier  •  Lv {p.level}", x, 141, SMALL, MUTED)
    maxhp = p.effective_max_hp
    text(f"HP {max(0,p.hp)} / {maxhp}", x, 175, FONT)
    bar = pygame.Rect(x, 207, PANEL_W - 32, 13)
    pygame.draw.rect(screen, (45, 47, 53), bar, border_radius=5)
    pygame.draw.rect(screen, DANGER, (bar.x, bar.y, int(bar.w * max(0,p.hp)/max(1,maxhp)), bar.h), border_radius=5)
    text(f"Attack   {p.effective_attack}   ({p.attack}+gear {p.gear_attack})", x, 239, SMALL)
    text(f"Defense  {p.effective_defense}   ({p.defense}+gear {p.gear_defense})", x, 263, SMALL)
    text(f"XP       {p.xp}/{p.need_xp()}", x, 287, SMALL)
    text(f"Gold     {p.gold}", x, 311, SMALL)
    text(f"Freed    {p.freed}", x, 335, SMALL)
    text(f"Defeated {p.kills}", x, 359, SMALL)

    text("EQUIPMENT", x, 397, SMALL, ACCENT)
    y = 422
    for slot in ("weapon", "armor", "charm"):
        item = p.equipment.get(slot)
        text_fit(f"{slot.title()}: {item.name if item else '—'}", x, y, PANEL_W-32, 14, TEXT if item else MUTED)
        y += 22

    text("COMMANDS", x, 500, SMALL, ACCENT)
    controls = [
        "WASD/arrows move • YUBN diagonal", "Shift+move race movement ability",
        "G pick up • I inventory • H heal", "E / Space race ability • . wait",
        "F free nearby slave", "F5 save • F9 load • M music", "F11 fullscreen • Esc quit"
    ]
    cy = 524
    for line in controls:
        text_fit(line, x, cy, PANEL_W-32, 13, MUTED, min_size=10); cy += 19

    boss = next((e for e in game.enemies if e.alive and e.boss), None)
    if boss:
        text("BOSS", x, 659, SMALL, DANGER)
        text_fit(boss.name, x, 681, PANEL_W-32, 18, TEXT, min_size=12, bold=True)
        text_fit(f"{boss.hp}/{boss.max_hp} HP", x, 706, PANEL_W-32, 14, MUTED)

    # Message log: newest line strongest.
    pygame.draw.rect(screen, PANEL2, (18, HEIGHT-54, WIDTH-36, 38), border_radius=6)
    text_fit(p.message, 30, HEIGHT-46, WIDTH-60, 16, TEXT, min_size=11)

    if inventory:
        draw_inventory(game, inv_index)
    if game.state in ("gameover", "victory"):
        draw_end(game)
    pygame.display.flip()


def draw_inventory(game, index):
    overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA); overlay.fill((0,0,0,185)); screen.blit(overlay, (0,0))
    p = game.player
    rect = pygame.Rect(220, 100, 840, 600)
    pygame.draw.rect(screen, (20,23,31), rect, border_radius=14); pygame.draw.rect(screen, (85,91,105), rect, 2, border_radius=14)
    text("PACK & EQUIPMENT", rect.centerx, 137, font(34,True), WHITE, True)
    text("↑↓ select  •  Enter equip/use  •  D drop  •  I/Esc close", rect.centerx, 176, SMALL, MUTED, True)
    if not p.inventory:
        text("Your pack is empty.", rect.centerx, 310, FONT, MUTED, True); return
    start = max(0, min(index - 8, max(0, len(p.inventory) - 16)))
    y = 218
    for i in range(start, min(len(p.inventory), start+16)):
        item = p.inventory[i]
        row = pygame.Rect(rect.x+35, y-4, rect.w-70, 28)
        if i == index:
            pygame.draw.rect(screen, (52,59,75), row, border_radius=5)
        icon_rect = pygame.Rect(row.x+4, row.y, 26, 26); draw_item(item, icon_rect)
        text_fit(item.name, row.x+38, y, 420, 16, ACCENT if i==index else TEXT)
        text_fit(item.summary(), row.x+470, y, 270, 14, MUTED)
        y += 30


def draw_end(game):
    overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA); overlay.fill((5,5,8,218)); screen.blit(overlay,(0,0))
    rect = pygame.Rect(190, 130, 900, 520)
    pygame.draw.rect(screen,(18,20,28),rect,border_radius=16); pygame.draw.rect(screen,(75,80,94),rect,2,border_radius=16)
    victory = game.state == "victory"
    text("VICTORY" if victory else "MISSION FAILED", WIDTH//2, 194, TITLE, GOOD if victory else DANGER, True)
    lines = (["Sir John Arundel has been killed.", "The penthouse is breached, the prison doors open, and Arundel's network begins to fracture.", "The fight continues — but thousands are free tonight."] if victory else ["Sir John Arundel's network still stands.", "Those you freed will remember, and another fighter will step forward.", "The fight for freedom lives on."])
    y=270
    for para in lines:
        for line in wrap_lines(para, FONT, 750):
            text(line, WIDTH//2, y, FONT, TEXT, True); y+=30
        y+=10
    text(f"Reached floor {game.player.floor}  •  Freed {game.player.freed}  •  Defeated {game.player.kills}", WIDTH//2, 525, SMALL, MUTED, True)
    text("Press R for a new infiltration  •  Esc quits", WIDTH//2, 590, FONT, ACCENT, True)


def title_screen():
    AUDIO.music("title")
    races = list(RACES); idx = 0
    while True:
        screen.fill(BG)
        text("ARUNDEL TOWER", WIDTH//2, 96, TITLE, WHITE, True)
        text("IRONBAND", WIDTH//2, 158, font(46,True), ACCENT, True)
        text("Arundel Tower's liberation campaign with Angband-style exploration and loot", WIDTH//2, 203, FONT, MUTED, True)
        intro = "Edwin Skycross sends an elite soldier into Sir John Arundel's hundred-floor fortress. Explore procedural rooms and corridors, recover gear, free indoctrinated slaves, defeat each floor commander, and fight your way to the penthouse."
        y=250
        for line in wrap_lines(intro, FONT, 940):
            text(line, WIDTH//2, y, FONT, TEXT, True); y+=28
        text("CHOOSE YOUR RACE", WIDTH//2, 362, font(30,True), WHITE, True)
        card_w=205; gap=18; start=(WIDTH-(card_w*5+gap*4))//2
        for i,race in enumerate(races):
            x=start+i*(card_w+gap); r=pygame.Rect(x,402,card_w,180)
            pygame.draw.rect(screen,PANEL2 if i==idx else PANEL,r,border_radius=9); pygame.draw.rect(screen,ACCENT if i==idx else (61,66,78),r,3,border_radius=9)
            text(race,r.centerx,431,FONT,ACCENT if i==idx else TEXT,True)
            s=RACES[race]
            text(f"HP {s['hp']}",x+16,466,SMALL,MUTED); text(f"ATK {s['attack']}",x+16,490,SMALL,MUTED); text(f"DEF {s['defense']}",x+16,514,SMALL,MUTED); text_fit(s['skill'],x+16,542,card_w-32,14,GOOD)
        help_line = "← → choose • Enter new run • L load • M music • F11 fullscreen • Esc quit"
        text(help_line,WIDTH//2,650,SMALL,MUTED,True)
        text("No ASCII dungeon: every wall, enemy, item and stair is drawn graphically.",WIDTH//2,692,SMALL,GOOD,True)
        pygame.display.flip()
        event = pygame.event.wait()
        if event.type == pygame.QUIT: raise SystemExit
        if event.type != pygame.KEYDOWN: continue
        if event.key == pygame.K_F11 or (event.key == pygame.K_RETURN and event.mod & pygame.KMOD_ALT): toggle_fullscreen()
        elif event.key in (pygame.K_LEFT, pygame.K_a): idx=(idx-1)%len(races)
        elif event.key in (pygame.K_RIGHT, pygame.K_d): idx=(idx+1)%len(races)
        elif event.key in (pygame.K_RETURN, pygame.K_SPACE): return Game(races[idx])
        elif event.key == pygame.K_l and SAVE_PATH.exists():
            try: return Game.load(str(SAVE_PATH))
            except Exception: pass
        elif event.key == pygame.K_m: AUDIO.toggle(); AUDIO.music("title")
        elif event.key == pygame.K_ESCAPE: raise SystemExit


def save_game(game):
    try: game.save(str(SAVE_PATH))
    except Exception as exc: game.log(f"Could not save: {exc}")


def load_game(current):
    if not SAVE_PATH.exists(): current.log("No Ironband save exists."); return current
    try: return Game.load(str(SAVE_PATH))
    except Exception as exc: current.log(f"Could not load save: {exc}"); return current


def main():
    while True:
        game = title_screen(); inventory=False; inv_index=0
        try: game.save(str(SAVE_PATH), quiet=True)
        except Exception: pass
        game.events.clear()
        dirty=True
        last_autosave_turn = game.turn
        while True:
            if dirty:
                AUDIO.music(game.music_track()); AUDIO.play_events(game.pop_events())
                draw_game(game, inventory, inv_index); dirty=False
            event = pygame.event.wait()
            events = [event] + pygame.event.get()
            restart=False
            for event in events:
                if event.type == pygame.QUIT: raise SystemExit
                if event.type != pygame.KEYDOWN: continue
                if event.key == pygame.K_F11 or (event.key == pygame.K_RETURN and event.mod & pygame.KMOD_ALT): toggle_fullscreen(); dirty=True; continue
                if event.key == pygame.K_ESCAPE:
                    if inventory: inventory=False; dirty=True; continue
                    raise SystemExit
                if game.state in ("gameover","victory"):
                    if event.key == pygame.K_r: restart=True
                    continue
                if inventory:
                    if event.key == pygame.K_i: inventory=False
                    elif event.key in (pygame.K_UP, pygame.K_w): inv_index=max(0,inv_index-1)
                    elif event.key in (pygame.K_DOWN, pygame.K_s): inv_index=min(max(0,len(game.player.inventory)-1),inv_index+1)
                    elif event.key in (pygame.K_RETURN, pygame.K_SPACE):
                        game.equip_or_use(inv_index); inv_index=min(inv_index,max(0,len(game.player.inventory)-1))
                    elif event.key == pygame.K_d:
                        game.drop_item(inv_index); inv_index=min(inv_index,max(0,len(game.player.inventory)-1))
                    dirty=True; continue
                if event.key == pygame.K_i: inventory=True; inv_index=0; dirty=True; continue
                if event.key == pygame.K_F5: save_game(game); dirty=True; continue
                if event.key == pygame.K_F9: game=load_game(game); dirty=True; continue
                if event.key == pygame.K_m: AUDIO.toggle(); AUDIO.music(game.music_track()); dirty=True; continue
                keymap={
                    pygame.K_w:(0,-1), pygame.K_UP:(0,-1), pygame.K_s:(0,1), pygame.K_DOWN:(0,1),
                    pygame.K_a:(-1,0), pygame.K_LEFT:(-1,0), pygame.K_d:(1,0), pygame.K_RIGHT:(1,0),
                    pygame.K_y:(-1,-1), pygame.K_u:(1,-1), pygame.K_b:(-1,1), pygame.K_n:(1,1),
                    pygame.K_KP7:(-1,-1), pygame.K_KP8:(0,-1), pygame.K_KP9:(1,-1), pygame.K_KP4:(-1,0),
                    pygame.K_KP6:(1,0), pygame.K_KP1:(-1,1), pygame.K_KP2:(0,1), pygame.K_KP3:(1,1),
                }
                if event.key in keymap:
                    dx,dy=keymap[event.key]; shifted=bool(event.mod & pygame.KMOD_SHIFT)
                    if shifted and game.player.race=="Rabbit": game.dash(dx,dy)
                    else: game.move_player(dx,dy,shifted)
                    dirty=True
                elif event.key in (pygame.K_e, pygame.K_SPACE): game.use_skill(); dirty=True
                elif event.key == pygame.K_f: game.try_free(); dirty=True
                elif event.key == pygame.K_g: game.pickup(); dirty=True
                elif event.key == pygame.K_h: game.quick_heal(); dirty=True
                elif event.key in (pygame.K_PERIOD, pygame.K_KP5): game.wait(); dirty=True
            if restart: break
            if game.turn != last_autosave_turn and game.turn > 0 and game.turn % 5 == 0:
                # Autosave is infrequent and only once per real turn milestone.
                try: game.save(str(SAVE_PATH), quiet=True)
                except Exception: pass
                last_autosave_turn = game.turn

if __name__ == "__main__":
    try:
        main()
    finally:
        pygame.quit()
