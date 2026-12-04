import os, sqlite3, hashlib, secrets
from functools import wraps
from datetime import datetime
from flask import (
    Flask, request, redirect,
    url_for, session, send_from_directory, flash, g, abort
)
from werkzeug.utils import secure_filename

# ================= НАСТРОЙКИ =================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "music.db")
UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads")
COVER_FOLDER = os.path.join(BASE_DIR, "static", "covers")
ALLOWED_AUDIO = {"mp3", "wav"}
ALLOWED_IMG = {"jpg", "jpeg", "png", "webp"}
MAX_CONTENT_LENGTH = 200 * 1024 * 1024

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(COVER_FOLDER, exist_ok=True)

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_CONTENT_LENGTH
app.secret_key = os.environ.get("SECRET_KEY", secrets.token_hex(32))
app.jinja_env.cache = None  # отключаем кэш

SUPERADMIN_LOGIN = "admin"
SUPERADMIN_PASSWORD = "!Q2w3e4rt5y6u7i8"
SUPERADMIN_NAME = "Зиннуров Искандер Фиданович"

# ================= БАЗА ДАННЫХ =================
def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def close_db(exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()

def hash_pw(password: str, salt: str = None) -> str:
    if salt is None:
        salt = secrets.token_hex(16)
    h = hashlib.sha256((salt + password).encode()).hexdigest()
    return f"{salt}${h}"

def check_pw(password: str, stored: str) -> bool:
    try:
        salt, _ = stored.split("$", 1)
    except ValueError:
        return False
    return hash_pw(password, salt) == stored

def init_db():
    db = sqlite3.connect(DB_PATH)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS users(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        login TEXT UNIQUE NOT NULL,
        display_name TEXT NOT NULL,
        password_hash TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'user',
        created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS albums(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        artist TEXT,
        cover TEXT,
        owner_id INTEGER NOT NULL,
        created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS tracks(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        filename TEXT NOT NULL,
        lyrics TEXT,
        album_id INTEGER,
        uploader_id INTEGER NOT NULL,
        created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS likes(
        user_id INTEGER NOT NULL,
        track_id INTEGER NOT NULL,
        is_like INTEGER NOT NULL, -- 1 = лайк, -1 = дизлайк
        PRIMARY KEY (user_id, track_id)
    );
    CREATE TABLE IF NOT EXISTS playlists(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        user_id INTEGER NOT NULL,
        created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS playlist_tracks(
        playlist_id INTEGER NOT NULL,
        track_id INTEGER NOT NULL,
        PRIMARY KEY (playlist_id, track_id)
    );
    """)
    cur = db.execute("SELECT id FROM users WHERE role='superadmin'")
    if not cur.fetchone():
        db.execute(
            "INSERT INTO users(login, display_name, password_hash, role, created_at) VALUES(?,?,?,?,?)",
            (SUPERADMIN_LOGIN, SUPERADMIN_NAME, hash_pw(SUPERADMIN_PASSWORD), "superadmin", datetime.utcnow().isoformat())
        )
    db.commit()
    db.close()

init_db()

# ================= ХЕЛПЕРЫ =================
def login_required(f):
    @wraps(f)
    def w(*a, **k):
        if not session.get("user_id"):
            flash("Сначала войдите.", "error")
            return redirect(url_for("login"))
        return f(*a, **k)
    return w

def admin_required(f):
    @wraps(f)
    def w(*a, **k):
        if session.get("role") not in ("superadmin", "admin"):
            flash("Доступ только для администратора.", "error")
            return redirect(url_for("index"))
        return f(*a, **k)
    return w

def superadmin_required(f):
    @wraps(f)
    def w(*a, **k):
        if session.get("role") != "superadmin":
            flash("Только главный администратор может это делать.", "error")
            return redirect(url_for("index"))
        return f(*a, **k)
    return w

def current_user():
    if not session.get("user_id"):
        return None
    return get_db().execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()

# ================= ШАБЛОНЫ =================
BASE_TMPL = """
<!doctype html>
<html lang="ru">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>MuzON</title>
  <style>
    :root{--bg:#0b0b0f;--panel:#16161d;--panel2:#1f1f29;--text:#f2f2f5;--muted:#9a9aa8;--accent:#ffdb4d;--danger:#e04545;--player-h:80px;}
    *{box-sizing:border-box}
    body{margin:0;font-family:'Segoe UI',Arial,sans-serif;background:var(--bg);color:var(--text);min-height:100vh;padding-bottom:var(--player-h);transition: background 0.5s ease;}
    /* ГРАДИЕНТ */
    body.gradient-mode {
      background: linear-gradient(135deg, #1a0b2e 0%, #16222a 50%, #2b1055 100%) !important;
      background-size: 400% 400%;
      animation: gradientBG 15s ease infinite;
    }
    @keyframes gradientBG {
      0% { background-position: 0% 50%; }
      50% { background-position: 100% 50%; }
      100% { background-position: 0% 50%; }
    }
    a{color:inherit;text-decoration:none}
    .wrap{max-width:1100px;margin:0 auto;padding:18px}
    header.top{display:flex;align-items:center;justify-content:space-between;padding:14px 22px;background:rgba(22,22,29,.85);backdrop-filter:blur(10px);position:sticky;top:0;z-index:50;border-bottom:1px solid #ffffff10;gap:10px;flex-wrap:wrap}
    .logo{font-size:20px;font-weight:800;letter-spacing:.5px}
    .logo span{color:var(--accent)}
    nav.menu{display:flex;gap:12px;align-items:center;flex-wrap:wrap;flex:1}
    nav.menu a{padding:8px 12px;border-radius:10px;font-size:14px;color:var(--muted);transition:.2s}
    nav.menu a:hover{background:#ffffff10;color:var(--text)}
    .btn{display:inline-block;padding:9px 16px;border-radius:10px;border:0;cursor:pointer;background:var(--accent);color:#111;font-weight:700;font-size:14px;transition:.2s}
    .btn:hover{filter:brightness(1.08)}
    .btn.ghost{background:#ffffff12;color:var(--text)}
    .btn.danger{background:var(--danger);color:#fff}
    .btn.sm{padding:6px 10px;font-size:13px}
    h1,h2{margin:0 0 14px} h1{font-size:28px} h2{font-size:20px}
    .grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:18px}
    .card{background:var(--panel);border-radius:14px;padding:12px;transition:.25s;border:1px solid #ffffff08;display:flex;flex-direction:column;gap:8px;cursor:pointer}
    .card:hover{background:var(--panel2);transform:translateY(-3px);border-color:#ffffff18}
    .cover{width:100%;aspect-ratio:1/1;border-radius:10px;object-fit:cover;background:#2a2a38}
    .card .t{font-weight:700;font-size:15px;line-height:1.25;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
    .card .s{font-size:13px;color:var(--muted)}
    .track{display:flex;align-items:center;gap:14px;background:var(--panel);padding:10px 14px;border-radius:12px;margin-bottom:8px;border:1px solid #ffffff08;cursor:pointer;transition:.15s}
    .track:hover{background:var(--panel2)}
    .track.playing{background:#2a2418;border-color:var(--accent)}
    .track .idx{color:var(--muted);width:22px;text-align:right;font-size:14px}
    .track .info{flex:1;min-width:120px}
    .track .info .t{font-weight:600;font-size:15px}
    .track .info .s{font-size:12px;color:var(--muted)}
    .track .play-btn{background:var(--accent);color:#111;border:0;width:36px;height:36px;border-radius:50%;cursor:pointer;font-size:16px;display:flex;align-items:center;justify-content:center;transition:.2s;flex-shrink:0}
    .track .play-btn:hover{transform:scale(1.1)}
    
    /* Кнопки действий у трека */
    .track-actions {display:flex; gap:6px; align-items:center;}
    .track-actions button {background:#ffffff10; border:0; color:var(--text); cursor:pointer; padding:6px; border-radius:8px; font-size:14px; transition:.2s;}
    .track-actions button:hover {background:#ffffff22;}
    .track-actions button.active-like {color:var(--accent); background:#ffdb4d22;}
    .track-actions button.active-dislike {color:var(--danger); background:#e0454522;}
    
    .panel{background:var(--panel);border-radius:14px;padding:20px;border:1px solid #ffffff08;margin-bottom:18px}
    label{font-size:13px;color:var(--muted);display:block;margin:10px 0 4px}
    input[type=text],input[type=password],input[type=file],input[type=search],select,textarea{width:100%;padding:10px 12px;border-radius:10px;border:1px solid #ffffff14;background:#0e0e15;color:var(--text);font-size:14px;font-family:inherit;}
    select{cursor:pointer}
    .msg{padding:10px 14px;border-radius:10px;margin:10px 0;font-size:14px}
    .error{background:#3a1414;color:#ffb3b3;border:1px solid #a33}
    .success{background:#123a1c;color:#b3ffc2;border:1px solid #2a7a3e}
    .auth{max-width:400px;margin:60px auto}
    .auth h1{text-align:center;margin-bottom:20px}
    .row{display:flex;gap:12px;flex-wrap:wrap}
    .row>*{flex:1;min-width:220px}
    .muted{color:var(--muted);font-size:13px}
    .badge{padding:2px 8px;border-radius:20px;font-size:11px;font-weight:700;background:#ffffff14;color:var(--text)}
    .badge.super{background:#8a5cff33;color:#c4aaff}
    .badge.admin{background:#ffdb4d33;color:#ffe68a}
    .empty{text-align:center;color:var(--muted);padding:40px 0}
    .album-head{display:flex;gap:22px;margin-bottom:24px;flex-wrap:wrap}
    .album-head img{width:220px;height:220px;border-radius:16px;object-fit:cover;background:#2a2a38}
    .album-head .meta{flex:1;min-width:220px}
    .album-head .meta h1{font-size:34px}
    table{width:100%;border-collapse:collapse;font-size:14px}
    th,td{padding:10px;text-align:left;border-bottom:1px solid #ffffff10}
    th{color:var(--muted);font-weight:600;font-size:12px;text-transform:uppercase}

    /* ===== ПЛЕЕР ===== */
    .player{
      position:fixed;left:0;right:0;bottom:0;height:var(--player-h);
      background:rgba(22,22,29,.97);backdrop-filter:blur(12px);
      border-top:1px solid #ffffff18;display:flex;align-items:center;
      gap:16px;padding:0 22px;z-index:100;color:var(--text);
    }
    .player .now{display:flex;align-items:center;gap:12px;min-width:180px;max-width:260px;flex:1}
    .player .now img{width:52px;height:52px;border-radius:8px;object-fit:cover;background:#2a2a38}
    .player .now .info{overflow:hidden}
    .player .now .t{font-weight:700;font-size:14px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
    .player .now .s{font-size:12px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
    .player .main{flex:2;display:flex;flex-direction:column;align-items:center;gap:6px;min-width:200px}
    .player .controls{display:flex;gap:8px;align-items:center}
    .player .controls button{background:none;border:0;color:var(--text);cursor:pointer;font-size:18px;padding:4px 8px;border-radius:8px;transition:.15s}
    .player .controls button:hover{background:#ffffff14}
    .player .controls .playbig{background:var(--accent);color:#111;width:40px;height:40px;border-radius:50%;font-size:16px;font-weight:700;display:flex;align-items:center;justify-content:center}
    .player .controls .playbig:hover{filter:brightness(1.1);background:var(--accent)}
    .player .progress{display:flex;align-items:center;gap:8px;width:100%}
    .player .progress span{font-size:12px;color:var(--muted);min-width:34px;text-align:center}
    .player input[type=range]{-webkit-appearance:none;appearance:none;background:#ffffff20;height:4px;border-radius:2px;flex:1;outline:none;cursor:pointer}
    .player input[type=range]::-webkit-slider-thumb{-webkit-appearance:none;width:12px;height:12px;border-radius:50%;background:var(--accent);cursor:pointer}
    .player input[type=range]::-moz-range-thumb{width:12px;height:12px;border-radius:50%;background:var(--accent);border:0;cursor:pointer}
    .player .right{display:flex;align-items:center;gap:10px;min-width:140px;justify-content:flex-end}
    .player .right .vol{width:90px}
    .player .hint{font-size:11px;color:var(--muted);text-align:center}

    /* Модальное окно для текста */
    .modal {display:none; position:fixed; top:0; left:0; right:0; bottom:0; background:rgba(0,0,0,0.8); z-index:200; align-items:center; justify-content:center; padding:20px;}
    .modal-content {background:var(--panel); padding:30px; border-radius:16px; max-width:600px; width:100%; max-height:80vh; overflow-y:auto; position:relative; border:1px solid #ffffff20;}
    .modal-content h2 {margin-top:0;}
    .modal-close {position:absolute; top:15px; right:20px; font-size:24px; cursor:pointer; color:var(--muted);}
    .modal-close:hover {color:var(--text);}
    .lyrics-text {white-space:pre-wrap; font-family:inherit; line-height:1.6; color:#e0e0e0;}

    /* поиск */
    .search-bar{display:flex;gap:8px;margin-bottom:18px}
    .search-bar input{flex:1}
    @media(max-width:760px){
      .player .now{display:none}
      .player .main{flex:1;min-width:0}
      .player .right .vol{display:none}
      .player .hint{display:none}
    }
    @media(max-width:600px){h1{font-size:22px}.album-head img{width:150px;height:150px}.player{padding:0 10px;gap:8px}}
  </style>
</head>
<body>
  <header class="top">
    <a href="/" class="logo">🎵 <span>Muz</span>ON</a>
    <nav class="menu">
      <a href="/">Главная</a>
      <a href="/albums">Альбомы</a>
      {% if me %}<a href="/playlists">Мои плейлисты</a>{% endif %}
      
      {% if me %}
        {% if me.role in ('superadmin','admin') %}<a href="/admin">Админка</a>{% endif %}
        {% if me.role == 'superadmin' %}<a href="/users">Пользователи</a>{% endif %}
        <a href="/profile">{{ me.display_name }}
          {% if me.role=='superadmin' %}<span class="badge super">главный</span>
          {% elif me.role=='admin' %}<span class="badge admin">админ</span>{% endif %}
        </a>
        <a href="/logout" class="btn ghost sm">Выйти</a>
      {% else %}
        <a href="/login" class="btn sm">Войти</a>
        <a href="/register" class="btn ghost sm">Регистрация</a>
      {% endif %}
      <form method="get" action="/search" style="display:flex;gap:6px;flex:1;max-width:340px;margin-left:auto">
        <input type="search" name="q" placeholder="Поиск..." value="{{ request.args.get('q','') }}" style="padding:8px 12px">
        <button class="btn sm" type="submit">🔍</button>
      </form>
      <button class="btn ghost sm" onclick="toggleGradient()" title="Включить градиент">🌈</button>
    </nav>
  </header>
  <div class="wrap">
    {% with msgs = get_flashed_messages(with_categories=true) %}
      {% for cat,m in msgs %}<div class="msg {{cat}}">{{m}}</div>{% endfor %}
    {% endwith %}
    {content}
  </div>

  <!-- ===== МОДАЛКА ТЕКСТА ===== -->
  <div class="modal" id="lyricsModal">
    <div class="modal-content">
      <span class="modal-close" onclick="closeLyrics()">✕</span>
      <h2 id="lyrics-title">Текст песни</h2>
      <div class="lyrics-text" id="lyrics-body"></div>
    </div>
  </div>

  <!-- ===== ПЛЕЕР ===== -->
  <div class="player" id="player">
    <div class="now">
      <img id="pl-cover" src="" alt="" style="display:none">
      <div class="info">
        <div class="t" id="pl-title">Ничего не играет</div>
        <div class="s" id="pl-sub">Выберите трек</div>
      </div>
    </div>
    <div class="main">
      <div class="controls">
        <button id="pl-prev" title="Предыдущий">⏮</button>
        <button class="playbig" id="pl-toggle" title="Играть/пауза">▶</button>
        <button id="pl-next" title="Следующий">⏭</button>
      </div>
      <div class="progress">
        <span id="pl-cur">0:00</span>
        <input type="range" id="pl-seek" min="0" max="100" value="0" step="0.1">
        <span id="pl-dur">0:00</span>
      </div>
    </div>
    <div class="right">
      <span class="hint">Громкость</span>
      <input type="range" class="vol" id="pl-vol" min="0" max="1" step="0.01" value="0.8">
    </div>
  </div>

  <audio id="audio"></audio>

  <script>
  // Градиент
  function toggleGradient() {
    document.body.classList.toggle('gradient-mode');
    localStorage.setItem('gradient', document.body.classList.contains('gradient-mode') ? '1' : '0');
  }
  if (localStorage.getItem('gradient') === '1') {
    document.body.classList.add('gradient-mode');
  }

  // Текст песни
  function showLyrics(title, text) {
    if (!text) { alert('Текст для этой песни не добавлен.'); return; }
    document.getElementById('lyrics-title').textContent = title;
    document.getElementById('lyrics-body').textContent = text;
    document.getElementById('lyricsModal').style.display = 'flex';
  }
  function closeLyrics() {
    document.getElementById('lyricsModal').style.display = 'none';
  }

  // Плеер
  (function(){
    const audio = document.getElementById('audio');
    const plTitle = document.getElementById('pl-title');
    const plSub = document.getElementById('pl-sub');
    const plCover = document.getElementById('pl-cover');
    const seek = document.getElementById('pl-seek');
    const cur = document.getElementById('pl-cur');
    const dur = document.getElementById('pl-dur');
    const toggle = document.getElementById('pl-toggle');
    const vol = document.getElementById('pl-vol');
    const prevBtn = document.getElementById('pl-prev');
    const nextBtn = document.getElementById('pl-next');

    let queue = [];      
    let idx = -1;
    let dragging = false;

    function fmt(t){
      if (!isFinite(t) || t < 0) return '0:00';
      const m = Math.floor(t/60), s = Math.floor(t%60);
      return m + ':' + (s<10?'0':'') + s;
    }

    function loadTrack(i, autoplay=true){
      if (i < 0 || i >= queue.length) return;
      idx = i;
      const tr = queue[i];
      audio.src = tr.src;
      plTitle.textContent = tr.title;
      plSub.textContent = tr.sub || '';
      if (tr.cover){ plCover.src = tr.cover; plCover.style.display=''; }
      else { plCover.style.display='none'; }
      document.querySelectorAll('.track').forEach(el => el.classList.remove('playing'));
      const el = document.querySelector('.track[data-track-id="'+tr.id+'"]');
      if (el) el.classList.add('playing');
      if (autoplay) audio.play().catch(()=>{});
      updateToggle();
    }

    function updateToggle(){
      toggle.textContent = audio.paused ? '▶' : '⏸';
    }

    window.playTrack = function(btn){
      const trackEl = btn.closest('.track');
      const all = Array.from(document.querySelectorAll('.track'));
      queue = all.map(el => ({
        id: el.dataset.trackId,
        title: el.dataset.title || 'Трек',
        sub: el.dataset.sub || '',
        src: el.dataset.src,
        cover: el.dataset.cover || ''
      }));
      const i = all.indexOf(trackEl);
      loadTrack(i, true);
    };

    toggle.onclick = () => { if (!audio.src) return; if (audio.paused) audio.play(); else audio.pause(); };
    audio.onplay = updateToggle;
    audio.onpause = updateToggle;
    audio.ontimeupdate = () => {
      if (dragging) return;
      const d = audio.duration || 0;
      cur.textContent = fmt(audio.currentTime);
      dur.textContent = fmt(d);
      seek.value = d ? (audio.currentTime / d) * 100 : 0;
    };
    audio.onloadedmetadata = () => { dur.textContent = fmt(audio.duration || 0); };

    seek.addEventListener('input', () => { dragging = true; });
    seek.addEventListener('change', () => {
      dragging = false;
      if (!audio.duration) return;
      audio.currentTime = (parseFloat(seek.value)/100) * audio.duration;
    });

    vol.addEventListener('input', () => { audio.volume = parseFloat(vol.value); });
    audio.volume = parseFloat(vol.value);

    prevBtn.onclick = () => {
      if (!queue.length) return;
      if (audio.currentTime > 3){ audio.currentTime = 0; return; }
      loadTrack((idx - 1 + queue.length) % queue.length, true);
    };
    nextBtn.onclick = () => {
      if (!queue.length) return;
      loadTrack((idx + 1) % queue.length, true);
    };
    audio.onended = () => nextBtn.click();
  })();
  </script>
</body>
</html>
"""

def render_page(content_html, **ctx):
    full = BASE_TMPL.replace("{content}", content_html)
    ctx['me'] = current_user()
    return app.jinja_env.from_string(full).render(**ctx)


def track_html(t, cover_url, sub_text, user_id):
    db = get_db()
    like_type = 0
    if user_id:
        row = db.execute("SELECT is_like FROM likes WHERE user_id=? AND track_id=?", (user_id, t['id'])).fetchone()
        if row: like_type = row['is_like']
    
    like_class = "active-like" if like_type == 1 else ""
    dislike_class = "active-dislike" if like_type == -1 else ""
    
    lyrics_json = (t['lyrics'] or "").replace('\n', '\\n').replace('"', '\\"').replace("'", "\\'")
    title_esc = t['title'].replace('"', '&quot;')
    sub_esc = (sub_text or "").replace('"', '&quot;')
    
    data = (
        f'data-track-id="{t["id"]}" '
        f'data-src="/static/uploads/{t["filename"]}" '
        f'data-title="{title_esc}" '
        f'data-sub="{sub_esc}" '
        f'data-cover="{cover_url}"'
    )
    cover_img = f'<img src="{cover_url}" style="width:40px;height:40px;border-radius:8px;object-fit:cover;background:#2a2a38" alt="">' if cover_url else ''
    
    # Кнопки плейлиста
    playlists_btn = ""
    if user_id:
        playlists_btn = f'<button onclick="event.stopPropagation(); addToPlaylist({t["id"]})" title="В плейлист">➕</button>'

    return f"""
    <div class="track" {data}>
      <button class="play-btn" onclick="event.stopPropagation(); playTrack(this)">▶</button>
      {cover_img}
      <div class="info">
        <div class="t">{t['title']}</div>
        <div class="s">{sub_text or ''}</div>
      </div>
      <div class="track-actions">
        <button class="{like_class}" onclick="event.stopPropagation(); rateTrack({t['id']}, 1, this)" title="Нравится">👍</button>
        <button class="{dislike_class}" onclick="event.stopPropagation(); rateTrack({t['id']}, -1, this)" title="Не нравится">👎</button>
        <button onclick="event.stopPropagation(); showLyrics('{title_esc}', '{lyrics_json}')" title="Текст песни">📝</button>
        {playlists_btn}
      </div>
    </div>
    """


# ================= МАРШРУТЫ =================
@app.route("/")
def index():
    db = get_db()
    albums = db.execute("""
        SELECT a.*, u.display_name AS owner_name,
               (SELECT COUNT(*) FROM tracks t WHERE t.album_id=a.id) AS cnt
        FROM albums a JOIN users u ON u.id=a.owner_id
        ORDER BY a.created_at DESC LIMIT 12
    """).fetchall()
    tracks = db.execute("""
        SELECT t.*, u.display_name AS uploader, a.title AS album_title, a.cover AS album_cover
        FROM tracks t JOIN users u ON u.id=t.uploader_id
        LEFT JOIN albums a ON a.id=t.album_id
        ORDER BY t.created_at DESC LIMIT 30
    """).fetchall()

    album_cards = ""
    for a in albums:
        cover = f"/static/covers/{a['cover']}" if a['cover'] else ""
        album_cards += f"""
        <a class="card" href="/album/{a['id']}">
          <img class="cover" src="{cover}" style="background:#2a2a38" alt="">
          <div class="t">{a['title']}</div>
          <div class="s">{a['artist'] or a['owner_name']} · {a['cnt']} трек(ов)</div>
        </a>"""

    trs = ""
    uid = session.get('user_id')
    for t in tracks:
        cover_url = f"/static/covers/{t['album_cover']}" if t['album_cover'] else ""
        sub = f"{t['album_title'] or '—'} · {t['uploader']}"
        trs += track_html(t, cover_url, sub, uid)

    content = f"""
    <h1>Добро пожаловать 🎧</h1>
    <h2>Альбомы</h2>
    {'<div class="grid">'+album_cards+'</div>' if album_cards else '<div class="empty">Пока нет альбомов</div>'}
    <h2 style="margin-top:30px">Последние треки</h2>
    {trs if trs else '<div class="empty">Пока нет треков</div>'}
    """
    return render_page(content)


@app.route("/rate/<int:tid>", methods=["POST"])
@login_required
def rate_track(tid):
    val = request.json.get('val') # 1, -1, или 0 (снять)
    db = get_db()
    uid = session['user_id']
    if val == 0:
        db.execute("DELETE FROM likes WHERE user_id=? AND track_id=?", (uid, tid))
    else:
        db.execute("INSERT OR REPLACE INTO likes(user_id, track_id, is_like) VALUES(?,?,?)", (uid, tid, val))
    db.commit()
    return {"status": "ok"}

@app.route("/add_to_playlist/<int:tid>", methods=["POST"])
@login_required
def add_to_playlist(tid):
    pid = request.json.get('pid')
    db = get_db()
    try:
        db.execute("INSERT INTO playlist_tracks(playlist_id, track_id) VALUES(?, ?)", (pid, tid))
        db.commit()
        return {"status": "ok"}
    except sqlite3.IntegrityError:
        return {"status": "error", "msg": "Уже есть в плейлисте"}

@app.route("/playlists")
@login_required
def playlists():
    db = get_db()
    rows = db.execute("SELECT * FROM playlists WHERE user_id=? ORDER BY id DESC", (session['user_id'],)).fetchall()
    cards = ""
    for p in rows:
        cards += f"""
        <a class="card" href="/playlist/{p['id']}">
          <div style="width:100%;aspect-ratio:1/1;background:#333;border-radius:10px;display:flex;align-items:center;justify-content:center;font-size:40px">🎵</div>
          <div class="t">{p['title']}</div>
        </a>"""
    
    content = f"""
    <h1>Мои плейлисты</h1>
    <div class="panel">
      <h2>Создать плейлист</h2>
      <form method="post" action="/create_playlist" class="row">
        <input type="text" name="title" placeholder="Название плейлиста" required>
        <button class="btn" type="submit">Создать</button>
      </form>
    </div>
    {'<div class="grid">'+cards+'</div>' if cards else '<div class="empty">У вас пока нет плейлистов</div>'}
    """
    return render_page(content)

@app.route("/create_playlist", methods=["POST"])
@login_required
def create_playlist():
    title = request.form.get("title", "").strip()
    if title:
        db = get_db()
        db.execute("INSERT INTO playlists(title, user_id, created_at) VALUES(?,?,?)", (title, session['user_id'], datetime.utcnow().isoformat()))
        db.commit()
    return redirect(url_for('playlists'))

@app.route("/playlist/<int:pid>")
@login_required
def playlist_view(pid):
    db = get_db()
    p = db.execute("SELECT * FROM playlists WHERE id=? AND user_id=?", (pid, session['user_id'])).fetchone()
    if not p: abort(404)
    
    tracks = db.execute("""
        SELECT t.*, u.display_name AS uploader, a.title AS album_title, a.cover AS album_cover
        FROM tracks t 
        JOIN playlist_tracks pt ON t.id = pt.track_id
        JOIN users u ON u.id=t.uploader_id
        LEFT JOIN albums a ON a.id=t.album_id
        WHERE pt.playlist_id=?
        ORDER BY pt.rowid DESC
    """, (pid,)).fetchall()
    
    trs = ""
    uid = session.get('user_id')
    for t in tracks:
        cover_url = f"/static/covers/{t['album_cover']}" if t['album_cover'] else ""
        sub = f"{t['album_title'] or '—'} · {t['uploader']}"
        trs += track_html(t, cover_url, sub, uid)
        
    content = f"""
    <div class="album-head">
      <div style="width:220px;height:220px;border-radius:16px;background:#333;display:flex;align-items:center;justify-content:center;font-size:60px">🎵</div>
      <div class="meta">
        <div class="muted">Плейлист</div>
        <h1>{p['title']}</h1>
        <div class="muted">{len(tracks)} трек(ов)</div>
      </div>
    </div>
    {trs if trs else '<div class="empty">В плейлисте пока нет треков</div>'}
    """
    return render_page(content)


@app.route("/search")
def search():
    q = request.args.get("q", "").strip()
    albums = []
    tracks = []
    if q:
        db = get_db()
        like = f"%{q}%"
        albums = db.execute("""
            SELECT a.*, u.display_name AS owner_name,
                   (SELECT COUNT(*) FROM tracks t WHERE t.album_id=a.id) AS cnt
            FROM albums a JOIN users u ON u.id=a.owner_id
            WHERE a.title LIKE ? OR a.artist LIKE ? OR u.display_name LIKE ?
            ORDER BY a.created_at DESC
        """, (like, like, like)).fetchall()
        tracks = db.execute("""
            SELECT t.*, u.display_name AS uploader, a.title AS album_title, a.cover AS album_cover
            FROM tracks t JOIN users u ON u.id=t.uploader_id
            LEFT JOIN albums a ON a.id=t.album_id
            WHERE t.title LIKE ? OR u.display_name LIKE ? OR a.title LIKE ?
            ORDER BY t.created_at DESC
        """, (like, like, like)).fetchall()

    album_cards = ""
    for a in albums:
        cover = f"/static/covers/{a['cover']}" if a['cover'] else ""
        album_cards += f"""
        <a class="card" href="/album/{a['id']}">
          <img class="cover" src="{cover}" style="background:#2a2a38">
          <div class="t">{a['title']}</div>
          <div class="s">{a['artist'] or a['owner_name']} · {a['cnt']} трек(ов)</div>
        </a>"""

    trs = ""
    uid = session.get('user_id')
    for t in tracks:
        cover_url = f"/static/covers/{t['album_cover']}" if t['album_cover'] else ""
        sub = f"{t['album_title'] or '—'} · {t['uploader']}"
        trs += track_html(t, cover_url, sub, uid)

    if not q:
        content = '<h1>Поиск</h1><div class="empty">Введите запрос в строку поиска сверху.</div>'
    elif not albums and not tracks:
        content = f'<h1>Поиск: «{q}»</h1><div class="empty">Ничего не найдено.</div>'
    else:
        content = f"""
        <h1>Поиск: «{q}»</h1>
        {'<h2>Альбомы</h2><div class="grid">'+album_cards+'</div>' if album_cards else ''}
        {('<h2 style="margin-top:24px">Треки</h2>' + trs) if trs else ''}
        """
    return render_page(content)


# ================= АЛЬБОМЫ И АДМИНКА =================
@app.route("/album/<int:album_id>", methods=["GET", "POST"])
def album_view(album_id):
    db = get_db()
    a = db.execute("SELECT a.*, u.display_name AS owner_name FROM albums a JOIN users u ON u.id=a.owner_id WHERE a.id=?", (album_id,)).fetchone()
    if not a: abort(404)

    if request.method == "POST" and session.get("role") in ("superadmin", "admin"):
        title = request.form.get("title", "").strip()
        lyrics = request.form.get("lyrics", "").strip()
        f = request.files.get("file")
        if f and f.filename and title:
            ext = f.filename.rsplit(".", 1)[-1].lower()
            if ext in ALLOWED_AUDIO:
                fname = secure_filename(f"{secrets.token_hex(8)}.{ext}")
                f.save(os.path.join(UPLOAD_FOLDER, fname))
                db.execute("INSERT INTO tracks(title,filename,lyrics,album_id,uploader_id,created_at) VALUES(?,?,?,?,?,?)",
                           (title, fname, lyrics, album_id, session["user_id"], datetime.utcnow().isoformat()))
                db.commit()
                flash("Трек добавлен в альбом.", "success")
                return redirect(url_for("album_view", album_id=album_id))
            else:
                flash("Только mp3/wav.", "error")
        else:
            flash("Укажите название и файл.", "error")

    tracks = db.execute("SELECT t.*, u.display_name AS uploader FROM tracks t JOIN users u ON u.id=t.uploader_id WHERE t.album_id=? ORDER BY t.id", (album_id,)).fetchall()
    cover = f"/static/covers/{a['cover']}" if a['cover'] else ""
    trs = ""
    uid = session.get('user_id')
    for t in tracks:
        trs += track_html(t, cover, t['uploader'], uid)
        
    admin_form = ""
    if session.get("role") in ("superadmin", "admin"):
        admin_form = f"""
        <div class="panel" style="margin-top:20px">
          <h2>Добавить трек в этот альбом</h2>
          <form method="post" enctype="multipart/form-data">
            <label>Название</label><input type="text" name="title" required>
            <label>Текст песни (необязательно)</label>
            <textarea name="lyrics" rows="3" placeholder="Введите текст..."></textarea>
            <label>Файл mp3/wav</label>
            <input type="file" name="file" accept=".mp3,.wav" required>
            <button class="btn" style="margin-top:12px">Загрузить</button>
          </form>
        </div>
        """

    content = f"""
    <div class="album-head">
      <img src="{cover}" style="background:#2a2a38">
      <div class="meta">
        <div class="muted">Альбом</div>
        <h1>{a['title']}</h1>
        <div class="muted">{a['artist'] or a['owner_name']} · {len(tracks)} трек(ов)</div>
      </div>
    </div>
    {trs if trs else '<div class="empty">В альбоме пока нет треков</div>'}
    {admin_form}
    """
    return render_page(content)

@app.route("/admin", methods=["GET", "POST"])
@admin_required
def admin():
    db = get_db()
    if request.method == "POST":
        action = request.form.get("action")
        if action == "album":
            title = request.form.get("title", "").strip()
            artist = request.form.get("artist", "").strip()
            cover_file = request.files.get("cover")
            cover_name = None
            if cover_file and cover_file.filename:
                ext = cover_file.filename.rsplit(".", 1)[-1].lower()
                if ext in ALLOWED_IMG:
                    cover_name = secure_filename(f"{secrets.token_hex(8)}.{ext}")
                    cover_file.save(os.path.join(COVER_FOLDER, cover_name))
            if title:
                db.execute("INSERT INTO albums(title,artist,cover,owner_id,created_at) VALUES(?,?,?,?,?)",
                           (title, artist, cover_name, session["user_id"], datetime.utcnow().isoformat()))
                db.commit()
                flash("Альбом создан.", "success")
        return redirect(url_for("admin"))

    albums = db.execute("SELECT * FROM albums ORDER BY created_at DESC").fetchall()
    opts = "".join(f'<option value="{a["id"]}">{a["title"]}</option>' for a in albums)
    content = f"""
    <h1>Админка</h1>
    <div class="row">
      <div class="panel">
        <h2>Создать альбом</h2>
        <form method="post" enctype="multipart/form-data">
          <input type="hidden" name="action" value="album">
          <label>Название</label><input type="text" name="title" required>
          <label>Исполнитель</label><input type="text" name="artist">
          <label>Обложка (jpg/png/webp)</label>
          <input type="file" name="cover" accept=".jpg,.jpeg,.png,.webp">
          <button class="btn" style="margin-top:12px">Создать</button>
        </form>
      </div>
    </div>
    <h2 style="margin-top:24px">Все треки</h2>
    """
    
    tracks = db.execute("SELECT t.*, a.title AS album_title FROM tracks t LEFT JOIN albums a ON a.id=t.album_id ORDER BY t.created_at DESC").fetchall()
    trs = ""
    for t in tracks:
        trs += f"""
        <div class="track" style="cursor:default">
          <div class="info"><div class="t">{t['title']}</div><div class="s">{t['album_title'] or '—'}</div></div>
          <form method="post" action="/delete_track/{t['id']}" onsubmit="return confirm('Удалить?')">
            <button class="btn danger sm">✕</button>
          </form>
        </div>"""
    content += trs
    return render_page(content)

@app.route("/delete_track/<int:tid>", methods=["POST"])
@admin_required
def delete_track(tid):
    db = get_db()
    t = db.execute("SELECT * FROM tracks WHERE id=?", (tid,)).fetchone()
    if t:
        if session["role"] == "superadmin" or t["uploader_id"] == session["user_id"]:
            try: os.remove(os.path.join(UPLOAD_FOLDER, t["filename"]))
            except OSError: pass
            db.execute("DELETE FROM tracks WHERE id=?", (tid,))
            db.commit()
            flash("Трек удалён.", "success")
        else:
            flash("Нет прав.", "error")
    return redirect(request.referrer or url_for("admin"))


# ================= ЮЗЕРЫ И АВТОРИЗАЦИЯ =================
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        login = request.form.get("login", "").strip()
        name = request.form.get("name", "").strip()
        pw = request.form.get("password", "")
        pw2 = request.form.get("password2", "")
        if not login or not name or not pw:
            flash("Заполните все поля.", "error")
        elif pw != pw2:
            flash("Пароли не совпадают.", "error")
        elif len(pw) < 6:
            flash("Пароль минимум 6 символов.", "error")
        else:
            db = get_db()
            try:
                db.execute("INSERT INTO users(login,display_name,password_hash,role,created_at) VALUES(?,?,?,?,?)",
                    (login, name, hash_pw(pw), "user", datetime.utcnow().isoformat()))
                db.commit()
                flash("Регистрация успешна! Войдите.", "success")
                return redirect(url_for("login"))
            except sqlite3.IntegrityError:
                flash("Такой логин уже занят.", "error")
    content = """
    <div class="auth panel">
      <h1>Регистрация</h1>
      <form method="post">
        <label>Логин</label><input type="text" name="login" required>
        <label>Имя (видно другим)</label><input type="text" name="name" required>
        <label>Пароль</label><input type="password" name="password" required>
        <label>Повтор пароля</label><input type="password" name="password2" required>
        <button class="btn" style="width:100%;margin-top:16px">Создать аккаунт</button>
      </form>
      <p class="muted" style="text-align:center;margin-top:12px">Уже есть аккаунт? <a href="/login" style="color:var(--accent)">Войти</a></p>
    </div>
    """
    return render_page(content)

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        login_ = request.form.get("login", "").strip()
        pw = request.form.get("password", "")
        db = get_db()
        u = db.execute("SELECT * FROM users WHERE login=?", (login_,)).fetchone()
        if u and check_pw(pw, u["password_hash"]):
            session["user_id"] = u["id"]
            session["role"] = u["role"]
            flash(f"С возвращением, {u['display_name']}!", "success")
            return redirect(url_for("index"))
        flash("Неверный логин или пароль.", "error")
    content = """
    <div class="auth panel">
      <h1>Вход</h1>
      <form method="post">
        <label>Логин</label><input type="text" name="login" required autofocus>
        <label>Пароль</label><input type="password" name="password" required>
        <button class="btn" style="width:100%;margin-top:16px">Войти</button>
      </form>
      <p class="muted" style="text-align:center;margin-top:12px">Нет аккаунта? <a href="/register" style="color:var(--accent)">Регистрация</a></p>
    </div>
    """
    return render_page(content)

@app.route("/logout")
def logout():
    session.clear()
    flash("Вы вышли.", "success")
    return redirect(url_for("index"))

@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    db = get_db()
    u = current_user()
    if request.method == "POST":
        action = request.form.get("action")
        if action == "name":
            new_name = request.form.get("display_name", "").strip()
            if new_name:
                db.execute("UPDATE users SET display_name=? WHERE id=?", (new_name, u["id"]))
                db.commit()
                flash("Имя обновлено.", "success")
        elif action == "password":
            old = request.form.get("old", "")
            new = request.form.get("new", "")
            new2 = request.form.get("new2", "")
            if not check_pw(old, u["password_hash"]):
                flash("Старый пароль неверный.", "error")
            elif new != new2 or len(new) < 6:
                flash("Новый пароль не совпадает или короче 6 символов.", "error")
            else:
                db.execute("UPDATE users SET password_hash=? WHERE id=?", (hash_pw(new), u["id"]))
                db.commit()
                flash("Пароль изменён.", "success")
        return redirect(url_for("profile"))
    role_txt = {"superadmin":"Главный администратор","admin":"Администратор","user":"Слушатель"}[u["role"]]
    content = f"""
    <h1>Профиль</h1>
    <div class="panel">
      <div class="muted">Логин: <b style="color:var(--text)">{u['login']}</b> · Роль: <b style="color:var(--text)">{role_txt}</b></div>
    </div>
    <div class="row">
      <div class="panel">
        <h2>Сменить имя</h2>
        <form method="post">
          <input type="hidden" name="action" value="name">
          <label>Новое имя</label>
          <input type="text" name="display_name" value="{u['display_name']}" required>
          <button class="btn" style="margin-top:12px">Сохранить</button>
        </form>
      </div>
      <div class="panel">
        <h2>Сменить пароль</h2>
        <form method="post">
          <input type="hidden" name="action" value="password">
          <label>Старый пароль</label><input type="password" name="old" required>
          <label>Новый пароль</label><input type="password" name="new" required>
          <label>Повтор нового</label><input type="password" name="new2" required>
          <button class="btn" style="margin-top:12px">Изменить</button>
        </form>
      </div>
    </div>
    """
    return render_page(content)

@app.route("/users")
@superadmin_required
def users():
    db = get_db()
    rows = db.execute("SELECT * FROM users ORDER BY id").fetchall()
    trs = ""
    for u in rows:
        badge = ("super","главный") if u["role"]=="superadmin" else (("admin","админ") if u["role"]=="admin" else ("","слушатель"))
        actions = ""
        if u["role"] != "superadmin":
            if u["role"] == "user":
                actions = f"""<form method="post" action="/set_role/{u['id']}" style="display:inline">
                  <input type="hidden" name="role" value="admin">
                  <button class="btn sm">Назначить админом</button></form>"""
            else:
                actions = f"""<form method="post" action="/set_role/{u['id']}" style="display:inline">
                  <input type="hidden" name="role" value="user">
                  <button class="btn ghost sm">Снять админа</button></form>"""
        trs += f"""
        <tr>
          <td>{u['id']}</td>
          <td><b>{u['display_name']}</b><br><span class="muted">@{u['login']}</span></td>
          <td><span class="badge {badge[0]}">{badge[1]}</span></td>
          <td>{actions}</td>
        </tr>"""
    content = f"""
    <h1>Пользователи</h1>
    <div class="panel">
      <table>
        <tr><th>ID</th><th>Пользователь</th><th>Роль</th><th>Действия</th></tr>
        {trs}
      </table>
    </div>
    """
    return render_page(content)

@app.route("/set_role/<int:uid>", methods=["POST"])
@superadmin_required
def set_role(uid):
    role = request.form.get("role")
    if role not in ("admin", "user"): abort(400)
    db = get_db()
    target = db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if target and target["role"] != "superadmin":
        db.execute("UPDATE users SET role=? WHERE id=?", (role, uid))
        db.commit()
        flash("Роль обновлена.", "success")
    return redirect(url_for("users"))

@app.route("/static/uploads/<path:fn>")
def uploads(fn):
    return send_from_directory(UPLOAD_FOLDER, fn)

@app.route("/static/covers/<path:fn>")
def covers(fn):
    return send_from_directory(COVER_FOLDER, fn)

@app.errorhandler(404)
def nf(e):
    return render_page('<h1>404 — страница не найдена</h1><a class="btn" href="/">На главную</a>'), 404

if __name__ == "__main__":
    print("= - CatMusic.py:1040"*56)
    print("🎵 MuzON запущен! - CatMusic.py:1041")
    print("Открой:  http://127.0.0.1:5000 - CatMusic.py:1042")
    print(f"Главный админ: {SUPERADMIN_LOGIN} / {SUPERADMIN_PASSWORD} - CatMusic.py:1043")
    print("= - CatMusic.py:1044"*56)
    app.run(host="0.0.0.0", port=5000, debug=False)