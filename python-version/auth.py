"""Local accounts compatible with Connect's existing C++ account database."""
import hashlib
import hmac
from http.cookies import SimpleCookie, CookieError
import os
import secrets
import sqlite3
import time


class AuthError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


class Accounts:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        os.chmod(path, 0o600)
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS users (
                email TEXT PRIMARY KEY, name TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('recruiter','employee')),
                salt TEXT NOT NULL, hash TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY, email TEXT NOT NULL, expires INTEGER NOT NULL);
        ''')
        self.window = 0
        self.attempts = 0

    @staticmethod
    def password_hash(password, salt):
        # The C++ version uses the hexadecimal salt's UTF-8 bytes too.
        return hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(), 600000).hex()

    @staticmethod
    def token(cookie):
        try:
            parsed = SimpleCookie()
            parsed.load(cookie or '')
            token = parsed['career_session'].value if 'career_session' in parsed else ''
            return token if len(token) == 64 and all(c in '0123456789abcdef' for c in token) else ''
        except CookieError:
            return ''

    def current(self, cookie):
        row = self.db.execute('''SELECT u.email,u.name,u.role FROM sessions s
            JOIN users u ON u.email=s.email WHERE s.token=? AND s.expires>?''',
            (self.token(cookie), int(time.time()))).fetchone()
        return dict(row) if row else None

    def login(self, fields, signup=False, cookie=''):
        now = int(time.time())
        if now - self.window >= 60:
            self.window, self.attempts = now, 0
        self.attempts += 1
        if self.attempts > 30:
            raise AuthError('Too many sign-in attempts. Try again in one minute.', 429)
        email = fields.get('email', '').strip().lower()
        password = fields.get('password', '')
        role = fields.get('role', '')
        name = fields.get('name', '').strip()
        if ('@' not in email or len(email) > 254 or any(c.isspace() or c == '\0' for c in email)
                or not 12 <= len(password) <= 256 or role not in ('employee', 'recruiter')):
            raise AuthError('Enter a valid email, a password of 12–256 characters, and choose Recruiter or Employee.')
        if signup:
            if not name or len(name) > 80 or '\0' in name:
                raise AuthError('Enter your name (up to 80 characters).')
            salt = secrets.token_hex(16)
            hashed = self.password_hash(password, salt)
            try:
                with self.db:
                    self.db.execute('INSERT INTO users VALUES (?,?,?,?,?)', (email, name, role, salt, hashed))
            except sqlite3.IntegrityError:
                raise AuthError('An account could not be created with that email. Try signing in.', 409)
        row = self.db.execute('SELECT * FROM users WHERE email=?', (email,)).fetchone()
        actual = self.password_hash(password, row['salt'] if row else 'missing-account-dummy-salt')
        valid_hash = hmac.compare_digest(actual, row['hash'] if row else '0' * 64)
        if not row or not valid_hash or row['role'] != role:
            raise AuthError('Email, password or account type does not match.', 401)
        token = secrets.token_hex(32)
        with self.db:
            self.db.execute('DELETE FROM sessions WHERE expires<=? OR token=?', (now, self.token(cookie)))
            self.db.execute('INSERT INTO sessions VALUES (?,?,?)', (token, email, now + 86400))
        return f'career_session={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=86400'

    def logout(self, cookie):
        with self.db:
            self.db.execute('DELETE FROM sessions WHERE token=?', (self.token(cookie),))
        return 'career_session=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0'
