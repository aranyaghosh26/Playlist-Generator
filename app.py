import mysql.connector
from flask import Flask, render_template, request

app = Flask(__name__)

def get_connection():
    return mysql.connector.connect(
        host="localhost",
        user="root",
        password="150726@mysql",
        database="Python_Playlist_Dataset"
    )

@app.route("/")
def home():
    connection = get_connection()
    cursor = connection.cursor(dictionary=True)

    cursor.execute("SELECT * FROM Genre_table")
    genres = cursor.fetchall()

    cursor.execute("SELECT * FROM Mood_table")
    moods = cursor.fetchall()

    cursor.execute("SELECT * FROM Era_table")
    eras = cursor.fetchall()

    cursor.execute("SELECT * FROM Artist_table")
    artists = cursor.fetchall()

    cursor.close()
    connection.close()

    return render_template(
        "index.html",
        genres=genres,
        moods=moods,
        eras=eras,
        artists=artists
    )
    
    

def load_playlist_dataset(cursor):
    # Fetch every song, not just songs from selected genres.
    cursor.execute("""
        SELECT s.Song_Id, s.Song_Name, e.Era_Name
        FROM Song_main_table AS s
        JOIN Era_table AS e ON s.Era_Id = e.Era_Id
    """)
    rows = cursor.fetchall()

    songs = {
        row["Song_Id"]: {
            "id": row["Song_Id"],
            "name": row["Song_Name"],
            "era": row["Era_Name"],
            "genres": set(),
            "moods": set(),
            "artists": set()
        }
        for row in rows
    }

    # Attach all genres to their songs.
    cursor.execute("""
        SELECT sg.Song_Id, g.Genre_Name
        FROM Song_Genre_relation_table AS sg
        JOIN Genre_table AS g ON sg.Genre_Id = g.Genre_Id
    """)
    for row in cursor.fetchall():
        songs[row["Song_Id"]]["genres"].add(row["Genre_Name"])

    # Attach all moods.
    cursor.execute("""
        SELECT sm.Song_Id, m.Mood_Name
        FROM Song_Mood_relation_table AS sm
        JOIN Mood_table AS m ON sm.Mood_Id = m.Mood_Id
    """)
    for row in cursor.fetchall():
        songs[row["Song_Id"]]["moods"].add(row["Mood_Name"])

    # Attach all artists, including collaborations.
    cursor.execute("""
        SELECT sa.Song_Id, a.Artist_Name
        FROM Song_Artist_relation_table AS sa
        JOIN Artist_table AS a ON sa.Artist_Id = a.Artist_Id
    """)
    for row in cursor.fetchall():
        songs[row["Song_Id"]]["artists"].add(row["Artist_Name"])

    return list(songs.values())


@app.route("/generate", methods=["POST"])
def generate():
    # Receive the selected IDs from the HTML form.
    selected_genres = set(request.form.getlist("genres"))
    selected_moods = set(request.form.getlist("moods"))
    selected_eras = set(request.form.getlist("eras"))
    selected_artists = set(request.form.getlist("artists"))

    try:
        song_count = int(request.form.get("song_count", 20))
    except ValueError:
        song_count = 20

    song_count = max(1, min(song_count, 50))

    connection = get_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        # Convert selected IDs into names.
        # These queries are parameterized; user input is not
        # directly inserted into SQL strings.
        def selected_names(table, id_column, name_column, ids):
            if not ids:
                return set()

            placeholders = ", ".join(["%s"] * len(ids))
            cursor.execute(
                f"SELECT {name_column} FROM {table} "
                f"WHERE {id_column} IN ({placeholders})",
                tuple(ids)
            )
            return {row[name_column] for row in cursor.fetchall()}

        genres = selected_names(
            "Genre_table", "Genre_Id", "Genre_Name",
            selected_genres
        )
        moods = selected_names(
            "Mood_table", "Mood_Id", "Mood_Name",
            selected_moods
        )
        eras = selected_names(
            "Era_table", "Era_Id", "Era_Name",
            selected_eras
        )
        artists = selected_names(
            "Artist_table", "Artist_Id", "Artist_Name",
            selected_artists
        )

        # Load the complete dataset.
        songs = load_playlist_dataset(cursor)

    finally:
        cursor.close()
        connection.close()

    # Score every song against the user's preferences.
    recommendations = []

    for song in songs:
        score = 0
        reasons = []

        genre_matches = song["genres"] & genres
        mood_matches = song["moods"] & moods
        artist_matches = song["artists"] & artists
        era_matches = song["era"] in eras

        if genre_matches:
            genre_points = 35 * (
                len(genre_matches) / len(song["genres"])
            )
            score += genre_points
            
            if genre_matches:
                reasons.append(
                    "Genre: " + ", ".join(sorted(genre_matches))
                )

        if mood_matches:
            mood_points = 35 * (
                len(mood_matches) / len(song["moods"])
            )
            score += mood_points
            
            if mood_matches:
                reasons.append(
                    "Mood: " + ", ".join(sorted(mood_matches))
                )

        if era_matches:
            score += 15
            reasons.append("Era: " + song["era"])

        if artist_matches:
            artist_points = 35 * (
                            len(artist_matches) / len(song["artists"])
                )
            score += artist_points
                        
        if artist_matches:
            reasons.append(
                "Genre: " + ", ".join(sorted(artist_matches))
            )

        # Require at least one actual preference match.
        if score > 0:
            recommendations.append({
                **song,
                "score": score,
                "reasons": reasons
            })

    # Highest scoring songs appear first.
    recommendations.sort(
        key=lambda song: (-song["score"], song["name"].lower())
    )

    # Create the final playlist with a maximum of 3 songs per artist.
    playlist = []
    artist_song_count = {}

    for song in recommendations:
        can_add = True

        for artist in song["artists"]:
            if artist_song_count.get(artist, 0) >= 3:
                can_add = False
                break

        if not can_add:
            continue

        playlist.append(song)

        for artist in song["artists"]:
            artist_song_count[artist] = (
                artist_song_count.get(artist, 0) + 1
            )

        if len(playlist) >= song_count:
            break

    return render_template(
        "results.html",
        playlist=playlist,
        total_matches=len(recommendations)
    )

if __name__ == "__main__":
    app.run(debug=True)