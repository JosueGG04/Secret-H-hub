"""Read-only pages and the htmx fragments they refresh."""

from datetime import date

from flask import Blueprint, abort, make_response, render_template, request, url_for

from ..domain import WIN_CONDITIONS
from ..forms import game_form_context
from ..pagination import PER_PAGE, Page, valid_page
from ..repository import all_players, count_games, count_player_games, get_player
from ..search import (
    FACTIONS, SIZES, date_presets, filter_args, parse_filters,
    search_games, search_tally,
)
from ..stats.dashboard import (
    awards, game_shape_stats, nights_context, pair_rows, player_records,
)
from ..stats.matchups import (
    games_by_id, group_stats, pair_record, player_pairs, scope_rosters, shared_games,
)
from ..stats.leaderboard import (
    available_months, leaderboard_context, month_label, valid_month,
)
from ..stats.players import (
    game_detail_rows, player_detail, player_history, summary_stats,
)

bp = Blueprint("public", __name__)


def chronicle_context(page_number=1):
    """One page of the game log, so index() and games_list() can't drift."""
    page = Page(page_number, count_games())
    return {"games": game_detail_rows(PER_PAGE, page.offset), "page": page}


def history_context(player, page_number=1):
    """One page of a player's appearances, with the pager's own numbers."""
    page = Page(page_number, count_player_games(player["id"]))
    return {
        "history": player_history(player["id"], PER_PAGE, page.offset),
        "page": page,
        "player_id": player["id"],
        "player_name": player["name"],
    }


def search_context(args):
    """One page of search results. The filters are re-derived from the query
    string on every request, so the page and its fragment can't disagree."""
    players = all_players()
    filters = parse_filters(args, {p["id"] for p in players})
    tally = search_tally(filters)
    page = Page(valid_page(args.get("page")), tally["total"])
    return {
        "players": players,
        "filters": filters,
        "args": filter_args(filters),
        "tally": tally,
        "games": search_games(filters, PER_PAGE, page.offset),
        "page": page,
    }


@bp.route("/")
def index():
    # index.html includes the leaderboard and (for admins) the record-a-game form,
    # so it needs both of their context bundles.
    return render_template(
        "index.html",
        summary=summary_stats(),
        **chronicle_context(),
        **game_form_context(),
        **leaderboard_context(),
    )


@bp.route("/leaderboard")
def leaderboard():
    month = valid_month(request.args.get("month"))
    return render_template("partials/_leaderboard.html", **leaderboard_context(month))


@bp.route("/games/list")
def games_list():
    page = valid_page(request.args.get("page"))
    return render_template("partials/_games.html", **chronicle_context(page))


@bp.route("/summary")
def summary():
    return render_template("partials/_summary.html", summary=summary_stats())


@bp.route("/player/<int:player_id>")
def player_page(player_id):
    detail = player_detail(player_id)
    if not detail:
        abort(404)
    return render_template("player.html", d=detail,
                           **history_context(detail["player"]))


@bp.route("/player/<int:player_id>/games")
def player_games(player_id):
    player = get_player(player_id)
    if not player:
        abort(404)
    page = valid_page(request.args.get("page"))
    return render_template("partials/_player_games.html",
                           **history_context(player, page))


@bp.route("/dashboard")
def dashboard():
    # Only the Game Nights chart is interactive here; the rest is server-rendered,
    # since the gameLogged event comes from the admin form on the home page.
    return render_template(
        "dashboard.html",
        summary=summary_stats(),
        shape=game_shape_stats(),
        awards=awards(),
        records=player_records(),
        pairs=pair_rows(),
        nights=nights_context(),
    )


@bp.route("/dashboard/nights")
def dashboard_nights():
    return render_template("partials/_nights.html",
                           nights=nights_context(request.args.get("month")))


@bp.route("/search")
def search():
    return render_template(
        "search.html",
        win_conditions=WIN_CONDITIONS,
        factions=FACTIONS,
        sizes=SIZES,
        presets=date_presets(date.today()),
        **search_context(request.args),
    )


@bp.route("/search/results")
def search_results():
    ctx = search_context(request.args)
    resp = make_response(render_template("partials/_search_results.html", **ctx))
    # Point the address bar at the full page, not this fragment, so a reload
    # or a shared link lands on the same search. Replace rather than push:
    # typing in the notes box shouldn't leave a history entry per keystroke.
    page = ctx["page"].number
    resp.headers["HX-Replace-Url"] = url_for(
        "public.search", **ctx["args"], **({"page": page} if page > 1 else {}))
    return resp


def matchups_context(args):
    """The Matchups page for the players in ?p= (repeated), all time or one
    ?month=. What it shows depends on how many are picked: one player's
    partners and rivals, two players head to head, or a group."""
    players = all_players()
    names = {p["id"]: p["name"] for p in players}
    wanted = set()
    for raw in args.getlist("p"):
        try:
            wanted.add(int(raw))
        except ValueError:
            pass
    # Roster order, so the same picks always read the same way round.
    picked = [p["id"] for p in players if p["id"] in wanted]
    month = valid_month(args.get("month"))
    rosters = scope_rosters(month)

    ctx = {
        "players": players,
        "names": names,
        "picked": picked,
        "month": month,
        "month_label": month_label(month) if month else None,
        "months": available_months(),
        "args": {"p": picked, "month": month},     # url_for drops a None month
    }
    if len(picked) == 1:
        ctx["one"] = player_pairs(rosters, picked[0], names)
    elif len(picked) == 2:
        ctx["two"] = pair_record(rosters, *picked)
    elif len(picked) > 2:
        ctx["group"] = group_stats(rosters, picked, names)

    if len(picked) > 1:
        together = shared_games(rosters, picked)
        ctx["page"] = page = Page(valid_page(args.get("page")), len(together))
        ctx["games"] = games_by_id(
            [g["id"] for g in together[page.offset:page.offset + PER_PAGE]])
    return ctx


@bp.route("/matchups")
def matchups():
    return render_template("matchups.html", **matchups_context(request.args))


@bp.route("/matchups/results")
def matchups_results():
    ctx = matchups_context(request.args)
    resp = make_response(render_template("partials/_matchups.html", **ctx))
    # As with the search: the address bar shows the full page, so a reload or
    # a shared link opens the same comparison.
    page = ctx.get("page")
    extra = {"page": page.number} if page and page.number > 1 else {}
    resp.headers["HX-Replace-Url"] = url_for("public.matchups", **ctx["args"], **extra)
    return resp
