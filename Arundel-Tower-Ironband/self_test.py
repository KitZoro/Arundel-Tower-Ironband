#!/usr/bin/env python3
from collections import deque
import os
import tempfile
from game_core import Entity, Game, MAP_H, MAP_W

def reachable(g):
    start=(g.player.x,g.player.y); q=deque([start]); seen={start}
    while q:
        x,y=q.popleft()
        if (x,y)==g.stairs: return True
        for dx,dy in ((1,0),(-1,0),(0,1),(0,-1),(1,1),(1,-1),(-1,1),(-1,-1)):
            n=(x+dx,y+dy)
            if n in seen: continue
            if g.passable(*n): seen.add(n); q.append(n)
    return False

g=Game('Rabbit',seed=12345)
for floor in range(1,101):
    g.player.floor=floor; g.generate_floor(first=(floor==1))
    assert reachable(g), f'floor {floor} unreachable'
fd,path=tempfile.mkstemp(suffix='.json'); os.close(fd)
g.save(path,quiet=True); h=Game.load(path); os.unlink(path)
assert h.player.floor==100 and h.stairs==g.stairs
h.player.floor=20; h.generate_floor(); spots=[]
for y in range(1,MAP_H-1):
    for x in range(1,MAP_W-1):
        if h.passable(x,y) and (x,y)!=(h.player.x,h.player.y) and (x,y)!=h.stairs:
            spots.append((x,y))
h.enemies=[]
for x,y in spots[:30]:
    h.enemies.append(Entity(x,y,'White Worm Mass',50,50,5,1,'worm','Worm',multiply=True,awake=True))
for _ in range(200): h.enemy_turns()
assert sum(e.alive and e.multiply for e in h.enemies)<=36
print('PASS: 100-floor reachability, save/load, and 200-turn worm stress test.')
