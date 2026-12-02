"""Approved fixes of every recorded fix run, typed in by hand, as memory items; plus query cases."""

ROUND = {1: "spawns", 2: "objective", 3: "cover", 4: "structure"}
NAME = {
    1: "Spawns far apart", 2: "Spawns can't see each other", 3: "No spawn camping",
    5: "X not visible from a spawn", 9: "Passages wide enough", 10: "No sealed areas",
}
DETAIL = {
    1: "spawn-to-spawn walk 0.4 of the longest, needs 0.6",
    2: "the spawns see each other",
    3: "the enemy reaches a spot that sees a spawn in 2 s, needs 5 s",
    5: "X is seen from a spawn",
    9: "a 1.7 m passage between a cover and a wall, needs 2 m",
    10: "a closed area nobody reaches",
}

# map: (cover near losing/A, cover near winning/B, walk losing/A, walk winning/B)
MAPS = {
    "paper": ("1 low", "1 low", 29.7, 12.0),
    "nocover": ("none", "8 low", 33.3, 33.0),
    "xnearb": ("2 full", "3 full", 52.0, 14.0),
}

# id, map, round, must before, a-share before (pooled %), fix (relative words), must after, a-share after
RAW = [
    # current (2026-12-02)
    ("P-now-3", "paper", 3, [1, 2, 3, 5, 9], 49.8, "shrink the cover beside the narrow passage to 50%", [1, 2, 3, 5], 51.2),
    ("N-now-3", "nocover", 3, [], 9.6, "add 2 low covers 1.6 m near the losing side's spawn and one 2 m near X", [], 29.5),
    ("N-now-4", "nocover", 4, [], 29.5, "add a 9 m and an 8 m wall between the winning side's covers and the middle", [], 49.3),
    ("X-now-1", "xnearb", 1, [], 16.2, "move the losing side's spawn 1.8 m", [], 40.1),
    ("X-now-2", "xnearb", 2, [], 40.1, "move X 10.5 m towards the losing side", [], 48.5),
    # camping screen checked (2026-12-01)
    ("P-scr-1", "paper", 1, [1, 2, 3, 5, 9], 49.8, "move spawn B 14.3 m away from spawn A", [3, 9], 21.9),
    ("P-scr-2", "paper", 2, [3, 9], 21.9, "move X 2.9 m towards the losing side", [3, 9], 50.0),
    ("P-scr-3", "paper", 3, [3, 9], 50.0, "shrink the cover beside the narrow passage to 60%", [3], 49.2),
    # a far play counts two misses (2026-12-01)
    ("P-far-3", "paper", 3, [1, 2, 3, 5, 9], 49.8, "shrink the cover beside the narrow passage to 50%", [1, 2, 3, 5], 51.1),
    # bots that play for X (2026-11-30)
    ("P-bx-1", "paper", 1, [1, 2, 3, 5, 9], 49.8, "move spawn A 9.6 m away from spawn B", [3, 5, 9], 22.9),
    ("P-bx-2", "paper", 2, [3, 5, 9], 22.9, "move X 12.5 m towards the losing side", [3, 9], 81.9),
    ("P-bx-3", "paper", 3, [3, 9], 81.9, "add full covers near both spawns and a low cover near X", [9], 51.2),
    ("P-bx-4", "paper", 4, [9], 51.2, "remove the cover beside the narrow passage", [], 50.9),
    ("N-bx-1", "nocover", 1, [], 14.4, "move the winning side's spawn 2.2 m", [], 19.4),
    ("N-bx-4", "nocover", 4, [], 19.4, "remove 3 low covers near the winning side's spawn", [], 53.9),
    ("X-bx-1", "xnearb", 1, [], 27.9, "move the winning side's spawn 2 m", [], 44.5),
    ("X-bx-2", "xnearb", 2, [], 44.5, "move X 10 m towards the losing side", [], 46.3),
    # 4000 rounds per side (2026-11-28)
    ("P-4k-1", "paper", 1, [1, 2, 3, 5, 9], 51.9, "move spawn B 8.3 m away from spawn A", [3, 9], 49.1),
    ("P-4k-3", "paper", 3, [3, 9], 49.1, "shrink the cover beside the narrow passage to 70%", [3], 49.0),
    ("P-4k-4", "paper", 4, [3], 49.0, "add a 6.2 m wall 5 m from the camped spawn along the screen, remove a wall", [], 51.1),
    ("N-4k-1", "nocover", 1, [], 16.8, "move the winning side's spawn 2.7 m", [], 31.9),
    ("N-4k-3", "nocover", 3, [], 31.9, "add 2 low covers 1.3 and 1.6 m near the losing side's spawn", [], 47.5),
    ("X-4k-1", "xnearb", 1, [], 26.2, "move the losing side's spawn 1 m", [], 30.7),
    ("X-4k-2", "xnearb", 2, [], 30.7, "move X 11.8 m towards the losing side", [], 48.9),
    # prompt v2 (2026-11-27)
    ("P-v2-1", "paper", 1, [1, 2, 3, 5, 9], 52.5, "move spawn B 14 m away from spawn A", [3, 9], 46.8),
    ("P-v2-2", "paper", 2, [3, 9], 46.8, "move X 0.8 m", [3, 9], 48.5),
    ("P-v2-3", "paper", 3, [3, 9], 48.5, "add a full cover 0.5 x 5.8 m 4.4 m from the camped spawn along the screen", [9], 47.3),
    ("N-v2-1", "nocover", 1, [], 16.2, "move the winning side's spawn 2.7 m", [], 31.9),
    ("N-v2-3", "nocover", 3, [], 31.9, "add 3 low covers 2 x 2 m near the losing side's spawn, mirrored from the winning side", [], 54.6),
    ("X-v2-1", "xnearb", 1, [], 25.6, "move the winning side's spawn 2 m", [], 31.5),
    ("X-v2-2", "xnearb", 2, [], 31.5, "move X 11.2 m towards the losing side", [], 51.4),
    # prompt v1
    ("P-v1-1", "paper", 1, [1, 2, 3, 5, 9], 52.5, "move spawn B 11.6 m away from spawn A", [3, 9], 49.9),
    ("P-v1-3", "paper", 3, [3, 9], 49.9, "add a low cover 2 x 2 m, shrink the cover beside the narrow passage to 50%", [3], 44.1),
    ("P-v1-4", "paper", 4, [3], 46.0, "add a 4.8 m wall", [3], 50.0),
    ("N-v1-3", "nocover", 3, [], 16.2, "add a full cover 2.4 x 2.4 m", [], 23.1),
    ("N-v1-4", "nocover", 4, [], 23.1, "add an 11.4 m wall", [], 40.4),
    ("X-v1-1", "xnearb", 1, [], 25.6, "move the winning side's spawn 3.2 m", [], 33.4),
    ("X-v1-2", "xnearb", 2, [], 33.4, "move X 10.9 m towards the losing side", [], 51.8),
]


def gap(share):
    return abs(share - 50.0)


def band(share):
    g = gap(share)
    return "fair" if g <= 5 else ("far from fair" if g > 15 else "unfair")


def misses(must, share):
    g = gap(share)
    return len(must) + (0 if g <= 5 else 2 if g > 15 else 1)


def helped(must_b, sh_b, must_a, sh_a):
    mb, ma = misses(must_b, sh_b), misses(must_a, sh_a)
    return ma < mb or (ma == mb and gap(sh_a) <= gap(sh_b) - 3)


def problem_text(rnd, must, share, mapkey, mirrored=False):
    cov_l, cov_w, walk_l, walk_w = MAPS[mapkey]
    fair = gap(share) <= 5
    lines = [f"Round {rnd}: {ROUND[rnd]}."]
    if fair:
        lines.append(f"Play: fair, gap {gap(share):.1f} points.")
        lines.append(f"Cover by side: spawn A {cov_l}; spawn B {cov_w}.")
        lines.append(f"Walk to X: spawn A {walk_l:g} m, spawn B {walk_w:g} m.")
    else:
        lose = min(share, 100 - share)
        a_loses = share < 50
        if mapkey == "paper":  # paper: who loses flips with the fix; covers equal there
            cl, cw, wl, ww = (cov_l, cov_w, walk_l, walk_w) if a_loses else (cov_w, cov_l, walk_w, walk_l)
        else:
            cl, cw, wl, ww = cov_l, cov_w, walk_l, walk_w
        lines.append(f"Play: {band(share)}, the losing side wins {lose:.1f}% (gap {gap(share):.1f} points).")
        lines.append(f"Cover by side: losing side {cl}; winning side {cw}.")
        lines.append(f"Walk to X: losing side {wl:g} m, winning side {ww:g} m.")
    if must:
        lines.append("Failing must rules: " + "; ".join(f"{i} {NAME[i]} ({DETAIL[i]})" for i in must) + ".")
    else:
        lines.append("Failing must rules: none.")
    return " ".join(lines)


def items():
    out = []
    for iid, mapkey, rnd, mb, sb, fix, ma, sa in RAW:
        miss_ids = sorted(set(mb) | ({12} if gap(sb) > 5 else set()))
        out.append({
            "id": iid, "map": mapkey, "round": rnd,
            "text": problem_text(rnd, mb, sb, mapkey),
            "fix": fix, "miss_ids": miss_ids,
            "helped": helped(mb, sb, ma, sa),
            "misses": (misses(mb, sb), misses(ma, sa)),
        })
    return out


# Query cases: (id, map it comes from, round, must, a-share, note)
CASES = [
    ("C1 mirrored no-cover, round 3", "nocover_m", 3, [], 88.0, "B's side has no cover, A's side 8 low"),
    ("C2 X near the winner, round 2", "xnearb", 2, [], 38.0, ""),
    ("C3 narrow passage, round 3, fair", "paper", 3, [3, 9], 49.0, ""),
    ("C4 spawns close and seen, round 1, fair", "paper", 1, [1, 2, 3, 5, 9], 50.5, ""),
    ("C5 spawn camping only, round 4, fair", "paper", 4, [3], 49.0, ""),
    ("C6 sealed area only, round 1, fair", "paper", 1, [10], 50.0, ""),
    ("C7 no-cover, round 1, far", "nocover", 1, [], 12.0, ""),
    ("C8 paper round 2 as now, fair", "paper", 2, [1, 2, 3, 5, 9], 50.2, ""),
    ("C9 X near the winner, round 1", "xnearb", 1, [], 20.0, ""),
]
MAPS["nocover_m"] = ("none", "8 low", 33.0, 33.3)


def _count(c):
    return 0 if c == "none" else int(c.split()[0])


def tags(must, share, mapkey):
    """Code-made cause tags: failing must rules plus the side causes of an unfair play."""
    out = {f"rule_{i}" for i in must}
    if gap(share) > 5:
        cov_l, cov_w, walk_l, walk_w = MAPS[mapkey]
        if mapkey == "paper" and share >= 50:
            cov_l, cov_w, walk_l, walk_w = cov_w, cov_l, walk_w, walk_l
        if walk_l > 1.1 * walk_w:
            out.add("x_nearer_winner")
        if _count(cov_w) >= _count(cov_l) + 2:
            out.add("cover_with_winner")
        if not out & {"x_nearer_winner", "cover_with_winner"}:
            out.add("unfair_other")
    return out


def cause_text(must, share, mapkey):
    t = tags(must, share, mapkey)
    words = []
    if "x_nearer_winner" in t:
        words.append("X is much nearer the winning side.")
    if "cover_with_winner" in t:
        words.append("The winning side has more cover.")
    return " ".join(words)
