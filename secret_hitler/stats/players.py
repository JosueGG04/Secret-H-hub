"""Table-wide totals, the game log, and a single player's record."""

from ..db import get_db
from ..domain import ROLES, condition_label
from ..repository import get_player
from .dashboard import _best_run, _current_run, _date_span


def summary_stats():
    row = get_db().execute(
        """SELECT (SELECT COUNT(*) FROM games)   AS total,
                  (SELECT COUNT(*) FROM games WHERE winning_faction='Liberal') AS lib,
                  (SELECT COUNT(*) FROM players) AS players"""
    ).fetchone()
    total, lib = row["total"], row["lib"]
    fas = total - lib
    return {
        "total_games": total,
        "liberal_wins": lib,
        "fascist_wins": fas,
        "liberal_pct": (lib / total * 100) if total else 0,
        "fascist_pct": (fas / total * 100) if total else 0,
        "total_players": row["players"],
    }


def game_detail_rows(limit=None, offset=0):
    """Recent games with their rosters attached. Newest night first.

    Pass limit/offset for one page of the Chronicle; the roster query then
    narrows to that page's games, so this stays two queries either way.
    """
    db = get_db()
    sql = "SELECT * FROM games ORDER BY played_on DESC, id DESC"
    if limit is None:
        games = db.execute(sql).fetchall()
    else:
        games = db.execute(sql + " LIMIT ? OFFSET ?", (limit, offset)).fetchall()
    return attach_rosters(games)


def attach_rosters(games):
    """Decorate game rows with their label and roster, in one extra query.
    Shared by the Chronicle and the match search."""
    if not games:
        return []

    ids = [g["id"] for g in games]
    rosters = {}
    for r in get_db().execute(
        """SELECT gp.game_id, gp.role, gp.won, p.name, p.id AS player_id
           FROM game_players gp JOIN players p ON p.id = gp.player_id
           WHERE gp.game_id IN (%s)
           ORDER BY (gp.role='Hitler') DESC, (gp.role='Fascist') DESC, p.name"""
        % ",".join("?" * len(ids)),
        ids,
    ):
        rosters.setdefault(r["game_id"], []).append(dict(r))

    out = []
    for game in games:
        d = dict(game)
        d["condition_label"] = condition_label(game["win_condition"])
        d["roster"] = rosters.get(game["id"], [])
        out.append(d)
    return out


def player_detail(player_id, month=None, window=10):
    """A player's record, all time or for one 'YYYY-MM' month. Totals, the
    per-role split, streaks and form cover every game in scope; the visible
    history is paged separately by player_history()."""
    p = get_player(player_id)
    if not p:
        return None
    # Oldest first, so the streaks and the form strip read chronologically.
    rows = get_db().execute(
        """SELECT gp.role, gp.won, g.played_on, g.win_condition
           FROM game_players gp JOIN games g ON g.id = gp.game_id
           WHERE gp.player_id = ? AND (? IS NULL OR substr(g.played_on, 1, 7) = ?)
           ORDER BY g.played_on, g.id""",
        (player_id, month, month),
    ).fetchall()
    games = len(rows)
    results = [r["won"] for r in rows]
    dates = [r["played_on"] for r in rows]

    def bucket(role):
        gp = [r for r in rows if r["role"] == role]
        wins = sum(r["won"] for r in gp)
        return {"games": len(gp), "wins": wins, "losses": len(gp) - wins,
                "rate": (wins / len(gp)) if gp else 0.0,
                "share": (len(gp) / games) if games else 0.0}

    def run(target):
        length, start, end = _best_run(results, target)
        if not length:
            return None
        return {"length": length, "span": _date_span(dates[start], dates[end]),
                "live": end == games - 1}

    length, won = _current_run(results)
    dots = results[-window:]
    hitler = [r for r in rows if r["role"] == "Hitler"]
    hitler_wins = sum(r["won"] for r in hitler)

    wins = sum(results)
    return {
        "player": dict(p),
        "games": games,
        "wins": wins,
        "losses": games - wins,
        "win_rate": (wins / games) if games else 0.0,
        "by_role": {role: bucket(role) for role in ROLES},
        "streaks": {"current": {"length": length, "won": bool(won)},
                    "best": run(1), "worst": run(0)},
        "form": {"dots": dots, "wins": sum(dots),
                 "rate": (sum(dots) / len(dots)) if dots else 0.0},
        "hitler": {
            "dealt": len(hitler), "wins": hitler_wins,
            "losses": len(hitler) - hitler_wins,
            "chancellor": sum(r["win_condition"] == "hitler_chancellor" for r in hitler),
            "shot": sum(r["win_condition"] == "hitler_executed" for r in hitler),
        },
    }


def player_history(player_id, limit=None, offset=0, month=None):
    """One page of a player's appearances, most recent night first."""
    sql = """SELECT gp.*, g.played_on, g.winning_faction, g.win_condition, g.num_players
             FROM game_players gp JOIN games g ON g.id = gp.game_id
             WHERE gp.player_id = ? AND (? IS NULL OR substr(g.played_on, 1, 7) = ?)
             ORDER BY g.played_on DESC, g.id DESC"""
    params = [player_id, month, month]
    if limit is not None:
        sql += " LIMIT ? OFFSET ?"
        params += [limit, offset]

    history = []
    for r in get_db().execute(sql, params):
        d = dict(r)
        d["condition_label"] = condition_label(r["win_condition"])
        history.append(d)
    return history
