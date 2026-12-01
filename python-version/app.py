"""Connect: a server-rendered Python web application using only the standard library.

Run: python3 app.py
HTML/CSS are generated for the browser. No C++ compiler or JavaScript is needed.
"""
import base64
from dataclasses import dataclass, field
from email import policy
from email.parser import BytesParser
from html import escape
from http.server import BaseHTTPRequestHandler, HTTPServer
import os
from pathlib import Path
import re
import socket
from urllib.parse import parse_qsl, quote, urlencode, urlsplit

import ai
from auth import Accounts, AuthError
from models import Answer, Profile, Store, PATHS, ROLES, CAREER_QUESTIONS, KEYWORDS, PROMPTS, personalized_questions
from styles import CSS

ROOT = Path(__file__).resolve().parent.parent
WORK = ['Remote', 'Hybrid', 'On-site']
MAX_BODY = 28 * 1024 * 1024


def e(value):
    return escape(str(value), quote=True)


def hidden(name, value):m
    return f'<input type="hidden" name="{e(name)}" value="{e(value)}">'


def text_input(name, value='', kind='text', required=True):
    return (f'<input name="{e(name)}" aria-label="{e(name)}" type="{e(kind)}" '
            f'value="{e(value)}" maxlength="2000"' + (' required' if required else '') + '>')


def textarea(name, value='', required=True):
    return (f'<textarea name="{e(name)}" aria-label="{e(name)}" maxlength="1500"'
            + (' required minlength="20"' if required else '') + f'>{e(value)}</textarea>')


def select(name, values, chosen):
    options = ''.join(f'<option{" selected" if v == chosen else ""}>{e(v)}</option>' for v in values)
    return f'<select name="{e(name)}">{options}</select>'


def layout(body, user=None, message=''):
    account = ('<span class="hint">Your next chapter starts here</span>' if not user else
               f'<div class="account"><span>{e(user["name"])} · {e(user["role"])}</span>'
               '<form method="post" action="/logout"><button class="secondary">Sign out</button></form></div>')
    notice = f'<p class="message" role="status">{e(message)}</p>' if message else ''
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>Connect - Career connections</title><style>{CSS}</style></head><body>'
            f'<header><div class="brand">connect.</div>{account}</header><main>{notice}{body}'
            '<footer>Local prototype. Fictional sample candidates are labeled. Likes and comments are private recruiter notes; '
            'no messages are sent. Images stay on this computer and are not sent to AI.</footer></main></body></html>')


def career_path(fields):
    value = ' '.join((fields.get('custom-path', '').strip() or fields.get('path', '').strip()).split())
    if not value or len(value) > 80 or any(ord(c) < 32 for c in value):
        raise ValueError('Type a career path using 1–80 characters.')
    return next((path for path in PATHS if path.casefold() == value.casefold()), value)


def career_template(path):
    exact = next((i for i, name in enumerate(PATHS) if name.casefold() == path.casefold()), None)
    selected = exact
    if selected is None:
        aliases = {'engineer': 'Engineering', 'developer': 'Computer Science', 'programmer': 'Computer Science',
                   'teacher': 'Education & Tutoring', 'tutor': 'Education & Tutoring', 'nurse': 'Nursing',
                   'accountant': 'Accounting', 'electrician': 'Skilled Trades', 'plumber': 'Skilled Trades',
                   'cashier': 'Cashier & Checkout', 'waiter': 'Food Service & Restaurants',
                   'waitress': 'Food Service & Restaurants', 'chef': 'Food Service & Restaurants'}
        words = set(re.findall(r'\w+', path.casefold()))
        scores = []
        for i, name in enumerate(PATHS):
            terms = set(re.findall(r'\w+', name.casefold())) - {'and', 'support', 'operations'}
            scores.append((len(words & terms), i))
        best, index = max(scores)
        if best:
            selected = index
        else:
            selected = next((PATHS.index(target) for word, target in aliases.items() if word in words), None)
    if selected is None:
        return {'base': None, 'role': path, 'question': f'Describe a project or experience relevant to {path}, your contribution and the outcome.',
                'keywords': 'Relevant tools, practical experience, communication',
                'note': 'Custom career · Using general career questions. Your career name stays exactly as entered.'}
    return {'base': PATHS[selected], 'role': ROLES[selected] if exact is not None else path,
            'question': CAREER_QUESTIONS[selected], 'keywords': KEYWORDS[selected],
            'note': (f'Questions based on {PATHS[selected]}.' if exact is not None else
                     f'Custom career · Suggested question template: {PATHS[selected]}. Your career name is kept; this is a keyword-based suggestion.')}


def career_picker(path):
    choices = ''.join(f'<option value="{e(name)}"></option>' for name in PATHS)
    return (f'<label>Career path — type to see suggestions<input name="path" list="career-paths" '
            f'value="{e(path)}" maxlength="80" autocomplete="off" aria-describedby="career-search-help"></label>'
            f'<datalist id="career-paths">{choices}</datalist>'
            '<p class="hint" id="career-search-help">Start typing to see matching careers. You can also enter your own career name.</p>'
            '<label>Career not listed? Type it here<input name="custom-path" maxlength="80" '
            'placeholder="e.g. Aerospace Engineer or Music Producer"></label>'
            '<p class="hint">If filled in, this field becomes your career path. Update the form to see its question template.</p>'
            f'<p class="hint">{e(career_template(path)["note"])}</p>')


def project_url(value):
    value = value.strip()
    if not value:
        return ''
    try:
        parsed = urlsplit(value)
        if (len(value) > 2000 or parsed.scheme not in ('http', 'https') or not parsed.hostname
                or parsed.username or parsed.password or any(c.isspace() or c in '<>"\\' for c in value)):
            raise ValueError()
        return value
    except ValueError:
        raise ValueError('Use a full http:// or https:// project link without embedded credentials.')

#image detection
def image_data(kind, data):
    if len(data) > 5 * 1024 * 1024:
        raise ValueError('Pictures must be 5 MB or smaller.')
    valid = ((kind == 'image/png' and data.startswith(b'\x89PNG\r\n\x1a\n'))
             or (kind == 'image/jpeg' and data.startswith(b'\xff\xd8\xff'))
             or (kind == 'image/gif' and data[:6] in (b'GIF87a', b'GIF89a'))
             or (kind == 'image/webp' and data.startswith(b'RIFF') and data[8:12] == b'WEBP'))
    if not valid:
        raise ValueError('Choose a PNG, JPEG, GIF or WebP picture.')
    return f'data:{kind};base64,' + base64.b64encode(data).decode('ascii')

# detection if its a real number
def number(value, minimum=0, maximum=60):
    if not re.fullmatch(r'\d+', str(value)):
        raise ValueError('Enter a valid whole number.')
    result = int(value)
    if not minimum <= result <= maximum:
        raise ValueError(f'Enter a number from {minimum} to {maximum}.')
    return result


def has_term(text, term):
    return bool(term and re.search(r'(?<!\w)' + re.escape(term) + r'(?!\w)', text, re.IGNORECASE))


def parse_form(content_type, body):
    if content_type == 'application/x-www-form-urlencoded':
        return dict(parse_qsl(body.decode('utf-8'), keep_blank_values=True, max_num_fields=100)), {}
    if not content_type.startswith('multipart/form-data;'):
        raise ValueError('Unsupported form encoding.')
    message = BytesParser(policy=policy.default).parsebytes(
        f'Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n'.encode() + body)
    if not message.is_multipart() or message.defects:
        raise ValueError('Invalid picture upload.')
    fields, files = {}, {}
    for index, part in enumerate(message.iter_parts()):
        if index >= 100 or part.is_multipart():
            raise ValueError('Too many form fields.')
        name = part.get_param('name', header='content-disposition')
        filename = part.get_filename()
        if not name:
            continue
        data = part.get_payload(decode=True) or b''
        if filename:
            files[name] = (part.get_content_type(), data)
        elif filename is None:
            if len(data) > 12000:
                raise ValueError('A text field is too long.')
            fields[name] = data.decode('utf-8')
    return fields, files


@dataclass
class Draft:
    values: dict
    count: int = 2
    images: dict = field(default_factory=dict)


@dataclass
class Response:
    body: str = ''
    status: int = 200
    headers: dict = field(default_factory=dict)


class App:
    def __init__(self):
        os.umask(0o077)
        self.accounts = Accounts(os.environ.get('CAREER_AUTH_DB', str(ROOT / 'accounts.sqlite3')))
        self.store = Store(os.environ.get('CONNECT_DATA_DB', str(ROOT / 'connect-data.sqlite3')))
        self.drafts = {}
        self.preferences = {}

    @staticmethod
    def redirect(location, cookie=None):
        headers = {'Location': location}
        if cookie:
            headers['Set-Cookie'] = cookie
        return Response(status=303, headers=headers)

    @staticmethod
    def candidate_url(candidate, section=''):
        result = '/?' + urlencode({'candidate': candidate})
        if section:
            result += '&' + urlencode({'comment': section}) + '#section-' + quote(section)
        return result

    def preferences_for(self, user):
        return self.preferences.setdefault(user['email'], {
            'path': PATHS[0], 'work': 'Flexible', 'terms': KEYWORDS[0], 'years': 0, 'duties': ''})

    def auth_page(self, signup=False, values=None):
        values = values or {}
        role = values.get('role', 'recruiter')
        radios = ''.join(f'<label class="role"><input type="radio" name="role" value="{v}"'
                         f'{" checked" if v == role else ""}>{v.title()}</label>' for v in ('recruiter', 'employee'))
        name = '<label>Your name' + text_input('name', values.get('name', '')) + '</label>' if signup else ''
        return ('<div class="card auth"><div class="eyebrow">BUILD YOUR NEXT CONNECTION</div>'
                f'<h1>{"Find your people." if signup else "Welcome back."}</h1>'
                '<div class="actions"><a class="button secondary" href="/login">Log in</a>'
                '<a class="button secondary" href="/signup">Sign up</a></div>'
                f'<form method="post" action="/{"signup" if signup else "login"}">'
                f'<fieldset><legend>Choose your account type</legend>{radios}</fieldset>{name}'
                '<label>Email' + text_input('email', values.get('email', ''), 'email') + '</label>'
                '<label>Password<input type="password" name="password" required minlength="12" maxlength="256" '
                f'autocomplete="{"new-password" if signup else "current-password"}"></label>'
                '<p class="hint">Use at least 12 characters. Account type is saved at sign-up.</p>'
                f'<button>{"Create account" if signup else "Log in"}</button></form></div>')

    def draft_for(self, user):
        if user['email'] not in self.drafts:
            profile = self.store.get(user['email'])
            values = {'name': profile.name if profile else user['name'], 'path': profile.path if profile else PATHS[0],
                      'years': str(profile.years) if profile else '0', 'work': profile.work if profile else 'Remote',
                      'skills': profile.skills if profile else '', 'question0': '0', 'question1': '11'}
            draft = Draft(values)
            if profile:
                draft.count = len(profile.answers)
                for i, answer in enumerate(profile.answers):
                    bank = personalized_questions(profile.path, career_template(profile.path))
                    values[f'question{i}'] = str(bank.index(answer.question) if answer.question in bank else PROMPTS.index(answer.question) if answer.question in PROMPTS else 11)
                    values[f'answer{i}'], values[f'url{i}'] = answer.text, answer.url
                    draft.images[i] = answer.image
            self.drafts[user['email']] = draft
        return self.drafts[user['email']]

    def update_draft(self, draft, fields, files):
        draft.values.update({k: v for k, v in fields.items() if k not in ('action', 'custom-path')})
        draft.values['path'] = career_path(fields)
        for i in range(draft.count):
            if f'remove-image{i}' in fields:
                draft.images[i] = ''
            if f'image{i}' in files:
                draft.images[i] = image_data(*files[f'image{i}'])

    @staticmethod
    def profile_from_draft(user, draft):
        v = draft.values
        path = career_path(v)
        name, skills, work = v.get('name', '').strip(), v.get('skills', '').strip(), v.get('work')
        if not name or len(name) > 80 or not skills or len(skills) > 500:
            raise ValueError('Enter a name (up to 80 characters) and skills (up to 500 characters).')
        if work not in WORK:
            raise ValueError('Choose a work arrangement.')
        answers, selected = [], set()
        for i in range(draft.count):
            q = number(v.get(f'question{i}', ''), 0, 11)
            if q in selected:
                raise ValueError('Choose a different question for each answer.')
            selected.add(q)
            text = v.get(f'answer{i}', '').strip()
            if not 20 <= len(text) <= 1500:
                raise ValueError('Each chosen answer needs 20–1500 characters.')
            title = personalized_questions(path, career_template(path))[q]
            answers.append(Answer(title, text, draft.images.get(i, ''), project_url(v.get(f'url{i}', ''))))
        return Profile(user['email'], name, path, number(v.get('years', '')), work, skills, answers)

    def builder(self, user):
        draft = self.draft_for(user)
        v = draft.values
        path = v.get('path') or PATHS[0]
        out = ('<div class="eyebrow">YOUR EMPLOYEE PROFILE</div><h1>Show what you can bring.</h1>'
               '<p>Choose your career path and questions. Add a picture to any answer.</p><div class="grid">'
               '<div class="card"><h2>Build your profile</h2><form method="post" action="/profile" enctype="multipart/form-data">'
               + career_picker(path) +
               '<button class="secondary" name="action" value="customize" formnovalidate>Load personalized questions</button>'
               '<label>Your name' + text_input('name', v.get('name', '')) + '</label>'
               f'<label>Years of experience<input type="number" name="years" min="0" max="60" required value="{e(v.get("years", "0"))}"></label>'
               '<label>Work arrangement' + select('work', WORK, v.get('work')) + '</label>'
               '<label>Skills and tools (comma separated)' + text_input('skills', v.get('skills', '')) + '</label>'
               f'<p class="hint">Examples for this path: {e(career_template(path)["keywords"])}. Paid work, school, volunteering and personal projects all count as examples.</p>'
               f'<h3>Questions for {e(path)}</h3><p class="hint">Choose 1–5 personalized questions. Pictures: PNG, JPEG, WebP or GIF, '
               'up to 5 MB each. Add a link to make a picture clickable.</p>')
        for i in range(draft.count):
            options = ''.join(f'<option value="{q}"{" selected" if v.get(f"question{i}") == str(q) else ""}>'
                              f'{e(title)}</option>'
                              for q, title in enumerate(personalized_questions(path, career_template(path))))
            out += (f'<section class="prompt-card"><label>Question {i + 1}<select name="question{i}">{options}</select></label>'
                    '<label>Your answer' + textarea(f'answer{i}', v.get(f'answer{i}', '')) + '</label>'
                    f'<label>Add or replace picture<input type="file" name="image{i}" accept="image/png,image/jpeg,image/webp,image/gif"></label>')
            if draft.images.get(i):
                out += (f'<img class="photo" alt="Your answer picture" src="{e(draft.images[i])}">'
                        f'<label><input type="checkbox" name="remove-image{i}" value="1">Remove this picture</label>')
            out += '<label>Project link (optional)' + text_input(f'url{i}', v.get(f'url{i}', ''), 'url', False) + '</label>'
            if draft.count > 1:
                out += f'<button class="secondary" name="action" value="remove:{i}" formnovalidate>Remove question</button>'
            out += '</section>'
        if draft.count < 5:
            out += '<button class="secondary" name="action" value="add" formnovalidate>＋ Add a question</button>'
        out += ('<p class="hint">Save to update your preview and make it visible to recruiters on this local app. '
                'Updating clears notes and likes attached to the previous answers.</p>'
                '<button name="action" value="save">Save and preview my profile</button></form></div>'
                '<div class="card"><h2>Your profile preview</h2>')
        profile = self.store.get(user['email'])
        return out + (self.profile_card(profile, user) if profile else '<p>Your answers and pictures will appear here after you save.</p>') + '</div></div>'

    def section(self, profile, user, key, title, text, image='', link='', opened=''):
        out = f'<section class="section" id="section-{e(key)}"><h3>{e(title)}</h3><p class="preserve">{e(text)}</p>'
        if image:
            photo = f'<img class="photo" alt="Picture for {e(title)}" src="{e(image)}">'
            out += (f'<a href="{e(link)}" target="_blank" rel="noopener noreferrer">{photo}'
                    '<p>Open project ↗ (new tab)</p></a>') if link else photo
        elif link:
            out += f'<a href="{e(link)}" target="_blank" rel="noopener noreferrer">Open project ↗ (new tab)</a>'
        if user['role'] == 'recruiter':
            liked = self.store.liked(user['email'], profile.email, key)
            context = hidden('candidate', profile.email) + hidden('section', key)
            label = ('Unlike ' if liked else 'Like and comment on ') + title
            out += (f'<form method="post" action="/feedback">{context}<button class="heart" name="action" value="like" '
                    f'aria-label="{e(label)}" aria-pressed="{str(liked).lower()}">{"♥" if liked else "♡"}</button></form>')
            if key == opened:
                out += (f'<form method="post" action="/feedback">{context}{hidden("action", "comment")}'
                        '<label>Your comment<textarea name="comment" maxlength="500" required autofocus></textarea></label>'
                        f'<button>Save comment</button> <a href="{e(self.candidate_url(profile.email))}">Cancel</a>'
                        '<p class="hint">Private note. Not sent to the candidate.</p></form>')
            for comment in self.store.comments(user['email'], profile.email, key):
                out += (f'<div class="comment"><p>{e(comment["body"])}</p><form method="post" action="/feedback">'
                        f'{context}{hidden("action", "delete-comment")}{hidden("id", comment["id"])}'
                        '<button class="secondary">Delete comment</button></form></div>')
        return out + '</section>'

    def profile_card(self, profile, user, opened=''):
        out = f'<h2>{e(profile.name)}</h2><p>{e(career_template(profile.path)["role"])} · {e(profile.path)}</p>'
        if profile.email.startswith('sample-'):
            out += '<p class="hint">Fictional sample candidate</p>'
        out += self.section(profile, user, 'experience', 'Experience & work preferences',
                            f'{profile.years} years · {profile.work}', opened=opened)
        out += self.section(profile, user, 'skills', 'Skills I bring', profile.skills, opened=opened)
        for i, answer in enumerate(profile.answers):
            out += self.section(profile, user, f'answer{i}', answer.question, answer.text, answer.image, answer.url, opened)
        return out

    @staticmethod
    def score(profile, prefs):
        points = (40 if profile.path.casefold() == prefs['path'].casefold() else 0) + (20 if profile.years >= prefs['years'] else 0)
        points += 20 if prefs['work'] in ('Flexible', profile.work) else 0
        terms = [t.strip() for t in prefs['terms'].split(',') if t.strip()]
        if terms:
            points += int(20 * sum(has_term(profile.excerpt(), t) for t in terms) / len(terms))
        return points * 100 // (100 if terms else 80)

    def recruiter(self, user, query=None, analysis=''):
        query = query or {}
        prefs = self.preferences_for(user)
        out = ('<div class="eyebrow">MAKE A CAREER CONNECTION</div><h1>Find your next great hire.</h1>'
               '<p>Set your requirements and connect over the work that stands out.</p><div class="grid">'
               '<div class="card"><h2>What does your company want?</h2><form method="post" action="/preferences">'
               + career_picker(prefs['path']) +
               f'<label>Minimum years of experience<input name="years" type="number" min="0" max="60" value="{prefs["years"]}" required></label>'
               '<label>Work arrangement' + select('work', ['Flexible'] + WORK, prefs['work']) + '</label>'
               '<label>Relevant keywords' + text_input('terms', prefs['terms'], required=False) + '</label>'
               f'<p class="hint">Suggested for this path: {e(career_template(prefs["path"])["keywords"])}</p>'
               '<label>What will this person do?' + textarea('duties', prefs['duties'], False) + '</label>'
               '<button>Find my matches</button></form><h3>Your shortlist</h3>')
        saved = self.store.shortlist(user['email'])
        out += ''.join(f'<p>{e(name)}</p>' for name in saved) or '<p>No saved candidates yet.</p>'
        out += '</div><div class="card">'
        profiles = sorted(self.store.all(), key=lambda p: self.score(p, prefs), reverse=True)
        if not profiles:
            return out + '<p>No candidates yet.</p></div></div>'
        index = next((i for i, p in enumerate(profiles) if p.email == query.get('candidate')), 0)
        profile = profiles[index]
        out += (f'<p class="hint">{self.score(profile, prefs)}% illustrative match · {index + 1} of {len(profiles)} profiles</p>'
                + self.profile_card(profile, user, query.get('comment', '')))
        out += (f'<div class="actions"><a class="button secondary" href="{e(self.candidate_url(profiles[(index + 1) % len(profiles)].email))}">Next candidate</a>'
                f'<form method="post" action="/feedback">{hidden("candidate", profile.email)}{hidden("action", "save")}'
                '<button>Save candidate</button></form></div><section class="section"><h3>Hiring assistant</h3>'
                '<p class="hint">Scan keywords locally or send profile text and requirements to OpenAI. Pictures are never sent. Human review is required.</p>'
                f'<form method="post" action="/analysis">{hidden("candidate", profile.email)}<div class="actions">'
                '<button class="secondary" name="action" value="local">Local keyword scan</button>'
                '<button name="action" value="ai">Analyze with AI</button></div></form>' + analysis + '</section></div></div>')
        return out

    def analyze_profile(self, user, profile, use_ai):
        prefs, text = self.preferences_for(user), profile.excerpt()
        if not use_ai:
            out = '<h3>Local keyword results</h3><p class="hint">Exact text matching only; no AI model was used. Claims and credentials are not verified.</p>'
            for term in (t.strip() for t in prefs['terms'].split(',') if t.strip()):
                out += f'<p><strong>{e(term)}</strong> — {"Found in the profile" if has_term(text, term) else "Not evidenced in this excerpt"}</p>'
            return out
        result = ai.analyze(prefs, text)
        out = '<h3>AI evidence review</h3><p>' + e(result['summary']) + '</p><h3>Keywords with supporting evidence</h3>'
        for match in result['matches']:
            quote_text = match['evidence']
            evidence = '<mark>' + e(quote_text) + '</mark>' if quote_text and quote_text in text else 'Evidence could not be verified in the profile. Review manually.'
            out += f'<p><strong>{e(match["keyword"])}: </strong>{evidence}</p>'
        for title, key in [('Not evidenced', 'not_evidenced'), ('Suggested interview questions', 'questions')]:
            out += '<h3>' + title + '</h3>' + ''.join(f'<p>{e(item)}</p>' for item in result[key])
        return out

    def home(self, user, query):
        return self.builder(user) if user['role'] == 'employee' else self.recruiter(user, query)

    def handle(self, method, path, query, cookie, fields, files):
        user = self.accounts.current(cookie)
        try:
            if path in ('/signup', '/login'):
                signup = path == '/signup'
                if method == 'GET':
                    return Response(layout(self.auth_page(signup)))
                session_cookie = self.accounts.login(fields, signup, cookie)
                return self.redirect('/', session_cookie)
            if path == '/logout' and method == 'POST':
                return self.redirect('/login', self.accounts.logout(cookie))
            if not user:
                return self.redirect('/login')
            if method == 'GET' and path == '/':
                return Response(layout(self.home(user, query), user))
            if path == '/profile' and method == 'POST':
                if user['role'] != 'employee':
                    return Response(layout('<h1>Employee accounts only.</h1>', user), 403)
                draft = self.draft_for(user)
                self.update_draft(draft, fields, files)
                action = fields.get('action', '')
                if action == 'add' and draft.count < 5:
                    used = {number(draft.values.get(f'question{i}', ''), 0, 11) for i in range(draft.count)}
                    draft.values[f'question{draft.count}'] = str(next(q for q in range(12) if q not in used))
                    draft.count += 1
                elif action.startswith('remove:') and draft.count > 1:
                    removed = number(action[7:], 0, draft.count - 1)
                    for i in range(removed, draft.count - 1):
                        for key in ('question', 'answer', 'url'):
                            draft.values[f'{key}{i}'] = draft.values.get(f'{key}{i + 1}', '')
                        draft.images[i] = draft.images.get(i + 1, '')
                    draft.count -= 1
                    for key in ('question', 'answer', 'url'):
                        draft.values.pop(f'{key}{draft.count}', None)
                    draft.images.pop(draft.count, None)
                elif action == 'save':
                    self.store.save(self.profile_from_draft(user, draft))
                    return Response(layout(self.builder(user), user, 'Profile saved. Recruiters can now see your profile in this local app.'))
                return Response(layout(self.builder(user), user, 'Personalized questions loaded for your career. Your answers and uploaded pictures have been kept; review them against the new questions.'))
            if user['role'] != 'recruiter':
                return Response(layout('<h1>Recruiter accounts only.</h1>', user), 403)
            if path == '/preferences' and method == 'POST':
                if fields.get('work') not in ['Flexible'] + WORK:
                    raise ValueError('Choose a career path and work arrangement.')
                self.preferences[user['email']] = {'path': career_path(fields), 'work': fields['work'],
                    'years': number(fields.get('years', '')), 'terms': fields.get('terms', ''), 'duties': fields.get('duties', '')}
                return self.redirect('/')
            if path in ('/feedback', '/analysis') and method == 'POST':
                target = fields.get('candidate', '')
                profile = self.store.get(target)
                if not profile:
                    raise ValueError('Candidate no longer exists.')
                action, section = fields.get('action'), fields.get('section', '')
                if path == '/analysis':
                    result = self.analyze_profile(user, profile, action == 'ai')
                    return Response(layout(self.recruiter(user, {'candidate': target}, result), user))
                if action == 'save':
                    self.store.save_candidate(user['email'], target)
                    return self.redirect(self.candidate_url(target))
                if section not in ['experience', 'skills'] + [f'answer{i}' for i in range(len(profile.answers))]:
                    raise ValueError('Invalid profile section.')
                if action == 'like':
                    liked = self.store.toggle(user['email'], target, section)
                    return self.redirect(self.candidate_url(target, section if liked else ''))
                if action == 'comment':
                    self.store.comment(user['email'], target, section, fields.get('comment', ''))
                elif action == 'delete-comment':
                    self.store.delete_comment(user['email'], fields.get('id', ''))
                return self.redirect(self.candidate_url(target))
            return Response(layout('<h1>Page not found.</h1><a href="/">Return home</a>', user), 404)
        except (ValueError, KeyError) as error:
            message = str(error) if not isinstance(error, KeyError) else 'A required form field is missing.'
            status = error.status if isinstance(error, AuthError) else 400
            body = self.auth_page(path == '/signup', fields) if not user else self.home(user, query)
            return Response(layout(body, user, message), status)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.dispatch()

    def do_POST(self):
        self.dispatch()

    def dispatch(self):
        try:
            self.connection.settimeout(10)
            port = self.server.server_port
            host = self.headers.get('Host', '')
            if host not in (f'localhost:{port}', f'127.0.0.1:{port}'):
                raise ValueError('Use this app at its localhost address.')
            if self.headers.get('Transfer-Encoding'):
                raise ValueError('Unsupported request encoding.')
            fields, files = {}, {}
            if self.command == 'POST':
                origin = self.headers.get('Origin')
                if origin and origin != f'http://{host}':
                    raise ValueError('Cross-origin request blocked.')
                lengths = self.headers.get_all('Content-Length', [])
                if len(lengths) != 1 or not re.fullmatch(r'\d+', lengths[0]):
                    raise ValueError('Invalid request length.')
                length = int(lengths[0])
                if length > MAX_BODY:
                    raise ValueError('Uploads must total less than 28 MB.')
                body = self.rfile.read(length)
                if len(body) != length:
                    raise ValueError('Incomplete form submission.')
                fields, files = parse_form(self.headers.get('Content-Type', ''), body)
            url = urlsplit(self.path)
            query = dict(parse_qsl(url.query, max_num_fields=30))
            response = self.server.app.handle(self.command, url.path, query, self.headers.get('Cookie', ''), fields, files)
        except (ValueError, UnicodeError, socket.timeout) as error:
            response = Response(layout('<h1>Request could not be completed.</h1><a href="/">Return home</a>', message=str(error)), 400)
        except Exception as error:
            # Do not expose credentials, uploaded content or database details.
            print(f'Request failed: {type(error).__name__}', flush=True)
            response = Response(layout('<h1>Request could not be completed.</h1><a href="/">Return home</a>',
                                       message='Please try again.'), 500)
        body = response.body.encode('utf-8')
        self.send_response(response.status)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        for key, value in response.headers.items():
            self.send_header(key, value)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'none'; style-src 'unsafe-inline'; img-src data:; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
        self.send_header('Connection', 'close')
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass
        self.close_connection = True

    def log_message(self, format, *args):
        pass  # Avoid logging profile identifiers from query strings.


def main():
    port = number(os.environ.get('CONNECT_PORT', '8080'), 1024, 65535)
    server = HTTPServer(('127.0.0.1', port), Handler)
    server.app = App()
    print(f'Connect Python: http://localhost:{port}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        server.app.accounts.db.close()
        server.app.store.db.close()


if __name__ == '__main__':
    main()
