"""決定這一顆要放在哪個 x。

做法（2026-12-14 原型，實機 6793 分）：
  對每個候選 x，假設球垂直落下、停在第一個碰到的球上或地板上（不算滾動），打分：
    碰到同一階 → 大加分（會合成），階越高加越多
    旁邊（差一點點沒碰到）有同一階 → 小加分（滾一下可能就碰到）
    大球壓在比它小的球上面 → 扣分（小球被埋住很難再合）
    落點越高越扣分；碰到警戒線附近 → 重扣
    大球往左、小球往右（讓盤面由大到小排好）
  再把「下一個」也算進來：假設這顆放好了，下一顆最好能拿幾分，加權一半（兩步預判）。
"""
from __future__ import annotations

import math
from typing import List, Optional, Sequence, Tuple

from vision import BOARD, FLOOR, RADIUS, WARN_LINE, Ball

X0, X1 = BOARD[0], BOARD[2]
STEP = 10                      # 候選 x 的間距（px）
DANGER_MARGIN = 40             # 球頂離警戒線這麼近就算危險

# (tier, x, y, r)
Body = Tuple[int, float, float, float]


def _bodies(balls: Sequence[Ball]) -> List[Body]:
    return [(b.tier, b.x, b.y, b.r) for b in balls]


def land(x: float, r: float, bodies: Sequence[Body]) -> Tuple[float, List[Body]]:
    """半徑 r 的球從 x 垂直落下，停的位置（中心 y）＋停下時碰到的球。"""
    y = FLOOR - r
    for b in bodies:
        dx = abs(x - b[1])
        R = r + b[3]
        if dx < R:
            yc = b[2] - math.sqrt(R * R - dx * dx)
            if yc < y:
                y = yc
    hit = [b for b in bodies if math.hypot(x - b[1], y - b[2]) < r + b[3] + 4]
    return y, hit


def evaluate(t: int, x: float, bodies: Sequence[Body]) -> Tuple[float, float, List[Body]]:
    """把第 t 階放在 x：回傳 (分數, 落點 y, 放完之後的盤面)。"""
    r = RADIUS[t]
    y, hit = land(x, r, bodies)
    score = 0.0
    merged: Optional[Body] = None
    for b in hit:
        if b[0] == t:
            score += 120 * (t + 1)
            merged = b
        elif b[0] < t and b[2] > y:
            score -= 40 * (t - b[0])
        elif b[0] == t + 1:
            score += 15
    for b in bodies:
        if b[0] == t and b not in hit and math.hypot(x - b[1], y - b[2]) < r + b[3] + 25:
            score += 30 * (t + 1)
    score -= 0.4 * (FLOOR - y)
    if y - r < WARN_LINE + DANGER_MARGIN:
        score -= 2000
    target_x = X0 + (X1 - X0) * (0.85 - 0.14 * t)
    score -= 0.08 * abs(x - target_x) * (1 + t * 0.3)
    after = [b for b in bodies if b is not merged]
    if merged is not None:
        nt = min(t + 1, len(RADIUS) - 1)
        after.append((nt, merged[1], max(merged[2], y), RADIUS[nt]))
    else:
        after.append((t, x, y, r))
    return score, y, after


def candidates(t: int, step: int = STEP) -> range:
    r = RADIUS[t]
    return range(int(X0 + r), int(X1 - r) + 1, step)


def choose(cur: int, nxt: Optional[int], balls: Sequence[Ball]) -> Tuple[int, float]:
    """回傳 (要點的 x, 分數)。nxt 是 None＝不知道下一顆（不做兩步預判）。"""
    bodies = _bodies(balls)
    best: Optional[Tuple[float, int]] = None
    for x in candidates(cur):
        s, _, after = evaluate(cur, x, bodies)
        if nxt is not None and nxt >= 0:
            s2 = max(evaluate(nxt, x2, after)[0] for x2 in candidates(nxt, STEP * 2))
            s += 0.5 * s2
        if best is None or s > best[0]:
            best = (s, x)
    assert best is not None
    return best[1], best[0]


def highest_point(balls: Sequence[Ball]) -> float:
    """盤面最高點（球頂的 y，越小越高）；沒有球＝地板。"""
    return min((b.y - b.r for b in balls), default=float(FLOOR))
