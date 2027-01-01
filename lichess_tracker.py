#!/usr/bin/env python3
"""
Lichess Classic Ratings Tracker — Multi-Spieler
"""

import json
import urllib.request
import urllib.error
from datetime import datetime, timezone, date
import os
import sys
import time

SCRIPT_DIR   = os.path.dirname(os.path.abspath(__file__))
PLAYERS_FILE = os.path.join(SCRIPT_DIR, "spieler.txt")
PUBLIC_DIR   = os.path.join(SCRIPT_DIR, "docs")
OUTPUT_FILE  = os.path.join(PUBLIC_DIR, "index.html")
STABIL_FILE  = os.path.join(PUBLIC_DIR, "stabil.html")
NOBOTS_FILE  = os.path.join(PUBLIC_DIR, "nobots.html")
VERLAUF_FILE = os.path.join(PUBLIC_DIR, "verlauf.html")
PLAY_FILE    = os.path.join(PUBLIC_DIR, "play.html")
CACHE_FILE   = os.path.join(SCRIPT_DIR, "werte.json")

# Diese Spieler: 100% weiss + 100% gelb fuer Aenderungen
HIGHLIGHT_PLAYERS = {"gut_genug", "pion-panique", "panic-pawn", "botfather-slay"}
BOT_PLAYERS = {"botfather-slay"}

def load_players():
    seen = set()
    players = []
    for account in HIGHLIGHT_PLAYERS:
        if account.lower() not in seen:
            seen.add(account.lower())
            players.append(account)

    token_map = {
        "gut_genug":      os.environ.get("LICHESS_TOKEN_TRIC", ""),
        "pion-panique":   os.environ.get("LICHESS_TOKEN_PION", ""),
        "botfather-slay": os.environ.get("LICHESS_TOKEN_BOTFATHER", ""),
        "panic-pawn":     os.environ.get("LICHESS_TOKEN_PANIC", ""),
    }

    for account in HIGHLIGHT_PLAYERS:
        token = token_map.get(account, "")
        if not token:
            print(f"  Kein Token für {account} — überspringe.", file=sys.stderr)
            continue
        url = "https://lichess.org/api/rel/following"
        req = urllib.request.Request(url, headers={
            "Accept": "application/x-ndjson",
            "Authorization": f"Bearer {token}"
        })
        try:
            with urlopen_retry(req, timeout=15) as resp:
                for line in resp:
                    line = line.strip()
                    if not line:
                        continue
                    user = json.loads(line.decode())
                    name = user.get("username", "")
                    if name and name.lower() not in seen:
                        seen.add(name.lower())
                        players.append(name)
            print(f"  {account}: Following geladen.")
        except Exception as e:
            print(f"  Following-Fehler bei {account}: {e}", file=sys.stderr)
        time.sleep(1)

    # Manuelle Ergänzungsliste
    if os.path.exists(PLAYERS_FILE):
        with open(PLAYERS_FILE, encoding="utf-8") as f:
            for line in f:
                name = line.strip()
                if name and not name.startswith("#") and name.lower() not in seen:
                    seen.add(name.lower())
                    players.append(name)

    print(f"  {len(players)} Spieler gesamt.")
    return players

def load_cache():
    if os.path.exists(CACHE_FILE):
        with open(CACHE_FILE, encoding="utf-8") as f:
            return json.load(f)
    return {}

def save_cache(cache):
    with open(CACHE_FILE, "w", encoding="utf-8") as f:
        json.dump(cache, f)

_opener = urllib.request.build_opener()
_opener.addheaders = [("User-Agent", "lichess-ratings-tracker (https://github.com/akabeka-git/lichess_ratings_online)")]
urllib.request.install_opener(_opener)
_raw_urlopen = urllib.request.urlopen

import itertools
_TOKEN_NAMES = ("LICHESS_TOKEN_TRIC", "LICHESS_TOKEN_PION", "LICHESS_TOKEN_BOTFATHER", "LICHESS_TOKEN_PANIC")
_TOKENS = [t for t in (os.environ.get(n, "") for n in _TOKEN_NAMES) if t]
_token_cycle = itertools.cycle(_TOKENS) if _TOKENS else None

def urlopen_retry(target, timeout=20, retries=2, wait=65):
    """urlopen mit Pause und Wiederholung bei HTTP 429 (Lichess verlangt ca. 1 Minute Wartezeit)."""
    auto_auth = bool(_token_cycle) and isinstance(target, urllib.request.Request) and not target.has_header("Authorization")
    for attempt in range(retries + 1):
        if auto_auth:
            target.add_header("Authorization", "Bearer " + next(_token_cycle))
        try:
            return _raw_urlopen(target, timeout=timeout)
        except urllib.error.HTTPError as e:
            if e.code != 429 or attempt == retries:
                raise
            print(f"  429 von Lichess, warte {wait}s (Versuch {attempt + 1}/{retries})", file=sys.stderr)
            time.sleep(wait)

def is_online():
    """Prueft, ob Lichess erreichbar ist. Jede HTTP-Antwort (auch 403/429) zaehlt als online."""
    last_error = None
    for attempt in range(3):
        try:
            urllib.request.urlopen("https://lichess.org/api/user/lichess", timeout=15)
            return True
        except urllib.error.HTTPError as e:
            print(f"  is_online: HTTP {e.code} von lichess.org (Server erreichbar).", file=sys.stderr)
            return True
        except Exception as e:
            last_error = e
            time.sleep(3)
    print(f"  is_online: lichess.org nicht erreichbar: {last_error!r}", file=sys.stderr)
    return False

H2H_PLAYERS = ["pion-panique", "botfather-slay", "gut_genug", "panic-pawn"]

COLOR_STATS_PLAYERS = ["pion-panique", "gut_genug", "botfather-slay"]
SINCE_2026 = 1767225600000  # 2026-01-01 00:00:00 UTC in ms

def fetch_color_stats(cache):
    cs = cache.get("_color_stats", {})
    since = cs.get("since_ms", SINCE_2026)

    total_white   = cs.get("total_white", 0)
    total_black   = cs.get("total_black", 0)
    total_wins    = cs.get("total_wins", 0)
    total_draws   = cs.get("total_draws", 0)
    total_losses  = cs.get("total_losses", 0)
    white_wins    = cs.get("white_wins", 0)
    black_wins    = cs.get("black_wins", 0)
    total_seconds = cs.get("total_seconds", 0)

    max_created = since
    new_games_found = 0

    for username in COLOR_STATS_PLAYERS:
        url = (
            f"https://lichess.org/api/games/user/{username}"
            f"?since={since}&moves=false&evals=false&opening=false"
        )
        req = urllib.request.Request(url, headers={"Accept": "application/x-ndjson"})
        try:
            with urlopen_retry(req, timeout=30) as resp:
                for line in resp:
                    line = line.strip()
                    if not line:
                        continue
                    game = json.loads(line.decode())
                    created = game.get("createdAt", 0)
                    # Bereits verarbeitete Partien überspringen (since ist inklusiv)
                    if created <= since:
                        continue
                    new_games_found += 1
                    if created > max_created:
                        max_created = created
                    if game.get("perf") not in ("rapid", "classical"):
                        continue
                    if not game.get("rated", False):
                        continue
                    players = game.get("players", {})
                    white_id = players.get("white", {}).get("user", {}).get("id", "").lower()
                    is_white = white_id == username.lower()
                    if is_white:
                        total_white += 1
                    else:
                        total_black += 1
                    winner = game.get("winner")
                    if winner == "white":
                        if is_white:
                            total_wins += 1
                            white_wins += 1
                        else:
                            total_losses += 1
                    elif winner == "black":
                        if not is_white:
                            total_wins += 1
                            black_wins += 1
                        else:
                            total_losses += 1
                    else:
                        total_draws += 1
                    last_move = game.get("lastMoveAt", 0)
                    if created and last_move:
                        total_seconds += (last_move - created) / 1000
        except Exception as e:
            print(f"  Farbstatistik-Fehler bei {username}: {e}", file=sys.stderr)
        time.sleep(2)

    print(f"  Farbstatistik: {new_games_found} neue Partie(n) seit letztem Run.")

    cache["_color_stats"] = {
        "since_ms": max_created + 1 if new_games_found else since,
        "total_white": total_white,
        "total_black": total_black,
        "total_wins": total_wins,
        "total_draws": total_draws,
        "total_losses": total_losses,
        "white_wins": white_wins,
        "black_wins": black_wins,
        "total_seconds": total_seconds,
    }

    days    = int(total_seconds // 86400)
    hours   = int((total_seconds % 86400) // 3600)
    minutes = int((total_seconds % 3600) // 60)
    white_pct = round(white_wins / total_white * 100) if total_white else 0
    black_pct = round(black_wins / total_black * 100) if total_black else 0
    return total_white, total_black, days, hours, minutes, total_wins, total_draws, total_losses, white_pct, black_pct

def fetch_rating_history(username):
    """Holt die komplette Classical-Rating-Historie eines Spielers von Lichess.
    Gibt Liste von [YYYY-MM-DD, rating] zurueck, gefiltert ab 1.1.2026."""
    url = f"https://lichess.org/api/user/{username}/rating-history"
    token = (
        os.environ.get("LICHESS_TOKEN_TRIC")
        or os.environ.get("LICHESS_TOKEN_PION")
        or os.environ.get("LICHESS_TOKEN_BOTFATHER")
        or os.environ.get("LICHESS_TOKEN_PANIC")
        or ""
    )
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    result = []
    try:
        with urlopen_retry(req, timeout=15) as resp:
            raw = resp.read().decode()
            data = json.loads(raw)
        classical_found = False
        for perf_block in data:
            if perf_block.get("name", "").lower() != "classical":
                continue
            classical_found = True
            for point in perf_block.get("points", []):
                year, month0, day, rating = point[0], point[1], point[2], point[3]
                if year < 2026:
                    continue
                # Lichess-Monate sind 0-indiziert (0 = Januar)
                date_str = f"{year:04d}-{month0+1:02d}-{day:02d}"
                result.append([date_str, rating])
        print(f"  Debug {username}: {len(raw)} Bytes, Classical gefunden={classical_found}, {len(result)} Punkte ab 2026", file=sys.stderr)
    except Exception as e:
        print(f"  Rating-History-Fehler bei {username}: {e}", file=sys.stderr)
    return result

def get_rating_histories(player_names, cache):
    """Holt Rating-Historien fuer alle uebergebenen Spieler, aber nur einmal pro Tag."""
    import zoneinfo
    today_str = datetime.now(zoneinfo.ZoneInfo("Europe/Berlin")).date().isoformat()
    hist_cache = cache.get("_rating_history", {})
    last_fetch_date = hist_cache.get("_fetched_on")

    if last_fetch_date == today_str:
        missing = [name for name in player_names if name.lower() not in hist_cache]
        if missing:
            print(f"  Rating-Historie: {len(missing)} neue Spieler werden nachgeladen ...")
            for name in missing:
                hist = fetch_rating_history(name)
                hist_cache[name.lower()] = hist
                time.sleep(1)
            cache["_rating_history"] = hist_cache
        else:
            print("  Rating-Historie: heute schon aktualisiert, verwende Cache.")
        return {name: hist_cache.get(name.lower(), []) for name in player_names}

    print("  Rating-Historie wird taeglich aktualisiert ...")
    new_hist = {"_fetched_on": today_str}
    histories = {}
    for name in player_names:
        hist = fetch_rating_history(name)
        new_hist[name.lower()] = hist
        histories[name] = hist
        time.sleep(1)

    cache["_rating_history"] = new_hist
    return histories

_h2h_streak = 0

def fetch_h2h_score(username):
    if username.lower() in [h.lower() for h in H2H_PLAYERS]:
        return None
    total_wins, total_losses, total_draws = 0, 0, 0
    failed = False
    for h2h_player in H2H_PLAYERS:
        url = (
            f"https://lichess.org/api/games/user/{h2h_player}"
            f"?vs={username}&perfType=classical&moves=false&evals=false&opening=false&max=300"
        )
        req = urllib.request.Request(url, headers={"Accept": "application/x-ndjson"})
        try:
            with urlopen_retry(req, timeout=20) as resp:
                for line in resp:
                    line = line.strip()
                    if not line:
                        continue
                    game = json.loads(line.decode())
                    if not game.get("rated", False):
                        continue
                    winner = game.get("winner")
                    players = game.get("players", {})
                    white_id = players.get("white", {}).get("user", {}).get("id", "").lower()
                    h2h_is_white = white_id == h2h_player.lower()
                    if winner is None:
                        total_draws += 1
                    elif winner == "white":
                        if h2h_is_white: total_wins += 1
                        else: total_losses += 1
                    elif winner == "black":
                        if not h2h_is_white: total_wins += 1
                        else: total_losses += 1
        except Exception as e:
            print(f"  H2H-Fehler bei {username} vs {h2h_player}: {e}", file=sys.stderr)
            failed = True
        time.sleep(2)
    if failed:
        raise RuntimeError("H2H-Abfrage unvollstaendig")
    if total_wins == 0 and total_losses == 0 and total_draws == 0:
        return None
    my_score = total_wins + total_draws * 0.5
    opp_score = total_losses + total_draws * 0.5
    # Format: ganzzahlig wenn .0, sonst mit .5
    def fmt(n):
        return str(int(n)) if n == int(n) else str(n)
    return (fmt(my_score), fmt(opp_score))

def fetch_user_info(username):
    url = f"https://lichess.org/api/user/{username}"
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urlopen_retry(req, timeout=10) as resp:
        return json.loads(resp.read().decode())

def fetch_users_bulk(usernames):
    """Holt die Nutzerinfos aller Spieler mit einer Anfrage pro 300 Namen. Gibt {name_klein: info} zurueck."""
    result = {}
    for i in range(0, len(usernames), 300):
        chunk = usernames[i:i + 300]
        req = urllib.request.Request(
            "https://lichess.org/api/users",
            data=",".join(chunk).encode(),
            headers={"Content-Type": "text/plain", "Accept": "application/json"},
            method="POST",
        )
        try:
            with urlopen_retry(req, timeout=20) as resp:
                for u in json.loads(resp.read().decode()):
                    result[u["id"].lower()] = u
        except Exception as e:
            print(f"  Sammelabfrage fehlgeschlagen: {e}", file=sys.stderr)
    return result

def fetch_classic_games(username):
    """Holt die letzten Classical-Partien (gewertet und ungewertet).
    Gibt (Partien von heute, Datum der neuesten Classical-Partie als ISO-String oder None) zurueck."""
    import zoneinfo
    berlin = zoneinfo.ZoneInfo("Europe/Berlin")
    today_berlin = datetime.now(berlin).date()

    url = (
        f"https://lichess.org/api/games/user/{username}"
        f"?max=100&perfType=classical&moves=false&evals=false&opening=false"
    )
    req = urllib.request.Request(url, headers={"Accept": "application/x-ndjson"})
    games_today = []
    latest_date = None
    with urlopen_retry(req, timeout=20) as resp:
        for line in resp:
            line = line.strip()
            if not line:
                continue
            game = json.loads(line.decode())
            if game.get("perf") != "classical":
                continue
            ts = game.get("lastMoveAt", game.get("createdAt", 0)) / 1000
            game_date = datetime.fromtimestamp(ts, tz=berlin).date()
            if latest_date is None or game_date > latest_date:
                latest_date = game_date
            if game_date == today_berlin:
                games_today.append(game)
    return games_today, (latest_date.isoformat() if latest_date else None)

def fetch_todays_classic_games(username):
    return fetch_classic_games(username)[0]

def calculate_daily_diff(games, username):
    username_lower = username.lower()
    total_diff = 0
    for g in games:
        players = g.get("players", {})
        white = players.get("white", {})
        black = players.get("black", {})
        if white.get("user", {}).get("id", "").lower() == username_lower:
            total_diff += white.get("ratingDiff", 0) or 0
        elif black.get("user", {}).get("id", "").lower() == username_lower:
            total_diff += black.get("ratingDiff", 0) or 0
    return total_diff

def fetch_player_data(username, user_info=None, h2h_state=None):
    global _h2h_streak
    try:
        if user_info is None:
            user_info = fetch_user_info(username)
        classical = user_info.get("perfs", {}).get("classical", {})
        rating = classical.get("rating", 0)
        provisional = classical.get("prov", False)
        rd = classical.get("rd", 0)
        prog = classical.get("prog", 0)
    except Exception as e:
        print(f"  Fehler bei {username}: {e}", file=sys.stderr)
        return {"name": username, "rating": 0, "diff": 0, "error": True}
    try:
        games_today, last_game_date = fetch_classic_games(username)
        diff = calculate_daily_diff(games_today, username)
        played_today = len(games_today) > 0
    except Exception as e:
        print(f"  Tagesspiele nicht abrufbar fuer {username}: {e}", file=sys.stderr)
        diff = 0
        played_today = False
        last_game_date = None
    cl_games = classical.get("games", 0)
    h2h_prev = (h2h_state or {}).get(username.lower())
    h2h = None
    h2h_ok = False
    if h2h_prev and h2h_prev.get("games") == cl_games:
        h2h = tuple(h2h_prev["h2h"]) if h2h_prev.get("h2h") else None
        h2h_ok = True
    else:
        if _h2h_streak >= 3:
            print(f"  H2H uebersprungen fuer {username} (Lichess drosselt)", file=sys.stderr)
        else:
            try:
                h2h = fetch_h2h_score(username)
                h2h_ok = True
                _h2h_streak = 0
            except Exception as e:
                _h2h_streak += 1
                print(f"  H2H unvollstaendig fuer {username}: {e}", file=sys.stderr)
        if not h2h_ok and h2h_prev and h2h_prev.get("h2h"):
            h2h = tuple(h2h_prev["h2h"])
    return {"name": username, "rating": rating, "provisional": provisional, "rd": rd, "prog": prog, "diff": diff, "played_today": played_today, "last_game_date": last_game_date, "h2h": h2h, "cl_games": cl_games, "h2h_ok": h2h_ok, "error": False}

def dim65(hex_color):
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2],16), int(h[2:4],16), int(h[4:6],16)
    return "#{:02x}{:02x}{:02x}".format(int(r*0.65), int(g*0.65), int(b*0.65))

def generate_html(players_data, color_stats=None, page_variant="alle", cache=None):
    if cache is None:
        cache = {}
    months = ["Januar","Februar","März","April","Mai","Juni","Juli","August","September","Oktober","November","Dezember"]
    import zoneinfo
    now = datetime.now(zoneinfo.ZoneInfo("Europe/Berlin"))
    now_str = f"{now.day}. {months[now.month-1]} {now.hour}:{now.minute:02d} Uhr"

    rows = ""
    prev_hundred = None
    row_num = 0
    for p in players_data:
        if p["error"]:
            continue
        diff = p["diff"]
        diff_sign = "+" if diff >= 0 else ""
        is_highlight = p["name"].lower() in {h.lower() for h in HIGHLIGHT_PLAYERS}

        # Gelb wenn in letzten 7 Tagen gespielt
        key = p["name"].lower()
        played_recently = False
        if key in cache:
            entry = cache[key]
            last_played = entry["last_played"] if isinstance(entry, dict) else None
            if last_played:
                import zoneinfo as _zi
                today_berlin_date = datetime.now(_zi.ZoneInfo("Europe/Berlin")).date()
                days_ago = (today_berlin_date - date.fromisoformat(last_played)).days
                played_recently = days_ago < 7

        is_bot = p["name"].lower().startswith("maia") or p["name"].lower() in {b.lower() for b in BOT_PLAYERS}

        if is_bot:
            base_color = "#47678D" if p.get("provisional") else "#0075FA"
            text_color   = base_color
            rating_color = text_color
        else:
            if played_recently:
                base_color = "#a68900" if p.get("provisional") else "#ffd700"
            else:
                base_color = "#a6a6a6" if p.get("provisional") else "#ffffff"

            text_color   = dim65(base_color) if p.get("provisional") else base_color
            rating_color = text_color

        name_style   = "font-weight:bold;" if is_highlight else ""
        rating_style = "font-weight:bold;" if is_highlight else ""

        # Differenz: grün / rot / neutral
        if diff > 0:
            raw_diff_color = "#5fdd8a" if is_highlight else "#3dbd6a"
        elif diff < 0:
            raw_diff_color = "#ff6b6b" if is_highlight else "#cc4444"
        else:
            raw_diff_color = base_color
        diff_color = dim65(raw_diff_color) if p.get("provisional") else raw_diff_color

        diff_str = f"{diff_sign}{diff}" if diff != 0 else ""

        current_hundred = p["rating"] // 100
        if prev_hundred is not None and current_hundred < prev_hundred:
            rows += '      <tr><td colspan="4" style="border-top:1px solid #666666;padding:3px 0 0 0;"></td></tr>\n'
        prev_hundred = current_hundred
        row_num += 1

        h2h = p.get("h2h")
        if h2h:
            my_s, opp_s = float(h2h[0]), float(h2h[1])
            if my_s > opp_s:
                h2h_color = "#3d7a52"
            elif my_s < opp_s:
                h2h_color = "#7a3d3d"
            else:
                h2h_color = "#555555"
            h2h_str = f"&nbsp;&nbsp;<span style='color:{h2h_color};font-size:0.78em;'>{h2h[0]}-{h2h[1]}</span>"
        else:
            h2h_str = ""

        if p['name'].lower() == "schachpinguin3000":
            display_name = "schachpinguin"
        elif p['name'].lower() == "botfather-slay":
            display_name = "botfather-s"
        else:
            display_name = p['name']
        if is_highlight:
            display_name = f"&gt;&gt; {display_name}"

        rd_str = ""
        if is_highlight:
            rd_val = p.get("rd")
            if rd_val:
                rd_rounded = round(rd_val)
                warn = "<svg width='14' height='14' viewBox='0 0 24 24' style='vertical-align:-2px;'><path d='M12 2 L23 21 L1 21 Z' fill='#e8a33d'/><text x='12' y='19' font-size='14' font-weight='bold' fill='#1a1a1a' text-anchor='middle'>!</text></svg>&nbsp;" if 100 <= rd_rounded <= 110 else ""
                rd_str = f"&nbsp;<span style='color:#555555;font-size:0.78em;font-weight:normal;font-style:normal;'>{warn}{rd_rounded}</span>"

        prog = p.get("prog", 0)
        if prog > 0:
            prog_symbol = "&#9650;"
            sym_class = "sym-tri"
            sym_color = "#287b45"
        elif prog < 0:
            prog_symbol = "&#9660;"
            sym_class = "sym-tri"
            sym_color = "#852c2c"
        else:
            prog_symbol = "&#9679;"
            sym_class = "sym-dot"
            sym_color = "#464646"
        arrow_html = f"<span class='{sym_class}' style='color:{sym_color};font-style:normal;font-weight:normal;display:inline-block;'>{prog_symbol}</span>&nbsp;"

        player_key = p["name"].lower()

        rows += (
            f"      <tr>\n"
            f"        <td class=\"rownum\" style=\"color:#555555;text-align:right;white-space:nowrap;\">{row_num}</td>\n"
            f"        <td style=\"color:{text_color};white-space:nowrap;\"><a href='https://lichess.org/@/{p['name']}/all' target='_blank' style='color:inherit;text-decoration:none;cursor:pointer;{name_style}'>{display_name}</a>{rd_str}{h2h_str}</td>\n"
            f"        <td style=\"color:{diff_color};text-align:right;{rating_style}white-space:nowrap;\">{diff_str}</td>\n"
            f"        <td style=\"color:{rating_color};{rating_style}white-space:nowrap;padding-top:0;padding-bottom:0;overflow:visible;\">"
            f"<span style='display:flex;align-items:baseline;width:100%;'>"
            f"<span style='flex:1;text-align:center;font-variant-numeric:tabular-nums;'>{arrow_html}{p['rating']}</span>"
            f"<span class='poschg pcbox' data-name='{player_key}' style='text-align:right;flex-shrink:0;'></span>"
            f"</span></td>\n"
            f"      </tr>\n"
        )

    color_html = ""
    if color_stats:
        w, b, days, hours, minutes, wins, draws, losses, white_pct, black_pct = color_stats
        total = w + b
        color_html = f"""  <div style="margin-top:2em;font-size:17px;color:#555555;text-align:center;line-height:1.6;">{total} Partien<br>weiss <span style="color:#a6a6a6;">{w}</span> <span style="color:#555555;font-size:0.85em;">({white_pct}%)</span> – schwarz <span style="color:#a6a6a6;">{b}</span> <span style="color:#555555;font-size:0.85em;">({black_pct}%)</span><br>gewonnen {wins} – remis {draws} – verloren {losses}<br>Gesamtspielzeit<br>{days} Tage&nbsp;&nbsp;{hours} Std.&nbsp;&nbsp;{minutes} Min.</div>
  <div style="margin-bottom:1.5em;"></div>
"""

    html = f"""<!DOCTYPE html>
<html lang="de">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>lichess classic</title>
<meta http-equiv="refresh" content="300">
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    background: #1a1a1a;
    font-family: Arial, sans-serif;
    font-weight: normal;
    min-height: 100vh;
    display: flex;
    justify-content: center;
    align-items: flex-start;
    padding: 4rem 0 1.5rem 0;
  }}
  html, body {{
    overflow-x: hidden;
    max-width: 100%;
    touch-action: pan-y;
  }}
  .wrapper {{
    display: inline-block;
    text-align: left;
    max-width: 100vw;
    width: 700px;
  }}
  h1 {{
    font-size: 22px;
    font-weight: normal;
    color: #dddddd;
    margin-bottom: 0;
    white-space: nowrap;
  }}
  @media (min-width: 601px) {{
    .wrapper {{
      padding-left: 1em;
      padding-right: 1em;
    }}
  }}
  table {{
    border-collapse: collapse;
    table-layout: fixed;
    width: 100%;
  }}
  td {{
    padding: 0.1rem 1rem 0.1rem 0;
    font-size: 23px;
    font-weight: normal;
    overflow: hidden;
    text-overflow: ellipsis;
  }}
  .rownum {{
    padding-right: 1.1rem;
  }}
  .sym-tri {{
    font-size: 20px;
    vertical-align: -1px;
  }}
  .sym-dot {{
    font-size: 19px;
    vertical-align: 1px;
  }}
  .pcbox {{
    width: 2.4em;
    overflow: visible;
  }}
  .pcval {{
    color: #6b6b6b;
    font-size: 0.78em;
  }}
  .updated {{
    font-size: 16px;
    color: #dddddd;
    white-space: nowrap;
  }}
  @media (max-width: 600px) {{
    body {{
      align-items: flex-start;
      justify-content: center;
      padding: 1.2rem 0.5rem;
    }}
    .wrapper {{
      transform: none;
      width: calc(100vw - 1rem);
      overflow-x: hidden;
    }}
    h1 {{
      font-size: 19px;
    }}
    .updated {{
      font-size: 13px;
    }}
    td {{
      font-size: 20px;
      padding: 0.1rem 1rem 0.1rem 0;
    }}
    .rownum {{
      padding-right: 0.9rem !important;
    }}
    .sym-tri {{
      font-size: 17px;
    }}
    .sym-dot {{
      font-size: 13.6px;
    }}
    .pcbox {{
      width: 0.9em;
    }}
    .pcval {{
      font-size: 0.5em;
    }}
  }}
</style>
</head>
<body>
<div class="wrapper">
  <div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:2rem;width:100%;gap:1rem;">
    <h1><a href="https://github.com/akabeka-git/lichess_ratings_online/actions/workflows/update.yml" target="_blank" style="color:inherit;text-decoration:none;">&nbsp;&nbsp;&nbsp;lichess classic</a></h1>
    <div style="text-align:right;">
      <div class="updated">{now_str}</div>
      <div style="font-size:12px;margin-top:2px;">
        <a href="index.html" style="color:{'#dddddd' if page_variant=='alle' else '#555555'};text-decoration:none;">alle</a>
        <span style="color:#555555;"> · </span>
        <a href="stabil.html" style="color:{'#dddddd' if page_variant=='stabil' else '#555555'};text-decoration:none;">stabil</a>
        <span style="color:#555555;"> · </span>
        <a href="nobots.html" style="color:{'#dddddd' if page_variant=='nobots' else '#555555'};text-decoration:none;">nobots</a>
        <span style="color:#555555;"> · </span>
        <a href="verlauf.html" style="color:{'#dddddd' if page_variant=='verlauf' else '#555555'};text-decoration:none;">verlauf</a>
        <span style="color:#555555;"> · </span>
        <a href="play.html" style="color:{'#dddddd' if page_variant=='play' else '#555555'};text-decoration:none;">play</a>
      </div>
    </div>
  </div>
  <table>
    <colgroup>
      <col style="width:8%">
      <col style="width:52%">
      <col style="width:15%">
      <col style="width:25%">
    </colgroup>
    <tbody>
{rows}    </tbody>
  </table>
{color_html}</div>
<script>
(function() {{
  var storageKey = "lichess_pos_{page_variant}";
  var highlightPlayers = {sorted([h.lower() for h in HIGHLIGHT_PLAYERS])};
  var threeDaysMs = 3 * 24 * 60 * 60 * 1000;
  var now = Date.now();
  var spans = document.querySelectorAll('.poschg');
  var currentPositions = {{}};
  spans.forEach(function(el, idx) {{
    currentPositions[el.dataset.name] = idx + 1;
  }});
  var storedRaw = null;
  try {{ storedRaw = localStorage.getItem(storageKey); }} catch (e) {{}}
  var stored = storedRaw ? JSON.parse(storedRaw) : {{}};
  var isFirstRun = Object.keys(stored).length === 0;
  var updated = {{}};
  spans.forEach(function(el) {{
    var name = el.dataset.name;
    var newPos = currentPositions[name];
    var raw = stored[name];
    // Migration: altes Format war eine reine Zahl statt {{pos, delta}}
    var entry = (raw && typeof raw === "object" && "pos" in raw) ? raw : null;
    if (entry && (typeof entry.pos !== "number" || isNaN(entry.pos) || entry.delta === "NaN")) {{
      entry = null; // kaputter Wert aus fehlerhaftem Zwischenstand -> verwerfen
    }}
    var oldFlatPos = (typeof raw === "number") ? raw : null;
    var displayDelta;
    if (isFirstRun) {{
      // Allererster Aufruf: Basiswert nur still anlegen, nichts anzeigen
      displayDelta = null;
      updated[name] = {{ pos: newPos, delta: "", ts: now }};
    }} else if (!entry && oldFlatPos === null) {{
      // Echter Neuzugang in der Liste
      displayDelta = "neu";
      updated[name] = {{ pos: newPos, delta: "neu", ts: now }};
    }} else if (!entry && oldFlatPos !== null) {{
      // Migration von altem Format: einmalig vergleichen, dann neues Format anlegen
      if (oldFlatPos !== newPos) {{
        var mdelta = oldFlatPos - newPos;
        displayDelta = mdelta > 0 ? ("+" + mdelta) : String(mdelta);
      }} else {{
        displayDelta = null;
      }}
      updated[name] = {{ pos: newPos, delta: displayDelta || "", ts: now }};
    }} else if (entry.pos !== newPos) {{
      // Position hat sich seit dem letzten Mal veraendert -> neuer Wert
      var delta = entry.pos - newPos;
      displayDelta = delta > 0 ? ("+" + delta) : String(delta);
      updated[name] = {{ pos: newPos, delta: displayDelta, ts: now }};
    }} else {{
      // Keine Veraenderung -> pruefen ob abgelaufen (ausser highlight-spieler)
      var entryTs = entry.ts || now;
      var isHighlight = highlightPlayers.indexOf(name) !== -1;
      if (!isHighlight && (now - entryTs) > threeDaysMs) {{
        displayDelta = null;
        updated[name] = {{ pos: newPos, delta: "", ts: entryTs }};
      }} else {{
        displayDelta = entry.delta;
        updated[name] = {{ pos: newPos, delta: entry.delta, ts: entryTs }};
      }}
    }}
    if (displayDelta) {{
      var color = "#6b6b6b";
      if (displayDelta.charAt(0) === "+") {{ color = "#3dbd6a"; }}
      else if (displayDelta.charAt(0) === "-") {{ color = "#cc4444"; }}
      el.innerHTML = "<span class='pcval' style='color:" + color + ";'>" + displayDelta + "</span>";
    }}
  }});
  try {{ localStorage.setItem(storageKey, JSON.stringify(updated)); }} catch (e) {{}}
}})();
</script>
</body>
</html>"""
    return html

def generate_verlauf_html(histories):
    import zoneinfo
    months = ["Januar","Februar","März","April","Mai","Juni","Juli","August","September","Oktober","November","Dezember"]
    now = datetime.now(zoneinfo.ZoneInfo("Europe/Berlin"))
    now_str = f"{now.day}. {months[now.month-1]} {now.hour}:{now.minute:02d} Uhr"

    # Farbpalette per HSL-Rotation, damit auch bei vielen Spielern gut unterscheidbare Farben entstehen
    names = list(histories.keys())
    highlight_lower = {h.lower() for h in HIGHLIGHT_PLAYERS}
    datasets_js = []
    legend_js = []
    for i, name in enumerate(names):
        safe_name = name.replace("'", "")
        if safe_name.lower() == "botfather-slay":
            safe_name = "botfather-s"
        is_hl = name.lower() in highlight_lower
        hue = int(i * 360 / max(len(names), 1))
        color = f"hsl({hue}, 70%, 60%)"
        points = histories[name]
        data_points = ", ".join(f"{{x:'{d}',y:{r}}}" for d, r in points)
        dash = "[]" if is_hl else "[2,3]"
        hidden = "false" if is_hl else "true"
        datasets_js.append(
            f"{{label:'{safe_name}',data:[{data_points}],borderColor:'{color}',"
            f"backgroundColor:'{color}',borderWidth:2,pointRadius:0,tension:0.1,"
            f"borderDash:{dash},hidden:{hidden}}}"
        )
        legend_js.append(f"{{name:'{safe_name}',color:'{color}',hidden:{hidden}}}")

    # Zwei feste Referenzlinien, die immer sichtbar bleiben und nicht in der Legende auftauchen
    for ref_value in (1600, 1800):
        ref_points = "{x:'2026-01-01',y:%d}, {x:'2030-01-01',y:%d}" % (ref_value, ref_value)
        datasets_js.append(
            f"{{label:'{ref_value}',data:[{ref_points}],borderColor:'#777777',"
            f"backgroundColor:'#777777',borderWidth:1,pointRadius:0,tension:0,"
            f"borderDash:[],hidden:false}}"
        )

    datasets_str = ",\n    ".join(datasets_js)
    legend_str = ",\n    ".join(legend_js)

    html = f"""<!DOCTYPE html>
<html lang="de">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>lichess classic</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4"></script>
<script src="https://cdn.jsdelivr.net/npm/chartjs-adapter-date-fns@3"></script>
<script src="https://cdn.jsdelivr.net/npm/chartjs-plugin-zoom@2"></script>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    overflow-x: hidden;
    max-width: 100%;
    touch-action: pan-y;
  }}
  body {{
    background: #1a1a1a;
    font-family: Arial, sans-serif;
    min-height: 100vh;
    display: flex;
    justify-content: center;
    padding: 1.5rem 0.5rem;
  }}
  .wrapper {{
    display: inline-block;
    text-align: left;
    width: 700px;
    max-width: calc(100vw - 1rem);
  }}
  h1 {{
    font-size: 22px;
    font-weight: normal;
    color: #dddddd;
    margin-bottom: 0;
    white-space: nowrap;
  }}
  .updated {{
    font-size: 16px;
    color: #dddddd;
    white-space: nowrap;
  }}
  .chart-container {{
    position: relative;
    height: 60vh;
    min-height: 350px;
    margin-top: 2rem;
  }}
  .hint {{
    color: #555555;
    font-size: 13px;
    text-align: center;
    margin-top: 1rem;
  }}
  .rangebtn {{
    background: #2a2a2a;
    color: #cccccc;
    border: 1px solid #3a3a3a;
    border-radius: 4px;
    padding: 0.4rem 0.9rem;
    font-size: 13px;
    cursor: pointer;
    font-family: Arial, sans-serif;
  }}
  .rangebtn:hover {{
    background: #3a3a3a;
  }}
  .rangebtn.active {{
    background: #0075FA;
    color: #ffffff;
    border-color: #0075FA;
  }}
  .legenditem {{
    display: flex;
    align-items: center;
    gap: 0.35em;
    cursor: pointer;
    font-size: 12px;
    color: #cccccc;
    user-select: none;
  }}
  .legenditem.dimmed {{
    color: #555555;
  }}
  .legendswatch {{
    display: inline-block;
    width: 10px;
    height: 10px;
    border-radius: 2px;
  }}
  @media (min-width: 601px) {{
    .wrapper {{
      padding-left: 1em;
      padding-right: 1em;
    }}
  }}
  @media (max-width: 600px) {{
    h1 {{
      font-size: 19px;
    }}
    .updated {{
      font-size: 13px;
    }}
  }}
</style>
</head>
<body>
<div class="wrapper">
  <div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:1rem;width:100%;gap:1rem;">
    <h1><a href="https://github.com/akabeka-git/lichess_ratings_online/actions/workflows/update.yml" target="_blank" style="color:inherit;text-decoration:none;">&nbsp;&nbsp;&nbsp;lichess classic</a></h1>
    <div style="text-align:right;">
      <div class="updated">{now_str}</div>
      <div style="font-size:12px;margin-top:2px;">
        <a href="index.html" style="color:#555555;text-decoration:none;">alle</a>
        <span style="color:#555555;"> · </span>
        <a href="stabil.html" style="color:#555555;text-decoration:none;">stabil</a>
        <span style="color:#555555;"> · </span>
        <a href="nobots.html" style="color:#555555;text-decoration:none;">nobots</a>
        <span style="color:#555555;"> · </span>
        <a href="verlauf.html" style="color:#dddddd;text-decoration:none;">verlauf</a>
        <span style="color:#555555;"> · </span>
        <a href="play.html" style="color:#555555;text-decoration:none;">play</a>
      </div>
    </div>
  </div>
  <div class="chart-container">
    <canvas id="ratingChart"></canvas>
  </div>
  <div style="text-align:center;margin-top:1rem;display:flex;flex-wrap:wrap;justify-content:center;gap:0.5rem;">
    <button class="rangebtn" data-days="0">Alles</button>
    <button class="rangebtn" data-days="365">1 Jahr</button>
    <button class="rangebtn active" data-days="180">6 Monate</button>
    <button class="rangebtn" data-days="90">3 Monate</button>
    <button class="rangebtn" data-days="30">1 Monat</button>
    <button class="rangebtn" data-days="7">1 Woche</button>
  </div>
  <div id="customLegend" style="text-align:center;margin-top:1rem;display:flex;flex-wrap:wrap;justify-content:center;gap:0.6rem;"></div>
  <div class="hint">Legende antippen blendet einzelne Spieler aus &middot; Ziehen zum Zoomen</div>
</div>
<script>
  const ctx = document.getElementById('ratingChart').getContext('2d');
  const initialFrom = new Date();
  initialFrom.setDate(initialFrom.getDate() - 180);
  const initialTo = new Date();
  const ratingChart = new Chart(ctx, {{
    type: 'line',
    data: {{
      datasets: [
        {datasets_str}
      ]
    }},
    options: {{
      responsive: true,
      maintainAspectRatio: false,
      interaction: {{ mode: 'nearest', axis: 'x', intersect: false }},
      scales: {{
        x: {{
          type: 'time',
          time: {{ unit: 'month' }},
          min: initialFrom,
          max: initialTo,
          ticks: {{
            color: '#888888',
            callback: function(value) {{
              const monthNames = ['Januar','Februar','März','April','Mai','Juni','Juli','August','September','Oktober','November','Dezember'];
              const d = new Date(value);
              return monthNames[d.getMonth()];
            }}
          }},
          grid: {{ color: '#2a2a2a' }}
        }},
        y: {{
          ticks: {{ color: '#888888' }},
          grid: {{ color: '#2a2a2a' }}
        }}
      }},
      plugins: {{
        legend: {{
          display: false
        }},
        tooltip: {{
          mode: 'nearest',
          intersect: false
        }},
        zoom: {{
          zoom: {{
            wheel: {{ enabled: true }},
            pinch: {{ enabled: true }},
            drag: {{ enabled: true, modifierKey: null }},
            mode: 'x'
          }},
          pan: {{ enabled: true, mode: 'x' }}
        }}
      }}
    }}
  }});

  document.querySelectorAll('.rangebtn').forEach(function(btn) {{
    btn.addEventListener('click', function() {{
      document.querySelectorAll('.rangebtn').forEach(function(b) {{ b.classList.remove('active'); }});
      btn.classList.add('active');
      const days = parseInt(btn.dataset.days, 10);
      if (days === 0) {{
        ratingChart.options.scales.x.min = new Date('2026-01-01');
        ratingChart.options.scales.x.max = new Date();
      }} else {{
        const now = new Date();
        const from = new Date();
        from.setDate(now.getDate() - days);
        ratingChart.options.scales.x.min = from;
        ratingChart.options.scales.x.max = now;
      }}
      ratingChart.update();
    }});
  }});

  const legendData = [
    {legend_str}
  ];
  const visKey = "lichess_verlauf_visibility";
  let savedVis = {{}};
  try {{
    const raw = localStorage.getItem(visKey);
    savedVis = raw ? JSON.parse(raw) : {{}};
  }} catch (e) {{}}

  function saveVisibility() {{
    const state = {{}};
    legendData.forEach(function(item, idx) {{
      const meta = ratingChart.getDatasetMeta(idx);
      const isHidden = meta.hidden === null ? ratingChart.data.datasets[idx].hidden : meta.hidden;
      state[item.name] = !!isHidden;
    }});
    try {{ localStorage.setItem(visKey, JSON.stringify(state)); }} catch (e) {{}}
  }}

  const legendContainer = document.getElementById('customLegend');
  legendData.forEach(function(item, idx) {{
    // Gespeicherten Zustand uebernehmen, falls vorhanden (unbekannte/neue Spieler behalten Standard)
    if (Object.prototype.hasOwnProperty.call(savedVis, item.name)) {{
      const wantHidden = savedVis[item.name];
      ratingChart.getDatasetMeta(idx).hidden = wantHidden;
      item.hidden = wantHidden;
    }}

    const el = document.createElement('div');
    el.className = 'legenditem' + (item.hidden ? ' dimmed' : '');
    el.innerHTML = "<span class='legendswatch' style='background:" + item.color + ";'></span>" + item.name;
    el.addEventListener('click', function() {{
      const meta = ratingChart.getDatasetMeta(idx);
      const currentlyHidden = meta.hidden === null ? ratingChart.data.datasets[idx].hidden : meta.hidden;
      meta.hidden = !currentlyHidden;
      el.classList.toggle('dimmed', meta.hidden);
      ratingChart.update();
      saveVisibility();
    }});
    legendContainer.appendChild(el);
  }});
  ratingChart.update();
</script>
</body>
</html>"""
    return html

def compute_play_status(rd, days_since_last_game):
    """Berechnet den Status-Indikator gemaess aufsteigender Prioritaet:
    gruen < gelb < orange < rot -- eine hoehere Stufe ueberschreibt immer eine niedrigere."""
    if rd is not None and rd > 109:
        return "red"
    if rd is not None and rd > 99:
        return "orange"
    if days_since_last_game is None or days_since_last_game > 10:
        return "yellow"
    return "green"

def generate_play_html(status_data, color_stats=None):
    import zoneinfo
    months = ["Januar","Februar","März","April","Mai","Juni","Juli","August","September","Oktober","November","Dezember"]
    now = datetime.now(zoneinfo.ZoneInfo("Europe/Berlin"))
    now_str = f"{now.day}. {months[now.month-1]} {now.hour}:{now.minute:02d} Uhr"

    icons = {
        "green":  "<svg width='36' height='36' viewBox='0 0 24 24'><path d='M9 16.2L4.8 12l-1.4 1.4L9 19 21 7l-1.4-1.4z' fill='#3dbd6a'/></svg>",
        "yellow": "<svg width='30' height='30' viewBox='0 0 24 24'><circle cx='12' cy='12' r='9' fill='#e8d23d'/></svg>",
        "orange": "<svg width='30' height='30' viewBox='0 0 24 24'><circle cx='12' cy='12' r='9' fill='#e8a33d'/></svg>",
        "red":    "<svg width='30' height='30' viewBox='0 0 24 24'><circle cx='12' cy='12' r='9' fill='#cc4444'/></svg>",
    }

    suggestion_word = ""
    if color_stats:
        w = color_stats[0]
        b = color_stats[1]
        diff = b - w
        if diff >= 3:
            suggestion_word = "spielt weiss"
        elif -diff >= 3:
            suggestion_word = "spielt schwarz"

    rows_html = ""
    emoji_map = {"botfather-slay": "&#129302;", "pion-panique": "&#128036;"}
    for i, (name, status) in enumerate(status_data):
        icon = icons.get(status, "")
        emoji = emoji_map.get(name.lower(), "")
        emoji_prefix = f"{emoji}&nbsp;" if emoji else ""
        rows_html += f"""  <div class="play-row">
    <a href='https://lichess.org/@/{name}/all' target='_blank' class="play-name" style="text-decoration:none;color:#dddddd;">{emoji_prefix}{name}</a>
    <span class="play-icon">{icon}</span>
  </div>
"""
        if name.lower() == "botfather-slay" and suggestion_word:
            rows_html += f"""  <div class="play-suggestion">{suggestion_word}</div>
"""

    html = f"""<!DOCTYPE html>
<html lang="de">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>lichess classic</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    overflow-x: hidden;
    max-width: 100%;
    touch-action: pan-y;
  }}
  body {{
    background: #1a1a1a;
    font-family: Arial, sans-serif;
    min-height: 100vh;
    display: flex;
    justify-content: center;
    align-items: flex-start;
    padding: 1.5rem 0.5rem;
  }}
  .wrapper {{
    display: inline-block;
    text-align: left;
    width: 700px;
    max-width: calc(100vw - 1rem);
  }}
  h1 {{
    font-size: 22px;
    font-weight: normal;
    color: #dddddd;
    margin-bottom: 0;
    white-space: nowrap;
  }}
  .updated {{
    font-size: 16px;
    color: #dddddd;
    white-space: nowrap;
  }}
  .play-row {{
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 1rem;
    width: 100%;
    padding: 0.3rem 0;
  }}
  .play-name {{
    color: #dddddd;
    font-size: 48px;
    font-weight: bold;
    text-align: center;
  }}
  .play-icon {{
    display: flex;
    align-items: center;
  }}
  .play-suggestion {{
    color: #ffffff;
    font-size: 22px;
    text-align: center;
    width: 100%;
    margin-top: 0;
    padding-top: 0;
  }}
  @media (min-width: 601px) {{
    .wrapper {{
      padding-left: 1em;
      padding-right: 1em;
    }}
  }}
  @media (max-width: 600px) {{
    h1 {{
      font-size: 19px;
    }}
    .updated {{
      font-size: 13px;
    }}
    .play-name {{
      font-size: 28px;
    }}
    .play-suggestion {{
      font-size: 19px;
    }}
  }}
</style>
</head>
<body>
<div class="wrapper">
  <div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:1rem;width:100%;gap:1rem;">
    <h1><a href="https://github.com/akabeka-git/lichess_ratings_online/actions/workflows/update.yml" target="_blank" style="color:inherit;text-decoration:none;">&nbsp;&nbsp;&nbsp;lichess classic</a></h1>
    <div style="text-align:right;">
      <div class="updated">{now_str}</div>
      <div style="font-size:12px;margin-top:2px;">
        <a href="index.html" style="color:#555555;text-decoration:none;">alle</a>
        <span style="color:#555555;"> · </span>
        <a href="stabil.html" style="color:#555555;text-decoration:none;">stabil</a>
        <span style="color:#555555;"> · </span>
        <a href="nobots.html" style="color:#555555;text-decoration:none;">nobots</a>
        <span style="color:#555555;"> · </span>
        <a href="verlauf.html" style="color:#555555;text-decoration:none;">verlauf</a>
        <span style="color:#555555;"> · </span>
        <a href="play.html" style="color:#dddddd;text-decoration:none;">play</a>
      </div>
    </div>
  </div>
</div>
<div style="position:fixed;top:33.3vh;left:50%;transform:translate(-50%,0);width:100%;max-width:700px;padding:0 0.5rem;">
{rows_html}</div>
</body>
</html>"""
    return html

def main():
    if not is_online():
        print(f"[{datetime.now().strftime('%H:%M:%S')}] Kein Internet — Script wird beendet.")
        sys.exit(0)

    PLAYERS = load_players()
    print(f"[{datetime.now().strftime('%H:%M:%S')}] Starte Lichess-Abruf fuer {len(PLAYERS)} Spieler ...")
    print(f"  Abfragen mit {len(_TOKENS)} Token(s).")
    bulk_info = fetch_users_bulk(PLAYERS)
    player_state = load_cache().get("_player_state", {})
    print(f"  Sammelabfrage: {len(bulk_info)} von {len(PLAYERS)} Spielern erhalten.")
    players_data = []
    consecutive_errors = 0
    aborted = False
    for username in PLAYERS:
        print(f"  -> {username} ...", end=" ", flush=True)
        data = fetch_player_data(username, bulk_info.get(username.lower()), player_state)
        players_data.append(data)
        print(f"Rating: {data['rating']}, Heute: {'+' if data['diff']>=0 else ''}{data['diff']}")
        if data["error"]:
            consecutive_errors += 1
            if consecutive_errors >= 3:
                aborted = True
                break
        else:
            consecutive_errors = 0
        time.sleep(3)

    error_count = sum(1 for p in players_data if p["error"])
    if aborted or error_count > len(PLAYERS) // 3:
        print(f"\n  ABBRUCH: {error_count} von {len(PLAYERS)} Abfragen fehlgeschlagen "
              "(vermutlich Lichess-Rate-Limit). Seiten und Cache bleiben unveraendert.", file=sys.stderr)
        sys.exit(1)

    # Cache laden und Werte mergen
    cache = load_cache()
    for p in players_data:
        if not p["error"] and p.get("h2h_ok"):
            player_state[p["name"].lower()] = {"games": p.get("cl_games"), "h2h": list(p["h2h"]) if p["h2h"] else None}
    cache["_player_state"] = player_state
    import zoneinfo
    today_str = datetime.now(zoneinfo.ZoneInfo("Europe/Berlin")).date().isoformat()
    for p in players_data:
        if not p["error"]:
            key = p["name"].lower()
            played_today = p.get("played_today", p["diff"] != 0)
            last_game_date = p.get("last_game_date")
            if played_today:
                cache[key] = {"diff": p["diff"], "last_played": today_str}
            elif key in cache:
                p["diff"] = cache[key]["diff"] if isinstance(cache[key], dict) else cache[key]
                if last_game_date and isinstance(cache[key], dict):
                    if (cache[key].get("last_played") or "") < last_game_date:
                        cache[key]["last_played"] = last_game_date
            elif last_game_date:
                cache[key] = {"diff": p["diff"], "last_played": last_game_date}

    players_data.sort(key=lambda p: p["rating"], reverse=True)

    print("  Rufe Farbstatistiken ab ...")
    color_stats = fetch_color_stats(cache)
    save_cache(cache)

    os.makedirs(PUBLIC_DIR, exist_ok=True)

    html_alle = generate_html(players_data, color_stats, page_variant="alle", cache=cache)
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.write(html_alle)
    print(f"\n  HTML gespeichert: {OUTPUT_FILE}")

    stable_players = [p for p in players_data if p["error"] or not p.get("provisional")]
    html_stabil = generate_html(stable_players, color_stats, page_variant="stabil", cache=cache)
    with open(STABIL_FILE, "w", encoding="utf-8") as f:
        f.write(html_stabil)
    print(f"  HTML gespeichert: {STABIL_FILE}")

    nobots_players = [
        p for p in stable_players
        if p["error"]
        or p["name"].lower() == "botfather-slay"
        or (not p["name"].lower().startswith("maia") and p["name"].lower() not in {b.lower() for b in BOT_PLAYERS})
    ]
    html_nobots = generate_html(nobots_players, color_stats, page_variant="nobots", cache=cache)
    with open(NOBOTS_FILE, "w", encoding="utf-8") as f:
        f.write(html_nobots)
    print(f"  HTML gespeichert: {NOBOTS_FILE}")

    verlauf_names = [p["name"] for p in nobots_players if not p["error"]]
    histories = get_rating_histories(verlauf_names, cache)
    save_cache(cache)
    html_verlauf = generate_verlauf_html(histories)
    with open(VERLAUF_FILE, "w", encoding="utf-8") as f:
        f.write(html_verlauf)
    print(f"  HTML gespeichert: {VERLAUF_FILE}")

    import zoneinfo as _zi
    today_berlin_date = datetime.now(_zi.ZoneInfo("Europe/Berlin")).date()
    players_lookup = {p["name"].lower(): p for p in players_data if not p["error"]}
    play_order = ["botfather-slay", "pion-panique"]
    status_data = []
    for pname in play_order:
        p = players_lookup.get(pname)
        if not p:
            continue
        rd = p.get("rd")
        entry = cache.get(pname)
        last_played = entry["last_played"] if isinstance(entry, dict) else None
        days_since = None
        if last_played:
            days_since = (today_berlin_date - date.fromisoformat(last_played)).days
        status = compute_play_status(rd, days_since)
        status_data.append((p["name"], status))

    html_play = generate_play_html(status_data, color_stats)
    with open(PLAY_FILE, "w", encoding="utf-8") as f:
        f.write(html_play)
    print(f"  HTML gespeichert: {PLAY_FILE}")


if __name__ == "__main__":
    main()
