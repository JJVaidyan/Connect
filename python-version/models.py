"""Career templates and SQLite storage for profiles and recruiter notes."""
from dataclasses import dataclass, field
import sqlite3
import os

# Each template has: career path, example role, profile question, suggested skills.
# Keep the first five in their original order for existing sample profiles.
CAREER_TEMPLATES = [
    ('Computer Science', 'Software Engineer',
     'Tell us about software you built and the problem it solved.', 'C++, JavaScript, testing'),
    ('Business', 'Business Analyst',
     'Describe a business problem you analyzed and the outcome.', 'Excel, SQL, financial analysis'),
    ('Engineering', 'Mechanical Engineer',
     'Describe an engineering project and how you tested it.', 'CAD, SolidWorks, prototyping'),
    ('Design', 'Product Designer',
     'Describe a design project and how it helped users.', 'Design, Research, Figma'),
    ('Nursing', 'Registered Nurse',
     'Describe a clinical or training experience showing your patient-care skills. Do not include patient-identifying information.',
     'Patient care, BLS, clinical documentation'),
    ('Retail & Store Operations', 'Retail Associate',
     'How have you helped a customer or kept a store organized? You can use an example from work, volunteering or everyday life.',
     'Customer service, merchandising, inventory'),
    ('Cashier & Checkout', 'Cashier',
     'How would you handle a busy checkout while staying accurate and welcoming?',
     'Cash handling, point of sale, accuracy'),
    ('Customer Service', 'Customer Service Representative',
     'Describe how you helped someone solve a problem or handled a difficult conversation.',
     'Communication, problem solving, customer support'),
    ('Sales', 'Sales Representative',
     'How have you understood someone’s needs and helped them choose a product or service?',
     'Listening, product knowledge, relationship building'),
    ('Food Service & Restaurants', 'Food Service Team Member',
     'Describe how you worked with others to complete tasks during a busy period.',
     'Teamwork, food safety, order accuracy'),
    ('Hospitality & Hotels', 'Guest Services Associate',
     'Tell us about a time you made someone feel welcome or resolved a guest concern.',
     'Guest service, organization, communication'),
    ('Warehouse & Logistics', 'Warehouse Associate',
     'How would you keep orders accurate, organized and safe while working to a deadline?',
     'Order picking, inventory, workplace safety'),
    ('Delivery & Transportation', 'Delivery Associate',
     'Describe how you plan a route, manage your time or handle an unexpected delay.',
     'Route planning, reliability, time management'),
    ('Cleaning & Facilities', 'Facilities Team Member',
     'How do you organize tasks and check that a space is clean, safe and ready for others?',
     'Attention to detail, cleaning procedures, safety'),
    ('Construction', 'Construction Team Member',
     'Describe a hands-on task you completed safely and how you worked with your crew.',
     'Hand tools, teamwork, job-site safety'),
    ('Skilled Trades', 'Trades Apprentice',
     'Describe a repair or hands-on project, the tools you used and how you checked your work.',
     'Troubleshooting, tool use, safety'),
    ('Office & Administrative Support', 'Administrative Assistant',
     'How have you organized information, managed a schedule or helped a team stay on track?',
     'Scheduling, data entry, organization'),
    ('Information Technology', 'IT Support Specialist',
     'Walk us through how you diagnosed a technical problem and helped the person affected.',
     'Troubleshooting, technical support, networking'),
    ('Cybersecurity', 'Security Analyst',
     'Describe a security lab, project or incident and how you identified and reduced risk.',
     'Network security, incident response, risk assessment'),
    ('Data Analytics', 'Data Analyst',
     'Describe a dataset you analyzed, the tools you used and what you learned from it.',
     'SQL, Excel, data visualization'),
    ('Electrical Engineering', 'Electrical Engineer',
     'Describe a circuit or electrical system you designed or tested and explain the results.',
     'Circuit design, testing, electronics'),
    ('Civil Engineering', 'Civil Engineer',
     'Describe an infrastructure or structural project and how you considered safety and design constraints.',
     'AutoCAD, structural analysis, project planning'),
    ('Computer Engineering', 'Computer Engineer',
     'Describe a hardware or embedded-systems project and how you tested the hardware and software together.',
     'Embedded systems, C++, digital logic'),
    ('Finance', 'Financial Analyst',
     'Describe how you evaluated financial information and explained your findings.',
     'Financial analysis, budgeting, Excel'),
    ('Accounting', 'Accounting Associate',
     'Describe how you kept records accurate, reconciled information or found an error.',
     'Bookkeeping, reconciliation, spreadsheets'),
    ('Marketing', 'Marketing Coordinator',
     'Describe a campaign or content project, who it was for and how you measured its impact.',
     'Content creation, market research, analytics'),
    ('Human Resources', 'HR Coordinator',
     'Describe how you helped organize a people-related process while respecting privacy.',
     'Coordination, communication, record keeping'),
    ('Project Management', 'Project Coordinator',
     'Describe how you planned a project, coordinated tasks and responded when plans changed.',
     'Planning, coordination, stakeholder communication'),
    ('Education & Tutoring', 'Tutor',
     'Describe how you helped someone understand something difficult and adapted your explanation.',
     'Teaching, patience, communication'),
    ('Healthcare Support', 'Healthcare Support Team Member',
     'Describe how you supported someone with care and attention. Do not include patient-identifying information.',
     'Communication, documentation, patient support'),
]

PATHS = [template[0] for template in CAREER_TEMPLATES]
ROLES = [template[1] for template in CAREER_TEMPLATES]
CAREER_QUESTIONS = [template[2] for template in CAREER_TEMPLATES]
KEYWORDS = [template[3] for template in CAREER_TEMPLATES]
PROMPTS = [
    'Why are you the right person for this job?', 'Tell us about a project you are proud of.',
    'What is a difficult problem you solved?', 'How have you helped a team succeed?',
    'What is something you recently learned?', 'What accomplishment best shows your impact?',
    'What excites you about this career?', 'What skill would you bring to our team?',
    'How did you use feedback to improve your work?', 'What would you like to learn in your next role?',
    'When did you take initiative?', 'Career-specific project or experience',
]

# One realistic situation per path makes the question bank relevant to the work.
CAREER_SCENARIOS = dict(zip(PATHS, [
    'debugging a software feature that fails for some users',
    'turning incomplete business information into a useful recommendation',
    'testing a design that did not meet its performance target',
    'improving a design after users struggled with it',
    'communicating a patient-care concern to the appropriate team member',
    'helping a customer find an item while keeping the store organized',
    'handling a checkout discrepancy during a busy shift',
    'helping a frustrated customer reach a practical solution',
    'understanding a customer’s needs without pressuring them',
    'keeping orders accurate during a busy restaurant shift',
    'resolving a guest concern while coordinating with coworkers',
    'finding an inventory or order-picking error before shipment',
    'responding to a route delay while keeping deliveries organized',
    'prioritizing cleaning tasks when several spaces need attention',
    'spotting a job-site hazard and communicating it to the crew',
    'troubleshooting a repair while following safe work practices',
    'handling competing schedules and an urgent administrative request',
    'helping someone troubleshoot a device or network problem',
    'investigating suspicious activity in a practice security environment',
    'checking a dataset for errors before presenting findings',
    'troubleshooting a circuit that does not behave as expected',
    'responding to a design constraint on an infrastructure project',
    'diagnosing a problem involving both hardware and software',
    'explaining a financial result when the underlying assumptions change',
    'finding and resolving a discrepancy in financial records',
    'improving a campaign that is not reaching its intended audience',
    'coordinating a people-related request while respecting privacy',
    'adjusting a project plan after a deadline or requirement changes',
    'adapting an explanation when a learner is struggling',
    'supporting someone while protecting privacy and following your role’s procedures',
]))


def personalized_questions(path, template):
    """Twelve selectable prompts, using the chosen career and its suggested skills."""
    skills = [skill.strip() for skill in template['keywords'].split(',')]
    first = skills[0] if skills else 'a relevant skill'
    second = skills[1] if len(skills) > 1 else 'communication'
    scenario = CAREER_SCENARIOS.get(template.get('base', path),
                                   f'solving a practical problem in {path}')
    return [
        f'Why are you a good fit for a role in {path}?',
        f'Describe a {path} project or task where you used {first}. What was the outcome?',
        f'How would you approach {scenario}?',
        f'How have you worked with others to complete a task relevant to {path}?',
        f'How did you learn or practice {first}? You can use work, school or personal experience.',
        f'What result or improvement best shows your contribution to {path}?',
        f'What interests you about working in {path}?',
        f'How would you bring {second} to a team working in {path}?',
        f'Describe feedback that helped you improve work relevant to {path}.',
        f'Which skill would you like to develop next for {path}, and how would you learn it?',
        f'How do you check accuracy, safety or quality when completing a {path} task?',
        template['question'],
    ]

@dataclass
class Answer:
    question: str
    text: str
    image: str = ''
    url: str = ''

@dataclass
class Profile:
    email: str
    name: str
    path: str
    years: int
    work: str
    skills: str
    answers: list = field(default_factory=list)

    def excerpt(self):
        text = f'{self.path}. {self.years} years. {self.work}. Skills: {self.skills}'
        return text + ''.join(f'\n{a.question} {a.text}' for a in self.answers)

class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        os.chmod(path, 0o600)
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS profiles(email TEXT PRIMARY KEY,name TEXT,path TEXT,years INTEGER,work TEXT,skills TEXT);
            CREATE TABLE IF NOT EXISTS answers(email TEXT,position INTEGER,question TEXT,answer TEXT,image TEXT,url TEXT,PRIMARY KEY(email,position));
            CREATE TABLE IF NOT EXISTS likes(actor TEXT,target TEXT,section TEXT,PRIMARY KEY(actor,target,section));
            CREATE TABLE IF NOT EXISTS comments(id INTEGER PRIMARY KEY,actor TEXT,target TEXT,section TEXT,body TEXT);
            CREATE TABLE IF NOT EXISTS saved(actor TEXT,target TEXT,PRIMARY KEY(actor,target));
        ''')
        if not self.db.execute('SELECT count(*) FROM profiles').fetchone()[0]:
            names = ['Alex Morgan', 'Riley Chen', 'Drew Patel', 'Jordan Lee', 'Jamie Brooks']
            for i, path in enumerate(PATHS[:len(names)]):
                self.save(Profile(f'sample-{i}@example.test', names[i], path, i + 2,
                    'Hybrid' if i % 2 else 'Remote', KEYWORDS[i],
                    [Answer(PROMPTS[0], f'I bring practical experience in {KEYWORDS[i]} and enjoy solving problems with a team.')]))

    def get(self, email):
        row = self.db.execute('SELECT * FROM profiles WHERE email=?', (email,)).fetchone()
        if not row:
            return None
        answers = [Answer(r['question'], r['answer'], r['image'], r['url']) for r in
                   self.db.execute('SELECT * FROM answers WHERE email=? ORDER BY position', (email,))]
        return Profile(row['email'], row['name'], row['path'], row['years'], row['work'], row['skills'], answers)

    def all(self):
        return [self.get(r[0]) for r in self.db.execute('SELECT email FROM profiles ORDER BY name').fetchall()]

    def save(self, profile):
        p = profile
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO profiles VALUES (?,?,?,?,?,?)',
                            (p.email, p.name, p.path, p.years, p.work, p.skills))
            self.db.execute('DELETE FROM answers WHERE email=?', (p.email,))
            self.db.executemany('INSERT INTO answers VALUES (?,?,?,?,?,?)',
                [(p.email, i, a.question, a.text, a.image, a.url) for i, a in enumerate(p.answers)])
            self.db.execute('DELETE FROM likes WHERE target=?', (p.email,))
            self.db.execute('DELETE FROM comments WHERE target=?', (p.email,))

    def liked(self, actor, target, section):
        return bool(self.db.execute('SELECT 1 FROM likes WHERE actor=? AND target=? AND section=?',
                                   (actor, target, section)).fetchone())

    def toggle(self, actor, target, section):
        with self.db:
            if self.liked(actor, target, section):
                self.db.execute('DELETE FROM likes WHERE actor=? AND target=? AND section=?', (actor, target, section))
                return False
            self.db.execute('INSERT INTO likes VALUES (?,?,?)', (actor, target, section))
            return True

    def comments(self, actor, target, section):
        return self.db.execute('SELECT id,body FROM comments WHERE actor=? AND target=? AND section=? ORDER BY id',
                               (actor, target, section)).fetchall()

    def comment(self, actor, target, section, text):
        if not 1 <= len(text.strip()) <= 500:
            raise ValueError('Comments must contain 1–500 characters.')
        with self.db:
            self.db.execute('INSERT INTO comments(actor,target,section,body) VALUES (?,?,?,?)',
                            (actor, target, section, text.strip()))

    def delete_comment(self, actor, comment_id):
        with self.db:
            self.db.execute('DELETE FROM comments WHERE actor=? AND id=?', (actor, comment_id))

    def save_candidate(self, actor, target):
        with self.db:
            self.db.execute('INSERT OR IGNORE INTO saved VALUES (?,?)', (actor, target))

    def shortlist(self, actor):
        return [r[0] for r in self.db.execute('SELECT p.name FROM saved s JOIN profiles p ON p.email=s.target WHERE s.actor=?', (actor,))]
