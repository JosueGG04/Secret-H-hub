"""The Matchups page: the numbers, then the page.

In the `table` fixture Ada, Cleo and Dov are Liberals in all three games and
Bruno and Eli hold Fascist and Hitler between them. The Liberals win both
July games and lose in August; Fern never plays.
"""

import re
from html import unescape

from secret_hitler.stats.matchups import (
    group_stats, pair_record, player_pairs, scope_rosters,
)


def _names(table):
    return {pid: name for name, pid in table.items()}


# --------------------------------------------------------------------------
# The numbers
# --------------------------------------------------------------------------

def test_two_liberals_are_partners_only(app, table):
    with app.app_context():
        rec = pair_record(scope_rosters(), table["Ada"], table["Cleo"])
    assert rec["games"] == 3
    p = rec["partners"]
    assert (p["games"], p["wins"], p["losses"]) == (3, 2, 1)
    assert p["Liberal"] == {"games": 3, "wins": 2}
    assert p["Fascist"] == {"games": 0, "wins": 0}
    assert rec["rivals"]["games"] == 0


def test_opposite_sides_are_rivals_with_role_matchups(app, table):
    with app.app_context():
        rec = pair_record(scope_rosters(), table["Ada"], table["Bruno"])
    r = rec["rivals"]
    assert (r["games"], r["a_wins"], r["b_wins"], r["edge"]) == (3, 2, 1, 1)
    assert r["a_liberal"] == {"games": 3, "wins": 2}      # Ada was always the Liberal
    assert r["b_liberal"] == {"games": 0, "wins": 0}
    # Bruno was Hitler in July's first game and a Fascist in the other two.
    assert [(m["a_role"], m["b_role"], m["games"]) for m in rec["matchups"]] == [
        ("Liberal", "Fascist", 2), ("Liberal", "Hitler", 1)]


def test_a_month_scopes_every_record(app, table):
    with app.app_context():
        july = pair_record(scope_rosters("2026-07"), table["Ada"], table["Cleo"])
        nobody = pair_record(scope_rosters("2026-01"), table["Ada"], table["Cleo"])
    assert (july["partners"]["wins"], july["partners"]["losses"]) == (2, 0)
    assert nobody["games"] == 0


def test_one_players_partners_and_rivals(app, table):
    with app.app_context():
        pairs = player_pairs(scope_rosters(), table["Ada"], _names(table))
    assert [d["name"] for d in pairs["partners"]] == ["Cleo", "Dov"]
    assert [(d["name"], d["edge"]) for d in pairs["rivals"]] == [("Bruno", 1), ("Eli", 1)]
    assert all(d["games"] == 3 for d in pairs["partners"] + pairs["rivals"])


def test_a_one_sided_group_has_a_team_record(app, table):
    ids = [table[n] for n in ("Ada", "Cleo", "Dov")]
    with app.app_context():
        g = group_stats(scope_rosters(), ids, _names(table))
    assert g["games"] == 3
    assert (g["team"]["games"], g["team"]["wins"], g["team"]["losses"]) == (3, 2, 1)
    assert g["split"] == 0
    assert [m["roles"]["Liberal"] for m in g["members"]] == [3, 3, 3]


def test_a_mixed_group_is_split_and_gridded(app, table):
    ids = [table[n] for n in ("Ada", "Bruno", "Cleo")]
    with app.app_context():
        g = group_stats(scope_rosters(), ids, _names(table))
    assert (g["games"], g["team"]["games"], g["split"]) == (3, 0, 3)
    grid = {(row["name"], ids_i): c for row in g["matrix"]
            for ids_i, c in enumerate(row["cells"])}
    # Ada (row) with Cleo (column 2): partners, 2-1. Bruno (row) against Ada
    # (column 0): rivals from Bruno's side, 1-2.
    assert grid[("Ada", 2)]["kind"] == "partners"
    assert (grid[("Ada", 2)]["wins"], grid[("Ada", 2)]["losses"]) == (2, 1)
    assert grid[("Bruno", 0)]["kind"] == "rivals"
    assert (grid[("Bruno", 0)]["wins"], grid[("Bruno", 0)]["losses"]) == (1, 2)
    assert [c["kind"] for c in g["matrix"][1]["cells"]] == ["rivals", "self", "partners"]


# --------------------------------------------------------------------------
# The page
# --------------------------------------------------------------------------

def _matchups(client, query=""):
    r = client.get("/matchups/results" + query)
    assert r.status_code == 200
    return r, " ".join(unescape(r.data.decode()).split())


def _q(*ids, **extra):
    parts = ["p=%d" % i for i in ids] + ["%s=%s" % kv for kv in extra.items()]
    return "?" + "&".join(parts)


def test_nobody_picked_explains_itself(client, table):
    body = client.get("/matchups").data.decode()
    assert "Pick some players" in body
    assert body.count('class="pf-check"') == 6            # a chip per player
    assert "pf-roles" not in body                         # plain toggles, no roles


def test_one_pick_ranks_partners_and_rivals(client, table):
    _, body = _matchups(client, _q(table["Ada"]))
    assert "Best Partners" in body and "Rivals" in body
    assert "Ada leads" in body
    assert "Games Together" not in body
    # A name opens that pair head to head.
    assert "/matchups?p=%d&p=%d" % (table["Ada"], table["Cleo"]) in body


def test_two_picks_go_head_to_head(client, table):
    _, body = _matchups(client, _q(table["Ada"], table["Bruno"]))
    assert "Ada & Bruno" in body
    assert "Never on the same side." in body
    assert "Ada leads by 1" in body
    assert "Role Matchups" in body
    assert "3 games" in body                              # games together
    assert body.count('class="game ') == 3
    assert body.count(" picked") >= 6                     # both ringed on each card


def test_three_picks_show_the_group(client, table):
    _, body = _matchups(client, _q(table["Ada"], table["Cleo"], table["Dov"]))
    assert "The Group" in body
    assert "Every Pair" in body and 'class="matchup-grid"' in body
    assert "As Liberals 2–1 · As Fascists never" in body


def test_junk_and_repeated_picks_are_tidied(client, table):
    r, body = _matchups(client, "?p=%d&p=%d&p=abc&p=9999&month=garbage"
                   % (table["Bruno"], table["Bruno"]))
    assert "Best Partners" in body                        # one real player left
    assert r.headers["HX-Replace-Url"] == "/matchups?p=%d" % table["Bruno"]


def test_the_url_keeps_picks_month_and_page(client, busy_table):
    a, b = busy_table["Ada"], busy_table["Bruno"]
    r, body = _matchups(client, _q(a, b, month="2026-03", page=1))
    assert r.headers["HX-Replace-Url"] == "/matchups?p=%d&p=%d&month=2026-03" % (a, b)
    assert "10 games in March 2026" in body
    assert body.count('class="game ') == 10               # one page; March has 10
    r, body = _matchups(client, _q(a, b, page=2))
    assert r.headers["HX-Replace-Url"] == "/matchups?p=%d&p=%d&page=2" % (a, b)
    assert body.count('class="game ') == 4                # 14 in all


def test_pager_links_carry_the_picks(client, busy_table):
    a, b = busy_table["Ada"], busy_table["Bruno"]
    _, body = _matchups(client, _q(a, b))
    links = re.findall(r'hx-get="([^"]+)"', body)
    assert any("page=2" in u and "p=%d" % a in u and "p=%d" % b in u for u in links)


def test_the_full_page_restores_the_picks(client, table):
    body = client.get("/matchups" + _q(table["Ada"], table["Cleo"], month="2026-07")).data.decode()
    ticked = re.findall(r'name="p" value="(\d+)"\s+checked', body)
    assert sorted(map(int, ticked)) == sorted([table["Ada"], table["Cleo"]])
    assert re.search(r'name="month" value="2026-07"\s+checked', body)
    assert "2–0" in body                                  # July only
