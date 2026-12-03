"""نظام حجز ورش الهوايات — Hobby Workshops Booking System.

Subscribers search hobby workshops by field, date, price, place and rating, read the workshop and the
trainer's details and previous subscribers' ratings, book seats and follow the booking until the workshop
ends (pending → confirmed → completed, or cancelled). Trainers add their workshops (date, seats, price),
confirm bookings and record attendance. The admin approves trainers and workshops before they show,
manages users and bookings and sees the reports.
The whole backend is in this file: settings, database, helpers and routes.

    python app.py      # creates database.db on the first run and starts the site

The admin account is created automatically:  admin@gmail.com / 12345
"""
from flask import Flask, render_template, request, redirect, url_for, session, flash, abort, g
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, date, timedelta
from functools import wraps
import sqlite3
import secrets
import uuid
import os
import re

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, 'static', 'uploads')

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'hobby-workshops-change-this-secret-key')
app.config['MAX_CONTENT_LENGTH'] = 5 * 1024 * 1024      # workshop photos up to 5 MB
DATABASE = os.environ.get('DATABASE_PATH', os.path.join(BASE_DIR, 'database.db'))

SITE = {'name': 'نظام حجز ورش الهوايات', 'short_name': 'ورشتي', 'tagline': 'اتعلّم هواية جديدة مع مدرب معتمد'}

ADMIN_EMAIL = 'admin@gmail.com'
ADMIN_PASSWORD = '12345'
PASSWORD_MIN = 6
IMAGE_TYPES = {'png', 'jpg', 'jpeg', 'webp', 'gif'}
MAX_SEATS_PER_BOOKING = 5
CANCEL_HOURS = 24              # a subscriber can cancel up to 24 hours before the workshop
FIRST_BOOKING_DISCOUNT = 10    # % off the first booking (from the marketing strategy)
COMMISSION = 10                # % the platform takes from each booking (business model)

AREAS = ['مدينة نصر', 'مصر الجديدة', 'المعادي', 'الزمالك', 'وسط البلد', 'الدقي', 'المهندسين', 'التجمع الخامس',
         'الشيخ زايد', '6 أكتوبر', 'الإسكندرية', 'أونلاين']
LEVELS = {'beginner': 'مبتدئ', 'intermediate': 'متوسط', 'advanced': 'متقدم'}
AGES = {'adults': 'للكبار', 'kids': 'للأطفال', 'all': 'لكل الأعمار'}
STATUSES = {'pending': 'قيد الانتظار', 'confirmed': 'مؤكد', 'completed': 'مكتمل', 'cancelled': 'ملغي'}
REVIEW_STATUSES = {'pending': 'تحت المراجعة', 'approved': 'معتمد', 'suspended': 'موقوف'}
FIELD_ICONS = ['fa-palette', 'fa-hand-sparkles', 'fa-cut', 'fa-camera-retro', 'fa-birthday-cake', 'fa-gift',
               'fa-pen-nib', 'fa-guitar', 'fa-seedling', 'fa-hammer', 'fa-theater-masks', 'fa-book-open']
FIELD_COLORS = ['indigo', 'clay', 'berry', 'sky', 'marigold', 'sage']
SORTS = {'soon': 'الأقرب موعدًا', 'price': 'الأرخص', 'rating': 'الأعلى تقييمًا', 'new': 'الأحدث'}
ARABIC_MONTHS = ['يناير', 'فبراير', 'مارس', 'أبريل', 'مايو', 'يونيو', 'يوليو',
                 'أغسطس', 'سبتمبر', 'أكتوبر', 'نوفمبر', 'ديسمبر']
ARABIC_DAYS = ['الاثنين', 'الثلاثاء', 'الأربعاء', 'الخميس', 'الجمعة', 'السبت', 'الأحد']

# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------

SCHEMA = '''
-- One table for subscribers, trainers and the admin (role). Trainers have extra fields and need approval.
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    phone TEXT NOT NULL DEFAULT '',
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'member',        -- member / trainer / admin
    specialty TEXT,                              -- trainer only
    experience_years INTEGER,                    -- trainer only
    bio TEXT,
    trainer_status TEXT,                         -- pending / approved / suspended (trainer only)
    is_active INTEGER NOT NULL DEFAULT 1,        -- the admin can suspend any account
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS fields (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    icon TEXT NOT NULL DEFAULT 'fa-palette',
    color TEXT NOT NULL DEFAULT 'indigo',
    description TEXT,
    created_at TEXT NOT NULL
);

-- «الورشة»: title, field, date, time, place, seats and price. The admin approves it before it shows.
CREATE TABLE IF NOT EXISTS workshops (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    trainer_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    field_id INTEGER REFERENCES fields(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    level TEXT NOT NULL DEFAULT 'beginner',
    age_group TEXT NOT NULL DEFAULT 'adults',
    day TEXT NOT NULL,                           -- YYYY-MM-DD
    start_time TEXT NOT NULL,                    -- HH:MM
    hours INTEGER NOT NULL DEFAULT 2,
    area TEXT NOT NULL,
    address TEXT,
    seats INTEGER NOT NULL,
    price INTEGER NOT NULL,                      -- EGP per seat
    materials TEXT,                              -- «الأدوات والخامات», one per line
    materials_included INTEGER NOT NULL DEFAULT 1,
    image TEXT,
    status TEXT NOT NULL DEFAULT 'pending',      -- pending / approved / suspended
    review_note TEXT,
    created_at TEXT NOT NULL
);

-- «الحجز»: date, seats, cost, status and the subscriber's rating after the workshop.
CREATE TABLE IF NOT EXISTS bookings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    workshop_id INTEGER NOT NULL REFERENCES workshops(id) ON DELETE CASCADE,
    member_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    seats INTEGER NOT NULL,
    cost INTEGER NOT NULL,
    discount INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'pending',      -- pending / confirmed / completed / cancelled
    note TEXT,
    cancel_reason TEXT,
    attended INTEGER,                            -- 1 attended, 0 no-show, NULL not recorded yet
    rating INTEGER CHECK (rating BETWEEN 1 AND 5),
    review TEXT,
    rated_at TEXT,
    reminded INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    text TEXT NOT NULL,
    link TEXT,
    icon TEXT NOT NULL DEFAULT 'fa-bell',
    is_read INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
'''

# (name, icon, colour, description) — the «اختار هوايتك» quiz below points to these by name.
SAMPLE_FIELDS = [
    ('رسم وألوان', 'fa-palette', 'indigo', 'ألوان مائية وأكريليك واسكتش للمبتدئين والمحترفين.'),
    ('فخار وخزف', 'fa-hand-sparkles', 'clay', 'تشكيل الطين على العجلة وباليد والتلوين والحرق.'),
    ('خياطة وتطريز', 'fa-cut', 'berry', 'ماكينة الخياطة والباترون والتطريز اليدوي والكروشيه.'),
    ('تصوير', 'fa-camera-retro', 'sky', 'التصوير بالموبايل والكاميرا والإضاءة والتعديل.'),
    ('طبخ وحلويات', 'fa-birthday-cake', 'marigold', 'مخبوزات وحلويات وأكلات من مطابخ العالم.'),
    ('أشغال يدوية', 'fa-gift', 'sage', 'شموع وصابون وريزن ومكرميه وهدايا يدوية.'),
    ('خط عربي', 'fa-pen-nib', 'indigo', 'الرقعة والنسخ والثلث بالقلم والحبر.'),
    ('موسيقى', 'fa-guitar', 'clay', 'جيتار وعود وأساسيات النوتة والإيقاع.'),
]
QUIZ = [
    ('بتحب تشتغل بإيدك وتطلع حاجة ملموسة؟', ['فخار وخزف', 'أشغال يدوية', 'خياطة وتطريز'], ['تصوير', 'موسيقى']),
    ('بتدوّر على حاجة تهدّي أعصابك؟', ['رسم وألوان', 'خط عربي', 'فخار وخزف'], ['طبخ وحلويات', 'موسيقى']),
    ('بتحب الحاجات اللي بتتشارك مع الناس؟', ['طبخ وحلويات', 'تصوير', 'موسيقى'], ['خط عربي', 'رسم وألوان']),
    ('عايز مهارة ممكن تكسب منها بعدين؟', ['خياطة وتطريز', 'تصوير', 'أشغال يدوية'], ['خط عربي', 'موسيقى']),
]
SAMPLE_TRAINERS = [
    # name, email, phone, specialty, years, bio, status
    ('ليلى عادل', 'laila@hobby.com', '01001112233', 'رسم بالألوان المائية', 8, 'فنانة تشكيلية خريجة فنون جميلة، بتحب تعلّم المبتدئين من الصفر.', 'approved'),
    ('مصطفى الفخراني', 'mostafa@hobby.com', '01112223344', 'فخار وخزف', 12, 'عنده ورشة فخار في الفسطاط من 12 سنة.', 'approved'),
    ('هبة سعيد', 'heba@hobby.com', '01223334455', 'خياطة وتفصيل', 6, 'مصممة أزياء ومدربة خياطة للمبتدئين.', 'approved'),
    ('يوسف نبيل', 'youssef@hobby.com', '01534445566', 'تصوير فوتوغرافي', 9, 'مصور محترف، اشتغل مع مجلات ومعارض.', 'approved'),
    ('شيف مريم', 'mariam@hobby.com', '01045556677', 'حلويات ومخبوزات', 5, 'شيف حلويات وصاحبة مطبخ تعليمي.', 'pending'),
]
SAMPLE_MEMBERS = [
    ('نور محمد', 'nour@hobby.com', '01066667788'),
    ('عمر خالد', 'omar@hobby.com', '01177778899'),
    ('سارة أحمد', 'sara@hobby.com', '01288889900'),
]
# (trainer index, field index, title, description, level, age, day offset, time, hours, area, address, seats, price, materials, included)
SAMPLE_WORKSHOPS = [
    (0, 0, 'ألوان مائية للمبتدئين: مناظر طبيعية', 'هتتعلم أساسيات الألوان المائية: خلط الألوان، الطبقات، والسماء والميه، وهتخرج بلوحتين كاملتين.',
     'beginner', 'adults', 3, '18:00', 3, 'الزمالك', 'جاليري الفن، شارع البرازيل', 12, 350, 'ورق ألوان مائية 300 جرام\nطقم ألوان 12 لون\nفرش مقاس 4 و8 و12', 1),
    (0, 0, 'اسكتش وجوه بالرصاص', 'نسب الوجه، الظل والنور، وإزاي ترسم بورتريه من صورة.', 'intermediate', 'adults', 9, '17:00', 2, 'الزمالك',
     'جاليري الفن، شارع البرازيل', 10, 250, 'أقلام رصاص HB-6B\nكراسة اسكتش\nأستيكة عجين', 0),
    (1, 1, 'فخار على العجلة: أول مج ليك', 'هتجرب عجلة الفخار وتشكّل مج أو طبق، وهنحرقه ونلوّنه وتستلمه بعد أسبوع.', 'beginner', 'all', 5, '11:00', 3,
     'وسط البلد', 'مركز الحرف، مصر القديمة', 8, 450, 'طين\nعجلة فخار\nألوان جليز\nمريلة', 1),
    (1, 1, 'تشكيل يدوي للأطفال', 'ورشة ممتعة للأطفال من 7 لـ 12 سنة لتشكيل حيوانات وأشكال بالطين.', 'beginner', 'kids', 12, '10:00', 2, 'وسط البلد',
     'مركز الحرف، مصر القديمة', 10, 200, 'طين أطفال\nأدوات تشكيل\nألوان', 1),
    (2, 2, 'أساسيات ماكينة الخياطة', 'تشغيل الماكينة، أنواع الغرز، وتفصيل شنطة قماش بسيطة.', 'beginner', 'adults', 4, '16:00', 3, 'مدينة نصر',
     'ستوديو هبة، عباس العقاد', 6, 400, 'ماكينة خياطة\nقماش قطن\nخيوط ومقص', 1),
    (2, 2, 'تطريز يدوي: غرز أساسية', 'تسع غرز أساسية للتطريز وتطريز اسمك على طارة.', 'beginner', 'all', 15, '17:30', 2, 'مدينة نصر',
     'ستوديو هبة، عباس العقاد', 12, 220, 'طارة تطريز\nخيوط مولين\nإبر تطريز', 1),
    (3, 3, 'تصوير بالموبايل زي المحترفين', 'الإضاءة الطبيعية، التكوين، وضع البورتريه، وتعديل الصور على Lightroom Mobile.', 'beginner', 'adults', 6, '19:00', 2,
     'أونلاين', 'رابط الورشة بيوصلك بعد التأكيد', 25, 180, 'موبايل بكاميرا\nتطبيق Lightroom Mobile', 0),
    (3, 3, 'جولة تصوير شارع في وسط البلد', 'جولة عملية في شوارع وسط البلد مع شرح التكوين واصطياد اللحظة.', 'intermediate', 'adults', 10, '08:00', 4, 'وسط البلد',
     'نقطة التجمع: ميدان طلعت حرب', 10, 300, 'كاميرا أو موبايل\nحذاء مريح', 0),
    (0, 6, 'خط الرقعة في 3 ساعات', 'تمارين الحروف والوصل وكتابة جملة كاملة بخط الرقعة.', 'beginner', 'adults', 20, '18:00', 3, 'الدقي',
     'بيت الخط، شارع التحرير', 15, 200, 'أقلام بوص\nحبر\nورق كوشيه', 1),
    # past workshops (they already happened)
    (1, 1, 'فخار: صناعة طبق تقديم', 'تشكيل طبق تقديم باليد وتزيينه.', 'beginner', 'adults', -6, '11:00', 3, 'وسط البلد', 'مركز الحرف، مصر القديمة',
     8, 400, 'طين\nألوان جليز', 1),
    (3, 3, 'إضاءة البورتريه في البيت', 'إزاي تعمل إضاءة احترافية بلمبة وشباك.', 'beginner', 'adults', -12, '19:00', 2, 'أونلاين', 'ورشة أونلاين',
     20, 150, 'موبايل أو كاميرا', 0),
]
# (workshop index, member index, seats, status, attended, rating, review)
SAMPLE_BOOKINGS = [
    (9, 0, 1, 'completed', 1, 5, 'مصطفى صبور جدًا والطبق طلع أحلى من توقعاتي. هحجز تاني أكيد!'),
    (9, 1, 2, 'completed', 1, 4, 'تجربة جميلة أنا وأختي، بس المكان كان زحمة شوية.'),
    (10, 2, 1, 'completed', 1, 5, 'معلومات مفيدة جدًا وطبّقتها على طول.'),
    (10, 0, 1, 'completed', 1, 4, 'شرح واضح والمدرب بيرد على كل الأسئلة.'),
    (0, 0, 1, 'confirmed', None, None, None),
    (0, 2, 2, 'pending', None, None, None),
    (2, 1, 1, 'confirmed', None, None, None),
    (4, 2, 1, 'pending', None, None, None),
]


def get_db():
    """One connection per request, closed at the end of the request."""
    if 'db' not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
        g.db.execute('PRAGMA foreign_keys = ON')
    return g.db


@app.teardown_appcontext
def close_db(exception):
    db = g.pop('db', None)
    if db is not None:
        db.close()


def query(sql, args=(), one=False):
    rows = get_db().execute(sql, args).fetchall()
    if one:
        return rows[0] if rows else None
    return rows


def execute(sql, args=()):
    db = get_db()
    cursor = db.execute(sql, args)
    db.commit()
    return cursor


def count(sql, args=()):
    return get_db().execute(sql, args).fetchone()[0]


def now_text():
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def today_text():
    return date.today().isoformat()


def init_db():
    """Create the tables and the admin account. On the very first run also add sample content."""
    first_run = not os.path.exists(DATABASE)
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    db = sqlite3.connect(DATABASE)
    db.execute('PRAGMA foreign_keys = ON')
    db.executescript(SCHEMA)
    if not db.execute('SELECT 1 FROM users WHERE email = ?', (ADMIN_EMAIL,)).fetchone():
        db.execute("INSERT INTO users (name, email, password_hash, role, created_at) VALUES (?, ?, ?, 'admin', ?)",
                   ('إدارة النظام', ADMIN_EMAIL, generate_password_hash(ADMIN_PASSWORD), now_text()))
    if first_run:
        seed_samples(db)
    db.commit()
    db.close()


def seed_samples(db):
    """Sample fields, trainers and subscribers (password 12345), workshops and bookings."""
    stamp = now_text()
    password = generate_password_hash('12345')
    fields = [db.execute('INSERT INTO fields (name, icon, color, description, created_at) VALUES (?, ?, ?, ?, ?)',
                         (name, icon, color, text, stamp)).lastrowid for name, icon, color, text in SAMPLE_FIELDS]
    trainers = [db.execute('''INSERT INTO users (name, email, phone, password_hash, role, specialty, experience_years, bio,
                              trainer_status, created_at) VALUES (?, ?, ?, ?, 'trainer', ?, ?, ?, ?, ?)''',
                           (name, email, phone, password, spec, years, bio, status, stamp)).lastrowid
                for name, email, phone, spec, years, bio, status in SAMPLE_TRAINERS]
    members = [db.execute("INSERT INTO users (name, email, phone, password_hash, created_at) VALUES (?, ?, ?, ?, ?)",
                          (name, email, phone, password, stamp)).lastrowid for name, email, phone in SAMPLE_MEMBERS]
    workshops = []
    for tr, fl, title, text, level, age, offset, time, hours, area, address, seats, price, materials, included in SAMPLE_WORKSHOPS:
        day = (date.today() + timedelta(days=offset)).isoformat()
        workshops.append((db.execute('''INSERT INTO workshops (trainer_id, field_id, title, description, level, age_group, day, start_time,
                                        hours, area, address, seats, price, materials, materials_included, status, created_at)
                                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'approved', ?)''',
                                     (trainers[tr], fields[fl], title, text, level, age, day, time, hours, area, address, seats,
                                      price, materials, included, stamp)).lastrowid, price))
    # one workshop by an approved trainer still waiting for review
    db.execute('''INSERT INTO workshops (trainer_id, field_id, title, description, level, age_group, day, start_time, hours, area,
                  address, seats, price, materials, materials_included, created_at) VALUES (?, ?, ?, ?, 'beginner', 'adults', ?, '18:00', 2,
                  'المعادي', 'كافيه الفنانين', 10, 300, 'كاميرا', 0, ?)''',
               (trainers[3], fields[3], 'تصوير المنتجات للبيزنس الصغير', 'إزاي تصوّر منتجاتك للسوشيال ميديا بإمكانيات بسيطة.',
                (date.today() + timedelta(days=14)).isoformat(), stamp))
    for wi, mi, seats, status, attended, rating, review in SAMPLE_BOOKINGS:
        workshop_id, price = workshops[wi]
        db.execute('''INSERT INTO bookings (workshop_id, member_id, seats, cost, status, attended, rating, review, rated_at, created_at, updated_at)
                      VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                   (workshop_id, members[mi], seats, price * seats, status, attended, rating, review, stamp if rating else None, stamp, stamp))


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def form_values(*keys):
    return {key: request.form.get(key, '').strip() for key in keys}


def flash_errors(errors):
    for message in errors:
        flash(message, 'error')


def save_image(file):
    """Save an uploaded photo in static/uploads. Returns (filename, error)."""
    if not file or not file.filename:
        return None, None
    extension = file.filename.rsplit('.', 1)[-1].lower() if '.' in file.filename else ''
    if extension not in IMAGE_TYPES:
        return None, 'الصورة لازم تكون PNG أو JPG أو WEBP أو GIF.'
    filename = f'{uuid.uuid4().hex}.{extension}'
    file.save(os.path.join(UPLOAD_DIR, filename))
    return filename, None


def delete_image(filename):
    if filename:
        path = os.path.join(UPLOAD_DIR, os.path.basename(filename))
        if os.path.isfile(path):
            os.remove(path)


def parse_day(text):
    try:
        return datetime.strptime((text or '')[:10], '%Y-%m-%d').date()
    except ValueError:
        return None


def starts_at(workshop):
    return datetime.strptime(f'{workshop["day"]} {workshop["start_time"]}', '%Y-%m-%d %H:%M')


def notify(user_id, text, link=None, icon='fa-bell'):
    execute('INSERT INTO notifications (user_id, text, link, icon, created_at) VALUES (?, ?, ?, ?, ?)',
            (user_id, text, link, icon, now_text()))


def notify_admins(text, link, icon='fa-clipboard-check'):
    for admin in query("SELECT id FROM users WHERE role = 'admin'"):
        notify(admin['id'], text, link, icon)


def booking_code(booking_id):
    return f'HW-{booking_id:05d}'


def safe_back(default):
    back = request.form.get('back', '')
    return back if back.startswith('/') and not back.startswith('//') else default


# ---------------------------------------------------------------------------
# Login, roles and CSRF
# ---------------------------------------------------------------------------

def current_user():
    if 'user' not in g:
        user_id = session.get('user_id')
        g.user = query('SELECT * FROM users WHERE id = ?', (user_id,), one=True) if user_id else None
        if g.user is not None and not g.user['is_active']:
            session.clear()
            g.user = None
    return g.user


def role_required(*roles):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            me = current_user()
            if me is None:
                flash('سجّل دخولك الأول عشان تكمّل.', 'error')
                return redirect(url_for('login', next=request.path))
            if roles and me['role'] not in roles:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator


login_required = role_required()
member_required = role_required('member')
trainer_required = role_required('trainer')
admin_required = role_required('admin')


def csrf_token():
    if 'csrf_token' not in session:
        session['csrf_token'] = secrets.token_hex(16)
    return session['csrf_token']


app.jinja_env.globals['csrf_token'] = csrf_token


@app.before_request
def before_each_request():
    if request.method == 'POST':
        token = session.get('csrf_token')
        if not token or request.form.get('csrf_token') != token:
            abort(400)
    me = current_user()
    if me is not None and me['role'] == 'member' and request.endpoint != 'static':
        send_reminders(me['id'])


def send_reminders(member_id):
    """«تذكير بموعد الورشة»: one notification for a confirmed booking whose workshop is today or tomorrow."""
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    for row in query('''SELECT b.id, w.title, w.day, w.start_time FROM bookings b JOIN workshops w ON w.id = b.workshop_id
                        WHERE b.member_id = ? AND b.status = 'confirmed' AND b.reminded = 0 AND w.day BETWEEN ? AND ?''',
                     (member_id, today_text(), tomorrow)):
        notify(member_id, f'فكّرك: ورشة «{row["title"]}» {nice_date(row["day"])} الساعة {nice_clock(row["start_time"])}.',
               url_for('booking', booking_id=row['id']), 'fa-clock')
        execute('UPDATE bookings SET reminded = 1 WHERE id = ?', (row['id'],))


# ---------------------------------------------------------------------------
# Template filters and values
# ---------------------------------------------------------------------------

@app.template_filter('nice_date')
def nice_date(value):
    day = parse_day(value)
    return f'{ARABIC_DAYS[day.weekday()]} {day.day} {ARABIC_MONTHS[day.month - 1]}' if day else ''


@app.template_filter('full_date')
def full_date(value):
    day = parse_day(value)
    return f'{day.day} {ARABIC_MONTHS[day.month - 1]} {day.year}' if day else ''


@app.template_filter('month_name')
def month_name(value):
    day = parse_day(value)
    return ARABIC_MONTHS[day.month - 1] if day else ''


@app.template_filter('day_name')
def day_name(value):
    day = parse_day(value)
    return ARABIC_DAYS[day.weekday()] if day else ''


@app.template_filter('nice_clock')
def nice_clock(value):
    try:
        moment = datetime.strptime(value or '', '%H:%M')
    except ValueError:
        return value or ''
    return f'{(moment.hour - 1) % 12 + 1}:{moment.minute:02d} {"ص" if moment.hour < 12 else "م"}'


@app.template_filter('time_ago')
def time_ago(value):
    try:
        moment = datetime.strptime((value or '')[:19], '%Y-%m-%d %H:%M:%S')
    except ValueError:
        return ''
    seconds = (datetime.now() - moment).total_seconds()
    if seconds < 60:
        return 'دلوقتي'
    if seconds < 3600:
        return f'من {int(seconds // 60)} دقيقة'
    if seconds < 86400:
        return f'من {int(seconds // 3600)} ساعة'
    return full_date(value)


@app.template_filter('initials')
def initials(name):
    words = (name or '').split()
    return ''.join(word[0] for word in words[:2]) or '؟'


@app.template_filter('first_name')
def first_name(name):
    words = (name or '').split()
    return words[0] if words else ''


@app.template_filter('lines')
def lines(text):
    return [line.strip() for line in (text or '').splitlines() if line.strip()]


@app.template_filter('money')
def money(value):
    return f'{int(value or 0):,} ج.م'.replace(',', '٬')


@app.template_filter('code')
def code_filter(booking_id):
    return booking_code(booking_id)


@app.context_processor
def template_values():
    me = current_user()
    unread = count('SELECT COUNT(*) FROM notifications WHERE user_id = ? AND is_read = 0', (me['id'],)) if me else 0
    badges = {}
    if me and me['role'] == 'admin':
        badges = {'trainers': count("SELECT COUNT(*) FROM users WHERE role = 'trainer' AND trainer_status = 'pending'"),
                  'workshops': count("SELECT COUNT(*) FROM workshops WHERE status = 'pending'")}
    elif me and me['role'] == 'trainer':
        badges = {'pending': count('''SELECT COUNT(*) FROM bookings b JOIN workshops w ON w.id = b.workshop_id
                                      WHERE w.trainer_id = ? AND b.status = 'pending' ''', (me['id'],))}
    return {'current_user': me, 'SITE': SITE, 'AREAS': AREAS, 'LEVELS': LEVELS, 'AGES': AGES, 'STATUSES': STATUSES,
            'REVIEW_STATUSES': REVIEW_STATUSES, 'FIELD_ICONS': FIELD_ICONS, 'FIELD_COLORS': FIELD_COLORS, 'SORTS': SORTS,
            'unread': unread, 'badges': badges, 'today': today_text(), 'year_now': date.today().year,
            'MAX_SEATS': MAX_SEATS_PER_BOOKING, 'CANCEL_HOURS': CANCEL_HOURS, 'DISCOUNT': FIRST_BOOKING_DISCOUNT,
            'COMMISSION': COMMISSION, 'nav_fields': query('SELECT id, name, icon FROM fields ORDER BY id')}


# Workshops with their field, trainer, rating and booked seats. «Booked» counts pending, confirmed and completed seats.
WORKSHOPS_SQL = '''SELECT w.*, f.name AS field_name, f.icon AS field_icon, f.color AS field_color,
                          u.name AS trainer_name, u.specialty AS trainer_specialty, u.trainer_status,
                          (SELECT COALESCE(SUM(b.seats), 0) FROM bookings b WHERE b.workshop_id = w.id
                           AND b.status IN ('pending', 'confirmed', 'completed')) AS booked,
                          (SELECT ROUND(AVG(b.rating), 1) FROM bookings b WHERE b.workshop_id = w.id AND b.rating IS NOT NULL) AS rating,
                          (SELECT COUNT(b.rating) FROM bookings b WHERE b.workshop_id = w.id) AS ratings_count
                   FROM workshops w JOIN users u ON u.id = w.trainer_id LEFT JOIN fields f ON f.id = w.field_id'''
PUBLIC = " WHERE w.status = 'approved' AND u.trainer_status = 'approved' AND u.is_active = 1"
BOOKINGS_SQL = '''SELECT b.*, w.title, w.day, w.start_time, w.hours, w.area, w.address, w.price, w.trainer_id, w.image,
                         w.field_id, f.icon AS field_icon, f.color AS field_color, t.name AS trainer_name, t.phone AS trainer_phone,
                         m.name AS member_name, m.phone AS member_phone, m.email AS member_email
                  FROM bookings b JOIN workshops w ON w.id = b.workshop_id JOIN users t ON t.id = w.trainer_id
                  JOIN users m ON m.id = b.member_id LEFT JOIN fields f ON f.id = w.field_id'''


def trainer_rating(trainer_id):
    row = query('''SELECT ROUND(AVG(b.rating), 1) AS avg, COUNT(b.rating) AS n FROM bookings b JOIN workshops w ON w.id = b.workshop_id
                   WHERE w.trainer_id = ?''', (trainer_id,), one=True)
    return {'avg': row['avg'], 'count': row['n']}


def is_first_booking(member_id):
    return not query("SELECT 1 FROM bookings WHERE member_id = ? AND status != 'cancelled'", (member_id,), one=True)


# ---------------------------------------------------------------------------
# Public pages: home, search workshops, workshop details, trainers, hobbies
# ---------------------------------------------------------------------------

@app.route('/')
def index():
    upcoming = PUBLIC + ' AND w.day >= ?'
    week = [(date.today() + timedelta(days=i)).isoformat() for i in range(7)]
    per_day = {row['day']: row['n'] for row in query(
        'SELECT w.day, COUNT(*) AS n FROM workshops w JOIN users u ON u.id = w.trainer_id' + upcoming + ' AND w.day <= ? GROUP BY w.day',
        (week[0], week[-1]))}
    return render_template(
        'index/index.html',
        soon=query(WORKSHOPS_SQL + upcoming + ' ORDER BY w.day, w.start_time LIMIT 6', (today_text(),)),
        top=query(WORKSHOPS_SQL + upcoming + ' ORDER BY rating IS NULL, rating DESC, booked DESC LIMIT 3', (today_text(),)),
        fields=query('''SELECT f.*, (SELECT COUNT(*) FROM workshops w JOIN users u ON u.id = w.trainer_id''' + upcoming.replace('WHERE', 'WHERE w.field_id = f.id AND')
                     + ''') AS n FROM fields f ORDER BY f.id''', (today_text(),)),
        trainers=query('''SELECT u.*, (SELECT COUNT(*) FROM workshops w WHERE w.trainer_id = u.id AND w.status = 'approved') AS workshops_count
                          FROM users u WHERE u.role = 'trainer' AND u.trainer_status = 'approved' AND u.is_active = 1 ORDER BY u.experience_years DESC LIMIT 4'''),
        reviews=query(BOOKINGS_SQL + ' WHERE b.rating IS NOT NULL AND b.review IS NOT NULL ORDER BY b.rated_at DESC, b.id DESC LIMIT 3'),
        week=week, per_day=per_day,
        stats={'workshops': count('SELECT COUNT(*) FROM workshops w JOIN users u ON u.id = w.trainer_id' + upcoming, (today_text(),)),
               'trainers': count("SELECT COUNT(*) FROM users WHERE role = 'trainer' AND trainer_status = 'approved'"),
               'members': count("SELECT COUNT(*) FROM users WHERE role = 'member'"),
               'done': count("SELECT COALESCE(SUM(seats), 0) FROM bookings WHERE status = 'completed'")},
    )


@app.route('/about')
def about():
    return render_template('about/about.html')


@app.route('/favicon.ico')
def favicon():
    return redirect(url_for('static', filename='img/logo.svg'))


@app.route('/workshops')
def workshops():
    q = request.args.get('q', '').strip()
    field_id = request.args.get('field', type=int)
    area = request.args.get('area', '')
    day = request.args.get('day', '')
    max_price = request.args.get('max_price', type=int)
    level = request.args.get('level', '')
    age = request.args.get('age', '')
    available = request.args.get('available') == '1'
    sort = request.args.get('sort', 'soon')
    sql, args = WORKSHOPS_SQL + PUBLIC + ' AND w.day >= ?', [today_text()]
    if q:
        sql += ' AND (w.title LIKE ? OR w.description LIKE ? OR u.name LIKE ?)'
        args += [f'%{q}%'] * 3
    if field_id:
        sql += ' AND w.field_id = ?'
        args.append(field_id)
    if area in AREAS:
        sql += ' AND w.area = ?'
        args.append(area)
    if parse_day(day):
        sql += ' AND w.day = ?'
        args.append(day)
    if max_price:
        sql += ' AND w.price <= ?'
        args.append(max_price)
    if level in LEVELS:
        sql += ' AND w.level = ?'
        args.append(level)
    if age in AGES:
        sql += " AND (w.age_group = ? OR w.age_group = 'all')"
        args.append(age)
    if available:
        sql += ' AND booked < w.seats'
    order = {'price': 'w.price, w.day', 'rating': 'rating IS NULL, rating DESC, w.day', 'new': 'w.id DESC'}.get(sort, 'w.day, w.start_time')
    field = query('SELECT * FROM fields WHERE id = ?', (field_id,), one=True) if field_id else None
    return render_template('workshops/workshops.html', workshops=query(sql + ' ORDER BY ' + order, args), q=q, field=field,
                           field_id=field_id, area=area, day=day, max_price=max_price, level=level, age=age, available=available,
                           sort=sort, fields=query('SELECT * FROM fields ORDER BY id'))


@app.route('/workshops/<int:workshop_id>', methods=['GET', 'POST'])
def workshop(workshop_id):
    item = query(WORKSHOPS_SQL + ' WHERE w.id = ?', (workshop_id,), one=True) or abort(404)
    me = current_user()
    is_owner = me is not None and me['id'] == item['trainer_id']
    public = item['status'] == 'approved' and item['trainer_status'] == 'approved'
    if not public and not is_owner and not (me and me['role'] == 'admin'):
        abort(404)
    left = item['seats'] - item['booked']
    is_past = starts_at(item) <= datetime.now()
    if request.method == 'POST':
        # «حجز مقعد» (includes checking that enough seats are left).
        if me is None:
            flash('سجّل دخولك الأول علشان تحجز.', 'error')
            return redirect(url_for('login', next=request.path))
        if me['role'] != 'member':
            abort(403)
        seats = request.form.get('seats', type=int) or 0
        errors = []
        if not public or is_past:
            errors.append('الورشة دي مش متاحة للحجز.')
        elif query("SELECT 1 FROM bookings WHERE workshop_id = ? AND member_id = ? AND status IN ('pending', 'confirmed')",
                   (workshop_id, me['id']), one=True):
            errors.append('عندك حجز في الورشة دي بالفعل. تقدر تتابعه من «حجوزاتي».')
        elif not 1 <= seats <= MAX_SEATS_PER_BOOKING:
            errors.append(f'عدد المقاعد من 1 لـ {MAX_SEATS_PER_BOOKING}.')
        if errors:
            flash_errors(errors)
            return redirect(url_for('workshop', workshop_id=workshop_id))
        discount = FIRST_BOOKING_DISCOUNT if is_first_booking(me['id']) else 0
        cost = round(item['price'] * seats * (100 - discount) / 100)
        db = get_db()
        with db:      # check the seats and save the booking in one transaction
            booked = db.execute('''SELECT COALESCE(SUM(seats), 0) FROM bookings WHERE workshop_id = ?
                                   AND status IN ('pending', 'confirmed', 'completed')''', (workshop_id,)).fetchone()[0]
            if booked + seats > item['seats']:
                left_now = item['seats'] - booked
                flash('الورشة كملت، مفيش مقاعد فاضية.' if left_now <= 0 else f'فاضل {left_now} مقعد بس.', 'error')
                return redirect(url_for('workshop', workshop_id=workshop_id))
            booking_id = db.execute('''INSERT INTO bookings (workshop_id, member_id, seats, cost, discount, note, created_at, updated_at)
                                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
                                    (workshop_id, me['id'], seats, cost, discount, request.form.get('note', '').strip()[:300] or None,
                                     now_text(), now_text())).lastrowid
        notify(item['trainer_id'], f'حجز جديد ({seats} مقعد) من {me["name"]} في «{item["title"]}».',
               url_for('trainer_workshop', workshop_id=workshop_id), 'fa-ticket-alt')
        flash(f'اتسجّل حجزك رقم {booking_code(booking_id)} وهو قيد الانتظار لحد ما المدرب يأكده.', 'success')
        return redirect(url_for('booking', booking_id=booking_id))
    my_booking = query("SELECT id, status FROM bookings WHERE workshop_id = ? AND member_id = ? AND status IN ('pending', 'confirmed')",
                       (workshop_id, me['id']), one=True) if me else None
    return render_template(
        'workshop/workshop.html', w=item, left=left, is_past=is_past, is_owner=is_owner, my_booking=my_booking,
        trainer=query('SELECT * FROM users WHERE id = ?', (item['trainer_id'],), one=True),
        trainer_rating=trainer_rating(item['trainer_id']),
        reviews=query('''SELECT b.rating, b.review, b.rated_at, m.name, w.title FROM bookings b JOIN users m ON m.id = b.member_id
                         JOIN workshops w ON w.id = b.workshop_id WHERE w.trainer_id = ? AND b.rating IS NOT NULL
                         ORDER BY b.workshop_id = ? DESC, b.rated_at DESC LIMIT 5''', (item['trainer_id'], workshop_id)),
        related=query(WORKSHOPS_SQL + PUBLIC + ' AND w.day >= ? AND w.id != ? AND w.field_id = ? ORDER BY w.day LIMIT 3',
                      (today_text(), workshop_id, item['field_id'] or 0)),
        first_discount=me is not None and me['role'] == 'member' and is_first_booking(me['id']),
    )


@app.route('/trainers')
def trainers():
    rows = query('''SELECT u.*, (SELECT COUNT(*) FROM workshops w WHERE w.trainer_id = u.id AND w.status = 'approved') AS workshops_count,
                           (SELECT ROUND(AVG(b.rating), 1) FROM bookings b JOIN workshops w ON w.id = b.workshop_id WHERE w.trainer_id = u.id) AS rating
                    FROM users u WHERE u.role = 'trainer' AND u.trainer_status = 'approved' AND u.is_active = 1 ORDER BY rating IS NULL, rating DESC, u.name''')
    return render_template('trainers/trainers.html', trainers=rows)


@app.route('/trainers/<int:trainer_id>')
def trainer(trainer_id):
    person = query("SELECT * FROM users WHERE id = ? AND role = 'trainer'", (trainer_id,), one=True) or abort(404)
    me = current_user()
    if (person['trainer_status'] != 'approved' or not person['is_active']) and not (me and (me['role'] == 'admin' or me['id'] == trainer_id)):
        abort(404)
    return render_template(
        'trainer/trainer.html', person=person, rating=trainer_rating(trainer_id),
        upcoming=query(WORKSHOPS_SQL + PUBLIC + ' AND w.trainer_id = ? AND w.day >= ? ORDER BY w.day', (trainer_id, today_text())),
        past_count=count("SELECT COUNT(*) FROM workshops WHERE trainer_id = ? AND status = 'approved' AND day < ?", (trainer_id, today_text())),
        students=count('''SELECT COALESCE(SUM(b.seats), 0) FROM bookings b JOIN workshops w ON w.id = b.workshop_id
                          WHERE w.trainer_id = ? AND b.status = 'completed' ''', (trainer_id,)),
        reviews=query('''SELECT b.rating, b.review, b.rated_at, m.name, w.title FROM bookings b JOIN users m ON m.id = b.member_id
                         JOIN workshops w ON w.id = b.workshop_id WHERE w.trainer_id = ? AND b.rating IS NOT NULL ORDER BY b.rated_at DESC''', (trainer_id,)),
    )


@app.route('/hobbies')
def hobbies():
    fields = query('''SELECT f.*, (SELECT COUNT(*) FROM workshops w JOIN users u ON u.id = w.trainer_id''' + PUBLIC.replace('WHERE', 'WHERE w.field_id = f.id AND')
                   + ''' AND w.day >= ?) AS n, (SELECT MIN(w.price) FROM workshops w WHERE w.field_id = f.id AND w.status = 'approved' AND w.day >= ?) AS from_price
                   FROM fields f ORDER BY f.id''', (today_text(), today_text()))
    field_ids = {row['name']: row['id'] for row in fields}
    quiz = [(question, [field_ids[n] for n in yes if n in field_ids], [field_ids[n] for n in no if n in field_ids]) for question, yes, no in QUIZ]
    return render_template('hobbies/hobbies.html', fields=fields, quiz=quiz)


# ---------------------------------------------------------------------------
# Subscribers: my bookings, booking ticket, cancel, rate
# ---------------------------------------------------------------------------

@app.route('/bookings')
@member_required
def my_bookings():
    me = current_user()
    rows = query(BOOKINGS_SQL + ' WHERE b.member_id = ? ORDER BY b.status IN (\'pending\', \'confirmed\') DESC, w.day', (me['id'],))
    return render_template('my_bookings/my_bookings.html', bookings=rows,
                           to_rate=[b for b in rows if b['status'] == 'completed' and not b['rating']],
                           spent=sum(b['cost'] for b in rows if b['status'] in ('confirmed', 'completed')))


def load_booking(booking_id):
    """The booking, if the current user is its subscriber, the workshop's trainer or the admin."""
    row = query(BOOKINGS_SQL + ' WHERE b.id = ?', (booking_id,), one=True) or abort(404)
    me = current_user()
    if me['id'] not in (row['member_id'], row['trainer_id']) and me['role'] != 'admin':
        abort(404)
    return row


@app.route('/bookings/<int:booking_id>')
@login_required
def booking(booking_id):
    row = load_booking(booking_id)
    begins = starts_at(row)
    return render_template('booking/booking.html', b=row, role=current_user()['role'],
                           can_cancel=row['status'] in ('pending', 'confirmed') and begins - datetime.now() > timedelta(hours=CANCEL_HOURS),
                           is_past=begins <= datetime.now())


@app.route('/bookings/<int:booking_id>/cancel', methods=['POST'])
@member_required
def booking_cancel(booking_id):
    row = load_booking(booking_id)
    if row['member_id'] != current_user()['id'] or row['status'] not in ('pending', 'confirmed'):
        abort(403)
    if starts_at(row) - datetime.now() <= timedelta(hours=CANCEL_HOURS):
        flash(f'مينفعش تلغي قبل الورشة بأقل من {CANCEL_HOURS} ساعة. تواصل مع المدرب.', 'error')
    else:
        execute("UPDATE bookings SET status = 'cancelled', cancel_reason = 'ألغاه المشترك', updated_at = ? WHERE id = ?", (now_text(), booking_id))
        notify(row['trainer_id'], f'{row["member_name"]} لغى حجزه ({row["seats"]} مقعد) في «{row["title"]}».',
               url_for('trainer_workshop', workshop_id=row['workshop_id']), 'fa-ban')
        flash('اتلغى الحجز ورجعت المقاعد متاحة.', 'success')
    return redirect(url_for('booking', booking_id=booking_id))


@app.route('/bookings/<int:booking_id>/rate', methods=['POST'])
@member_required
def booking_rate(booking_id):
    row = load_booking(booking_id)
    if row['member_id'] != current_user()['id'] or row['status'] != 'completed':
        abort(403)
    rating = request.form.get('rating', type=int) or 0
    if row['rating']:
        flash('قيّمت الورشة دي قبل كده.', 'error')
    elif not 1 <= rating <= 5:
        flash('اختار تقييمك بالنجوم.', 'error')
    else:
        execute('UPDATE bookings SET rating = ?, review = ?, rated_at = ? WHERE id = ?',
                (rating, request.form.get('review', '').strip()[:500] or None, now_text(), booking_id))
        notify(row['trainer_id'], f'{row["member_name"]} قيّم «{row["title"]}» {rating} من 5.', url_for('trainer', trainer_id=row['trainer_id']), 'fa-star')
        flash('شكرًا على تقييمك! هيساعد غيرك يختار.', 'success')
    return redirect(url_for('booking', booking_id=booking_id))


@app.route('/notifications')
@login_required
def notifications():
    me = current_user()
    rows = query('SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC LIMIT 60', (me['id'],))
    execute('UPDATE notifications SET is_read = 1 WHERE user_id = ? AND is_read = 0', (me['id'],))
    return render_template('notifications/notifications.html', notes=rows)


@app.route('/me', methods=['GET', 'POST'])
@login_required
def my_profile():
    me = current_user()
    keys = ('name', 'phone', 'specialty', 'experience_years', 'bio')
    form = form_values(*keys)
    if request.method == 'POST':
        errors = []
        if not 3 <= len(form['name']) <= 60:
            errors.append('اكتب اسمك (من 3 لـ 60 حرف).')
        if me['role'] != 'admin' and not re.fullmatch(r'01[0125]\d{8}', form['phone']):
            errors.append('رقم الموبايل لازم يكون 11 رقم ويبدأ بـ 010 أو 011 أو 012 أو 015.')
        if me['role'] == 'trainer':
            if not 3 <= len(form['specialty']) <= 60:
                errors.append('اكتب تخصصك.')
            if not form['experience_years'].isdigit() or int(form['experience_years']) > 60:
                errors.append('سنين الخبرة رقم من 0 لـ 60.')
        new_password = request.form.get('new_password', '')
        if new_password and len(new_password) < PASSWORD_MIN:
            errors.append(f'كلمة المرور الجديدة {PASSWORD_MIN} حروف على الأقل.')
        if errors:
            flash_errors(errors)
        else:
            execute('UPDATE users SET name = ?, phone = ?, bio = ? WHERE id = ?', (form['name'], form['phone'], form['bio'][:400] or None, me['id']))
            if me['role'] == 'trainer':
                execute('UPDATE users SET specialty = ?, experience_years = ? WHERE id = ?', (form['specialty'], int(form['experience_years']), me['id']))
            if new_password:
                execute('UPDATE users SET password_hash = ? WHERE id = ?', (generate_password_hash(new_password), me['id']))
            flash('اتحفظت بياناتك.', 'success')
            return redirect(url_for('my_profile'))
    else:
        form = {key: str(me[key]) if me[key] is not None else '' for key in keys}
    return render_template('my_profile/my_profile.html', form=form)


# ---------------------------------------------------------------------------
# Trainers: studio, add / edit workshops, confirm bookings and record attendance
# ---------------------------------------------------------------------------

@app.route('/studio')
@trainer_required
def studio():
    me = current_user()
    rows = query(WORKSHOPS_SQL + ' WHERE w.trainer_id = ? ORDER BY w.day >= ? DESC, w.day', (me['id'], today_text()))
    income = count("""SELECT COALESCE(SUM(b.cost), 0) FROM bookings b JOIN workshops w ON w.id = b.workshop_id
                      WHERE w.trainer_id = ? AND b.status IN ('confirmed', 'completed')""", (me['id'],))
    return render_template(
        'studio/studio.html', workshops=rows, rating=trainer_rating(me['id']), income=income,
        net=round(income * (100 - COMMISSION) / 100),
        pending=query(BOOKINGS_SQL + " WHERE w.trainer_id = ? AND b.status = 'pending' ORDER BY w.day, b.id", (me['id'],)),
        to_attend=count('''SELECT COUNT(*) FROM bookings b JOIN workshops w ON w.id = b.workshop_id
                           WHERE w.trainer_id = ? AND b.status = 'confirmed' AND w.day <= ?''', (me['id'], today_text())),
    )


WORKSHOP_KEYS = ('title', 'field_id', 'description', 'level', 'age_group', 'day', 'start_time', 'hours', 'area', 'address',
                 'seats', 'price', 'materials')


@app.route('/studio/workshops/new', methods=['GET', 'POST'])
@app.route('/studio/workshops/<int:workshop_id>/edit', methods=['GET', 'POST'])
@trainer_required
def workshop_form(workshop_id=None):
    me = current_user()
    if me['trainer_status'] != 'approved':
        flash('حسابك كمدرب لسه تحت المراجعة. أول ما الإدارة تعتمده تقدر تضيف ورشك.', 'error')
        return redirect(url_for('studio'))
    editing = query(WORKSHOPS_SQL + ' WHERE w.id = ?', (workshop_id,), one=True) if workshop_id else None
    if workshop_id and (not editing or editing['trainer_id'] != me['id']):
        abort(404)
    form = form_values(*WORKSHOP_KEYS)
    included = request.form.get('materials_included') == '1'
    if request.method == 'POST':
        errors = []
        day = parse_day(form['day'])
        if not 5 <= len(form['title']) <= 100:
            errors.append('اكتب عنوان الورشة (من 5 لـ 100 حرف).')
        if not query('SELECT 1 FROM fields WHERE id = ?', (form['field_id'] or 0,), one=True):
            errors.append('اختار مجال الورشة.')
        if not 20 <= len(form['description']) <= 1500:
            errors.append('اكتب وصف الورشة (من 20 لـ 1500 حرف).')
        if form['level'] not in LEVELS or form['age_group'] not in AGES:
            errors.append('اختار المستوى والفئة العمرية.')
        if not day or day < date.today() or day > date.today() + timedelta(days=180):
            errors.append('التاريخ لازم يكون من النهارده لحد 6 شهور قدام.')
        if not re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', form['start_time']):
            errors.append('اختار وقت البداية.')
        if not form['hours'].isdigit() or not 1 <= int(form['hours']) <= 8:
            errors.append('المدة من ساعة لـ 8 ساعات.')
        if form['area'] not in AREAS:
            errors.append('اختار المكان.')
        if not form['seats'].isdigit() or not 1 <= int(form['seats']) <= 100:
            errors.append('عدد المقاعد من 1 لـ 100.')
        elif editing and int(form['seats']) < editing['booked']:
            errors.append(f'فيه {editing["booked"]} مقعد محجوز بالفعل، مينفعش المقاعد تقل عن كده.')
        if not form['price'].isdigit() or int(form['price']) > 20000:
            errors.append('السعر رقم من 0 لـ 20000 جنيه.')
        image, image_error = save_image(request.files.get('image'))
        if image_error:
            errors.append(image_error)
        if errors:
            delete_image(image)
            flash_errors(errors)
        else:
            values = (form['title'], int(form['field_id']), form['description'], form['level'], form['age_group'], day.isoformat(),
                      form['start_time'], int(form['hours']), form['area'], form['address'][:200] or None, int(form['seats']),
                      int(form['price']), form['materials'][:800] or None, 1 if included else 0)
            if editing:
                execute('''UPDATE workshops SET title = ?, field_id = ?, description = ?, level = ?, age_group = ?, day = ?, start_time = ?,
                           hours = ?, area = ?, address = ?, seats = ?, price = ?, materials = ?, materials_included = ?, image = ?
                           WHERE id = ?''', values + (image or editing['image'], editing['id']))
                if image:
                    delete_image(editing['image'])
                if (day.isoformat(), form['start_time']) != (editing['day'], editing['start_time']):
                    for row in query("SELECT member_id FROM bookings WHERE workshop_id = ? AND status IN ('pending', 'confirmed')", (editing['id'],)):
                        notify(row['member_id'], f'ميعاد ورشة «{form["title"]}» اتغيّر لـ {nice_date(day.isoformat())} الساعة {nice_clock(form["start_time"])}.',
                               url_for('workshop', workshop_id=editing['id']), 'fa-calendar-alt')
                flash('اتعدّلت الورشة.', 'success')
                return redirect(url_for('trainer_workshop', workshop_id=editing['id']))
            cursor = execute('''INSERT INTO workshops (title, field_id, description, level, age_group, day, start_time, hours, area, address,
                                seats, price, materials, materials_included, image, trainer_id, created_at)
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''', values + (image, me['id'], now_text()))
            notify_admins(f'ورشة جديدة من {me["name"]} محتاجة اعتماد: «{form["title"]}».', url_for('admin_workshops'))
            flash('اتضافت الورشة! هتظهر للمشتركين أول ما الإدارة تعتمدها.', 'success')
            return redirect(url_for('trainer_workshop', workshop_id=cursor.lastrowid))
    elif editing:
        form = {key: str(editing[key]) if editing[key] is not None else '' for key in WORKSHOP_KEYS}
        included = bool(editing['materials_included'])
    else:
        form.update(level='beginner', age_group='adults', hours='2', seats='10', start_time='18:00',
                    day=(date.today() + timedelta(days=7)).isoformat())
        included = True
    return render_template('workshop_form/workshop_form.html', form=form, editing=editing, included=included,
                           fields=query('SELECT * FROM fields ORDER BY id'))


@app.route('/studio/workshops/<int:workshop_id>')
@trainer_required
def trainer_workshop(workshop_id):
    item = query(WORKSHOPS_SQL + ' WHERE w.id = ?', (workshop_id,), one=True) or abort(404)
    if item['trainer_id'] != current_user()['id']:
        abort(404)
    rows = query(BOOKINGS_SQL + " WHERE b.workshop_id = ? ORDER BY CASE b.status WHEN 'pending' THEN 0 WHEN 'confirmed' THEN 1 WHEN 'completed' THEN 2 ELSE 3 END, b.id",
                 (workshop_id,))
    return render_template('trainer_workshop/trainer_workshop.html', w=item, bookings=rows,
                           started=starts_at(item) <= datetime.now(), left=item['seats'] - item['booked'])


def load_trainer_booking(booking_id):
    row = load_booking(booking_id)
    if row['trainer_id'] != current_user()['id']:
        abort(403)
    return row


@app.route('/studio/bookings/<int:booking_id>/confirm', methods=['POST'])
@trainer_required
def booking_confirm(booking_id):
    row = load_trainer_booking(booking_id)
    if row['status'] != 'pending':
        abort(403)
    execute("UPDATE bookings SET status = 'confirmed', updated_at = ? WHERE id = ?", (now_text(), booking_id))
    notify(row['member_id'], f'اتأكد حجزك {booking_code(booking_id)} في «{row["title"]}» — {nice_date(row["day"])} الساعة {nice_clock(row["start_time"])}. مستنيينك!',
           url_for('booking', booking_id=booking_id), 'fa-check-circle')
    flash(f'اتأكد حجز {row["member_name"]}.', 'success')
    return redirect(safe_back(url_for('trainer_workshop', workshop_id=row['workshop_id'])))


@app.route('/studio/bookings/<int:booking_id>/reject', methods=['POST'])
@trainer_required
def booking_reject(booking_id):
    row = load_trainer_booking(booking_id)
    if row['status'] not in ('pending', 'confirmed'):
        abort(403)
    reason = request.form.get('notes', '').strip()[:300] or 'ألغاه المدرب'
    execute("UPDATE bookings SET status = 'cancelled', cancel_reason = ?, updated_at = ? WHERE id = ?", (reason, now_text(), booking_id))
    notify(row['member_id'], f'للأسف حجزك في «{row["title"]}» اتلغى. السبب: {reason}', url_for('booking', booking_id=booking_id), 'fa-times-circle')
    flash('اتلغى الحجز ورجعت المقاعد متاحة.', 'success')
    return redirect(safe_back(url_for('trainer_workshop', workshop_id=row['workshop_id'])))


@app.route('/studio/bookings/<int:booking_id>/attendance', methods=['POST'])
@trainer_required
def booking_attendance(booking_id):
    """«تسجيل الحضور»: attended → completed; did not come → cancelled (no-show)."""
    row = load_trainer_booking(booking_id)
    if row['status'] != 'confirmed' or starts_at(row) > datetime.now():
        flash('الحضور بيتسجّل للحجوزات المؤكدة بعد ما الورشة تبدأ.', 'error')
        return redirect(url_for('trainer_workshop', workshop_id=row['workshop_id']))
    if request.form.get('attended') == '1':
        execute("UPDATE bookings SET status = 'completed', attended = 1, updated_at = ? WHERE id = ?", (now_text(), booking_id))
        notify(row['member_id'], f'نتمنى تكون استمتعت بـ «{row["title"]}»! قيّم الورشة والمدرب دلوقتي.', url_for('booking', booking_id=booking_id) + '#rate', 'fa-star')
    else:
        execute("UPDATE bookings SET status = 'cancelled', attended = 0, cancel_reason = 'لم يحضر', updated_at = ? WHERE id = ?", (now_text(), booking_id))
    flash('اتسجّل الحضور.', 'success')
    return redirect(url_for('trainer_workshop', workshop_id=row['workshop_id']))


@app.route('/studio/workshops/<int:workshop_id>/delete', methods=['POST'])
@trainer_required
def workshop_delete(workshop_id):
    item = query('SELECT * FROM workshops WHERE id = ? AND trainer_id = ?', (workshop_id, current_user()['id']), one=True) or abort(404)
    if query("SELECT 1 FROM bookings WHERE workshop_id = ? AND status IN ('pending', 'confirmed', 'completed')", (workshop_id,), one=True):
        flash('مينفعش تحذف ورشة فيها حجوزات. الغي الحجوزات الأول أو كلّم الإدارة.', 'error')
        return redirect(url_for('trainer_workshop', workshop_id=workshop_id))
    execute('DELETE FROM workshops WHERE id = ?', (workshop_id,))
    delete_image(item['image'])
    flash(f'اتحذفت «{item["title"]}».', 'success')
    return redirect(url_for('studio'))


# ---------------------------------------------------------------------------
# Register and login
# ---------------------------------------------------------------------------

@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user():
        return redirect(url_for('index'))
    form = form_values('name', 'email', 'phone', 'role', 'specialty', 'experience_years')
    form['role'] = 'trainer' if (form['role'] or request.args.get('as')) == 'trainer' else 'member'
    if request.method == 'POST':
        password = request.form.get('password', '')
        errors = []
        if not 3 <= len(form['name']) <= 60:
            errors.append('اكتب اسمك (من 3 لـ 60 حرف).')
        if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', form['email']):
            errors.append('الإيميل مش صحيح.')
        elif query('SELECT 1 FROM users WHERE email = ?', (form['email'],), one=True):
            errors.append('الإيميل ده متسجّل قبل كده.')
        if not re.fullmatch(r'01[0125]\d{8}', form['phone']):
            errors.append('رقم الموبايل لازم يكون 11 رقم ويبدأ بـ 010 أو 011 أو 012 أو 015.')
        if form['role'] == 'trainer':
            if not 3 <= len(form['specialty']) <= 60:
                errors.append('اكتب تخصصك كمدرب.')
            if not form['experience_years'].isdigit() or int(form['experience_years']) > 60:
                errors.append('سنين الخبرة رقم من 0 لـ 60.')
        if len(password) < PASSWORD_MIN:
            errors.append(f'كلمة المرور {PASSWORD_MIN} حروف على الأقل.')
        elif password != request.form.get('confirm', ''):
            errors.append('كلمتين المرور مش زي بعض.')
        if errors:
            flash_errors(errors)
        else:
            trainer = form['role'] == 'trainer'
            cursor = execute('''INSERT INTO users (name, email, phone, password_hash, role, specialty, experience_years, trainer_status, created_at)
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                             (form['name'], form['email'].lower(), form['phone'], generate_password_hash(password), form['role'],
                              form['specialty'] if trainer else None, int(form['experience_years']) if trainer else None,
                              'pending' if trainer else None, now_text()))
            session.clear()
            session['user_id'] = cursor.lastrowid
            if trainer:
                notify_admins(f'مدرب جديد محتاج اعتماد: {form["name"]} ({form["specialty"]}).', url_for('admin_trainers'), 'fa-user-check')
                flash('أهلاً بيك! حسابك كمدرب تحت المراجعة، وهيوصلك إشعار أول ما يتعتمد.', 'success')
                return redirect(url_for('studio'))
            flash(f'أهلاً بيك يا {first_name(form["name"])}! 🎨 أول حجز ليك عليه خصم {FIRST_BOOKING_DISCOUNT}٪.', 'success')
            return redirect(url_for('workshops'))
    return render_template('register/register.html', form=form)


@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user():
        return redirect(url_for('index'))
    email = request.form.get('email', '').strip()
    if request.method == 'POST':
        user = query('SELECT * FROM users WHERE email = ?', (email,), one=True)
        if user and check_password_hash(user['password_hash'], request.form.get('password', '')):
            if not user['is_active']:
                flash('الحساب ده موقوف من الإدارة.', 'error')
                return render_template('login/login.html', email=email)
            session.clear()
            session['user_id'] = user['id']
            flash(f'أهلاً يا {first_name(user["name"])}!', 'success')
            home = {'admin': 'admin_dashboard', 'trainer': 'studio'}.get(user['role'], 'my_bookings')
            next_page = request.args.get('next', '')
            if user['role'] == 'member' and next_page.startswith('/') and not next_page.startswith('//'):
                return redirect(next_page)
            return redirect(url_for(home))
        flash('الإيميل أو كلمة المرور غلط.', 'error')
    return render_template('login/login.html', email=email)


@app.route('/logout', methods=['POST'])
def logout():
    session.clear()
    flash('سجّلت خروجك. نشوفك في ورشة جاية!', 'success')
    return redirect(url_for('index'))


# ---------------------------------------------------------------------------
# Admin: reports, approve trainers and workshops, users, bookings, fields
# ---------------------------------------------------------------------------

@app.route('/admin')
@admin_required
def admin_dashboard():
    revenue = count("SELECT COALESCE(SUM(cost), 0) FROM bookings WHERE status IN ('confirmed', 'completed')")
    return render_template(
        'admin_dashboard/admin_dashboard.html',
        stats={'workshops': count("SELECT COUNT(*) FROM workshops WHERE status = 'approved' AND day >= ?", (today_text(),)),
               'pending_workshops': count("SELECT COUNT(*) FROM workshops WHERE status = 'pending'"),
               'trainers': count("SELECT COUNT(*) FROM users WHERE role = 'trainer' AND trainer_status = 'approved'"),
               'pending_trainers': count("SELECT COUNT(*) FROM users WHERE role = 'trainer' AND trainer_status = 'pending'"),
               'members': count("SELECT COUNT(*) FROM users WHERE role = 'member'"),
               'bookings': count('SELECT COUNT(*) FROM bookings'),
               'seats': count("SELECT COALESCE(SUM(seats), 0) FROM bookings WHERE status != 'cancelled'"),
               'revenue': revenue, 'commission': round(revenue * COMMISSION / 100)},
        by_status=query('SELECT status, COUNT(*) AS n FROM bookings GROUP BY status'),
        by_field=query('''SELECT f.name, f.icon, COALESCE(SUM(CASE WHEN b.status != 'cancelled' THEN b.seats END), 0) AS n
                          FROM fields f LEFT JOIN workshops w ON w.field_id = f.id LEFT JOIN bookings b ON b.workshop_id = w.id
                          GROUP BY f.id ORDER BY n DESC'''),
        popular=query(WORKSHOPS_SQL + " WHERE w.status = 'approved' ORDER BY booked DESC, rating DESC LIMIT 5"),
        latest=query(BOOKINGS_SQL + ' ORDER BY b.id DESC LIMIT 6'),
    )


@app.route('/admin/trainers')
@admin_required
def admin_trainers():
    status = request.args.get('status', 'pending')
    sql = '''SELECT u.*, (SELECT COUNT(*) FROM workshops w WHERE w.trainer_id = u.id) AS workshops_count,
                    (SELECT ROUND(AVG(b.rating), 1) FROM bookings b JOIN workshops w ON w.id = b.workshop_id WHERE w.trainer_id = u.id) AS rating
             FROM users u WHERE u.role = 'trainer' '''
    args = []
    if status in REVIEW_STATUSES:
        sql += ' AND u.trainer_status = ?'
        args.append(status)
    counts = {row['trainer_status']: row['n'] for row in query("SELECT trainer_status, COUNT(*) AS n FROM users WHERE role = 'trainer' GROUP BY trainer_status")}
    return render_template('admin_trainers/admin_trainers.html', trainers=query(sql + ' ORDER BY u.id DESC', args), status=status, counts=counts)


@app.route('/admin/trainers/<int:user_id>/review', methods=['POST'])
@admin_required
def admin_trainer_review(user_id):
    person = query("SELECT * FROM users WHERE id = ? AND role = 'trainer'", (user_id,), one=True) or abort(404)
    decision = request.form.get('decision')
    if decision not in ('approved', 'suspended'):
        abort(400)
    execute('UPDATE users SET trainer_status = ? WHERE id = ?', (decision, user_id))
    if decision == 'approved':
        notify(user_id, 'مبروك! حسابك كمدرب اتعتمد، وتقدر تضيف ورشك دلوقتي. 🎉', url_for('workshop_form'), 'fa-check-circle')
        flash(f'اتعتمد {person["name"]} كمدرب.', 'success')
    else:
        reason = request.form.get('notes', '').strip()[:300]
        notify(user_id, f'حسابك كمدرب اتوقف.{" السبب: " + reason if reason else ""} ورشك مش هتظهر للمشتركين.', None, 'fa-pause-circle')
        flash(f'اتوقف {person["name"]} وورشه اختفت من الموقع.', 'success')
    return redirect(safe_back(url_for('admin_trainers')))


@app.route('/admin/workshops')
@admin_required
def admin_workshops():
    status = request.args.get('status', 'pending')
    q = request.args.get('q', '').strip()
    sql, args = WORKSHOPS_SQL + ' WHERE 1 = 1', []
    if status in REVIEW_STATUSES:
        sql += ' AND w.status = ?'
        args.append(status)
    if q:
        sql += ' AND (w.title LIKE ? OR u.name LIKE ?)'
        args += [f'%{q}%'] * 2
    counts = {row['status']: row['n'] for row in query('SELECT status, COUNT(*) AS n FROM workshops GROUP BY status')}
    return render_template('admin_workshops/admin_workshops.html', workshops=query(sql + ' ORDER BY w.day DESC', args),
                           status=status, q=q, counts=counts)


@app.route('/admin/workshops/<int:workshop_id>/review', methods=['POST'])
@admin_required
def admin_workshop_review(workshop_id):
    item = query('SELECT * FROM workshops WHERE id = ?', (workshop_id,), one=True) or abort(404)
    decision = request.form.get('decision')
    if decision not in ('approved', 'suspended'):
        abort(400)
    note = request.form.get('notes', '').strip()[:300] or None
    execute('UPDATE workshops SET status = ?, review_note = ? WHERE id = ?', (decision, note, workshop_id))
    if decision == 'approved':
        notify(item['trainer_id'], f'ورشة «{item["title"]}» اتعتمدت وظهرت للمشتركين. 🎉', url_for('workshop', workshop_id=workshop_id), 'fa-check-circle')
        flash(f'اتعتمدت «{item["title"]}».', 'success')
    else:
        notify(item['trainer_id'], f'ورشة «{item["title"]}» اتوقفت.{" السبب: " + note if note else ""}', url_for('trainer_workshop', workshop_id=workshop_id), 'fa-pause-circle')
        flash(f'اتوقفت «{item["title"]}».', 'success')
    return redirect(safe_back(url_for('admin_workshops')))


@app.route('/admin/users')
@admin_required
def admin_users():
    q = request.args.get('q', '').strip()
    role = request.args.get('role', '')
    sql, args = '''SELECT u.*, (SELECT COUNT(*) FROM bookings b WHERE b.member_id = u.id) AS bookings_count,
                          (SELECT COUNT(*) FROM workshops w WHERE w.trainer_id = u.id) AS workshops_count
                   FROM users u WHERE u.role != 'admin' ''', []
    if role in ('member', 'trainer'):
        sql += ' AND u.role = ?'
        args.append(role)
    if q:
        sql += ' AND (u.name LIKE ? OR u.email LIKE ? OR u.phone LIKE ?)'
        args += [f'%{q}%'] * 3
    return render_template('admin_users/admin_users.html', users=query(sql + ' ORDER BY u.is_active, u.id DESC', args), q=q, role=role)


@app.route('/admin/users/<int:user_id>/toggle', methods=['POST'])
@admin_required
def admin_user_toggle(user_id):
    person = query("SELECT * FROM users WHERE id = ? AND role != 'admin'", (user_id,), one=True) or abort(404)
    execute('UPDATE users SET is_active = ? WHERE id = ?', (0 if person['is_active'] else 1, user_id))
    flash(f'اتوقف حساب {person["name"]}.' if person['is_active'] else f'رجع حساب {person["name"]} شغال.', 'success')
    return redirect(safe_back(url_for('admin_users')))


@app.route('/admin/users/<int:user_id>/delete', methods=['POST'])
@admin_required
def admin_user_delete(user_id):
    person = query("SELECT * FROM users WHERE id = ? AND role != 'admin'", (user_id,), one=True) or abort(404)
    images = [row['image'] for row in query('SELECT image FROM workshops WHERE trainer_id = ?', (user_id,))]
    execute('DELETE FROM users WHERE id = ?', (user_id,))      # their workshops, bookings and notifications go too
    for image in images:
        delete_image(image)
    flash(f'اتحذف حساب {person["name"]}.', 'success')
    return redirect(url_for('admin_users'))


@app.route('/admin/bookings')
@admin_required
def admin_bookings():
    status = request.args.get('status', '')
    day = request.args.get('day', '')
    q = request.args.get('q', '').strip()
    sql, args = BOOKINGS_SQL + ' WHERE 1 = 1', []
    if status in STATUSES:
        sql += ' AND b.status = ?'
        args.append(status)
    if parse_day(day):
        sql += ' AND (w.day = ? OR date(b.created_at) = ?)'
        args += [day, day]
    if q:
        sql += ' AND (w.title LIKE ? OR m.name LIKE ? OR b.id = ?)'
        args += [f'%{q}%', f'%{q}%', int(re.sub(r'\D', '', q) or 0)]
    counts = {row['status']: row['n'] for row in query('SELECT status, COUNT(*) AS n FROM bookings GROUP BY status')}
    return render_template('admin_bookings/admin_bookings.html', bookings=query(sql + ' ORDER BY b.id DESC', args),
                           status=status, day=day, q=q, counts=counts)


@app.route('/admin/fields', methods=['GET', 'POST'])
@admin_required
def admin_fields():
    editing = query('SELECT * FROM fields WHERE id = ?', (request.values.get('edit', type=int) or 0,), one=True)
    form = form_values('name', 'icon', 'color', 'description')
    if request.method == 'POST':
        errors = []
        if not 2 <= len(form['name']) <= 40:
            errors.append('اكتب اسم المجال.')
        elif query('SELECT 1 FROM fields WHERE name = ? AND id != ?', (form['name'], editing['id'] if editing else 0), one=True):
            errors.append('في مجال بنفس الاسم.')
        form['icon'] = form['icon'] if form['icon'] in FIELD_ICONS else 'fa-palette'
        form['color'] = form['color'] if form['color'] in FIELD_COLORS else 'indigo'
        if errors:
            flash_errors(errors)
        else:
            values = (form['name'], form['icon'], form['color'], form['description'][:200] or None)
            if editing:
                execute('UPDATE fields SET name = ?, icon = ?, color = ?, description = ? WHERE id = ?', values + (editing['id'],))
                flash('اتعدّل المجال.', 'success')
            else:
                execute('INSERT INTO fields (name, icon, color, description, created_at) VALUES (?, ?, ?, ?, ?)', values + (now_text(),))
                flash('اتضاف المجال.', 'success')
            return redirect(url_for('admin_fields'))
    elif editing:
        form = {key: editing[key] or '' for key in ('name', 'icon', 'color', 'description')}
    rows = query('SELECT f.*, (SELECT COUNT(*) FROM workshops w WHERE w.field_id = f.id) AS n FROM fields f ORDER BY f.id')
    return render_template('admin_fields/admin_fields.html', fields=rows, form=form, editing=editing)


@app.route('/admin/fields/<int:field_id>/delete', methods=['POST'])
@admin_required
def admin_field_delete(field_id):
    item = query('SELECT * FROM fields WHERE id = ?', (field_id,), one=True) or abort(404)
    used = count('SELECT COUNT(*) FROM workshops WHERE field_id = ?', (field_id,))
    if used:
        flash(f'مينفعش تحذف «{item["name"]}» لأن فيه {used} ورشة.', 'error')
    else:
        execute('DELETE FROM fields WHERE id = ?', (field_id,))
        flash(f'اتحذف مجال «{item["name"]}».', 'success')
    return redirect(url_for('admin_fields'))


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------

ERRORS = {
    400: ('الطلب مش مكتمل', 'يمكن الصفحة فضلت مفتوحة كتير. حدّث الصفحة وجرّب تاني.'),
    403: ('مش مسموح', 'الصفحة أو العملية دي مش متاحة لحسابك.'),
    404: ('الصفحة مش موجودة', 'يمكن الرابط غلط أو الورشة اتشالت.'),
    413: ('الصورة كبيرة', 'أكبر حجم للصورة 5 ميجا.'),
}


@app.errorhandler(400)
@app.errorhandler(403)
@app.errorhandler(404)
@app.errorhandler(413)
def show_error(error):
    title, text = ERRORS[error.code]
    return render_template('error/error.html', code=error.code, title=title, text=text), error.code


init_db()

if __name__ == '__main__':
    app.run(debug=True)
