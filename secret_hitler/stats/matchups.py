"""The Matchups page: records for a hand-picked set of players.

Walked in Python over the rosters in scope, like pair_rows(): a few hundred
seats at most, and this way every faction question goes through
domain.role_faction(), where Hitler counts as a Fascist.
"""

import itertools

from ..db import get_db
from ..domain import ROLES, role_faction
from .players import attach_rosters

# A single shared game says little, so the one-player rankings need this many.
MIN_SHARED = 2


def _rate(wins, games):
    return wins / games if games else 0.0


def scope_rosters(month=None):
    """Every game in scope and who sat where:
    {game_id: {"id", "played_on", "seats": {player_id: {"role", "won"}}}}."""
    rows = get_db().execute(
        """SELECT g.id, g.played_on, gp.player_id, gp.role, gp.won
           FROM games g JOIN game_players gp ON gp.game_id = g.id
           WHERE ? IS NULL OR substr(g.played_on, 1, 7) = ?""",
        (month, month),
    ).fetchall()
    games = {}
    for r in rows:
        g = games.setdefault(r["id"], {"id": r["id"], "played_on": r["played_on"],
                                       "seats": {}})
        g["seats"][r["player_id"]] = {"role": r["role"], "won": r["won"]}
    return games


def shared_games(rosters, members):
    """The games every member sat in, newest night first."""
    games = [g for g in rosters.values() if all(m in g["seats"] for m in members)]
    return sorted(games, key=lambda g: (g["played_on"], g["id"]), reverse=True)


def games_by_id(ids):
    """These games, in the order given, with rosters attached for game cards."""
    if not ids:
        return []
    rows = get_db().execute(
        "SELECT * FROM games WHERE id IN (%s)" % ",".join("?" * len(ids)), ids
    ).fetchall()
    order = {gid: i for i, gid in enumerate(ids)}
    return attach_rosters(sorted(rows, key=lambda r: order[r["id"]]))


def pair_record(rosters, a, b):
    """How a and b do together and against each other, from a's side."""
    partners = {"games": 0, "wins": 0,
                "Liberal": {"games": 0, "wins": 0}, "Fascist": {"games": 0, "wins": 0}}
    # On opposite sides exactly one of them wins, so b's wins are a's losses.
    rivals = {"games": 0, "a_wins": 0, "b_wins": 0,
              "a_liberal": {"games": 0, "wins": 0},     # a's record when a was the Liberal
              "b_liberal": {"games": 0, "wins": 0}}     # b's record when b was
    matchups = {}

    games = shared_games(rosters, (a, b))
    for g in games:
        sa, sb = g["seats"][a], g["seats"][b]
        fa, fb = role_faction(sa["role"]), role_faction(sb["role"])
        m = matchups.setdefault((sa["role"], sb["role"]), {
            "a_role": sa["role"], "b_role": sb["role"], "partners": fa == fb,
            "games": 0, "a_wins": 0, "b_wins": 0})
        m["games"] += 1
        m["a_wins"] += sa["won"]
        m["b_wins"] += sb["won"]

        if fa == fb:
            partners["games"] += 1
            partners["wins"] += sa["won"]
            partners[fa]["games"] += 1
            partners[fa]["wins"] += sa["won"]
        else:
            rivals["games"] += 1
            rivals["a_wins"] += sa["won"]
            rivals["b_wins"] += sb["won"]
            side = rivals["a_liberal"] if fa == "Liberal" else rivals["b_liberal"]
            side["games"] += 1
            side["wins"] += sa["won"] if fa == "Liberal" else sb["won"]

    partners["losses"] = partners["games"] - partners["wins"]
    partners["rate"] = _rate(partners["wins"], partners["games"])
    rivals["edge"] = rivals["a_wins"] - rivals["b_wins"]
    return {
        "games": len(games),
        "partners": partners,
        "rivals": rivals,
        "matchups": sorted(matchups.values(), key=lambda m: (
            -m["games"], ROLES.index(m["a_role"]), ROLES.index(m["b_role"]))),
    }


def player_pairs(rosters, pid, names, min_shared=MIN_SHARED):
    """One player's partners, best first, and rivals from the one they beat
    most down to the one who beats them most."""
    partners, rivals = {}, {}
    for g in rosters.values():
        me = g["seats"].get(pid)
        if not me:
            continue
        mine = role_faction(me["role"])
        for other, seat in g["seats"].items():
            if other == pid:
                continue
            side = partners if role_faction(seat["role"]) == mine else rivals
            d = side.setdefault(other, {"id": other, "name": names[other],
                                        "games": 0, "wins": 0})
            d["games"] += 1
            d["wins"] += me["won"]

    def ranked(rows):
        rows = [d for d in rows.values() if d["games"] >= min_shared]
        for d in rows:
            d["losses"] = d["games"] - d["wins"]
            d["rate"] = _rate(d["wins"], d["games"])
            d["edge"] = d["wins"] - d["losses"]
        return rows

    best = ranked(partners)
    best.sort(key=lambda d: (-d["rate"], -d["games"], d["name"].lower()))
    feuds = ranked(rivals)
    feuds.sort(key=lambda d: (-d["edge"], -d["games"], d["name"].lower()))
    return {"partners": best, "rivals": feuds, "min_shared": min_shared}


def group_stats(rosters, members, names):
    """Three or more players: the games they all sat in, how they did when
    all on one side, each member's record in those games, and a pairwise grid
    over every game each pair shared."""
    together = shared_games(rosters, members)
    team = {"games": 0, "wins": 0,
            "Liberal": {"games": 0, "wins": 0}, "Fascist": {"games": 0, "wins": 0}}
    split = 0
    per = {m: {"id": m, "name": names[m], "games": 0, "wins": 0,
               "roles": {role: 0 for role in ROLES}} for m in members}

    for g in together:
        seats = [g["seats"][m] for m in members]
        factions = {role_faction(s["role"]) for s in seats}
        if len(factions) == 1:
            faction = factions.pop()
            team["games"] += 1
            team["wins"] += seats[0]["won"]
            team[faction]["games"] += 1
            team[faction]["wins"] += seats[0]["won"]
        else:
            split += 1
        for m, seat in zip(members, seats):
            per[m]["games"] += 1
            per[m]["wins"] += seat["won"]
            per[m]["roles"][seat["role"]] += 1

    team["losses"] = team["games"] - team["wins"]
    for p in per.values():
        p["losses"] = p["games"] - p["wins"]
        p["rate"] = _rate(p["wins"], p["games"])

    # The grid: above the diagonal the pair as partners, below it as rivals,
    # always from the row player's side.
    pairs = {(a, b): pair_record(rosters, a, b)
             for a, b in itertools.combinations(members, 2)}
    matrix = []
    for i, row in enumerate(members):
        cells = []
        for j, col in enumerate(members):
            if i == j:
                cells.append({"kind": "self"})
            elif i < j:
                p = pairs[(row, col)]["partners"]
                cells.append({"kind": "partners", "games": p["games"],
                              "wins": p["wins"], "losses": p["losses"]})
            else:
                r = pairs[(col, row)]["rivals"]
                cells.append({"kind": "rivals", "games": r["games"],
                              "wins": r["b_wins"], "losses": r["a_wins"]})
        for c in cells:
            if c["kind"] != "self":
                c["rate"] = _rate(c["wins"], c["games"]) if c["games"] else None
        matrix.append({"id": row, "name": names[row], "cells": cells})

    return {
        "games": len(together),
        "team": team,
        "split": split,
        "members": [per[m] for m in members],
        "matrix": matrix,
    }
