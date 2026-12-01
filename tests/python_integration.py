"""Test harness only; the application itself is entirely C++."""
import base64
import http.cookiejar
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

PORT=8081
BASE=f'http://localhost:{PORT}'

def client():
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

def request(c,path,fields=None,expected=200,files=None,headers=None):
    head={'Origin':BASE}
    if files is not None:
        boundary='----ConnectCppIntegrationBoundary'
        data=b''
        for name,value in (fields or {}).items():
            data+=f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
        for name,(filename,kind,body) in files.items():
            data+=f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="{filename}"\r\nContent-Type: {kind}\r\n\r\n'.encode()+body+b'\r\n'
        data+=f'--{boundary}--\r\n'.encode()
        head['Content-Type']=f'multipart/form-data; boundary={boundary}'
    elif fields is not None:
        data=urllib.parse.urlencode(fields).encode()
        head['Content-Type']='application/x-www-form-urlencoded'
    else:
        data=None
    head.update(headers or {})
    req=urllib.request.Request(BASE+path,data=data,headers=head)
    try:
        response=c.open(req,timeout=10)
    except urllib.error.HTTPError as error:
        response=error
    body=response.read().decode()
    assert response.code==expected,(path,response.code,body[:200])
    assert '<script' not in body.lower()
    assert 'script-src' not in body
    return body

with tempfile.TemporaryDirectory(prefix='connect-cpp-tests-') as directory:
    auth=str(Path(directory)/'auth.sqlite3')
    data=str(Path(directory)/'data.sqlite3')
    env={**os.environ,'CONNECT_PORT':str(PORT),'CAREER_AUTH_DB':auth,'CONNECT_DATA_DB':data}
    env.pop('OPENAI_API_KEY',None)
    process=subprocess.Popen([sys.executable,str(Path(__file__).resolve().parents[1]/'python-version'/'app.py')],cwd=directory,env=env)
    try:
        anonymous=client()
        for _ in range(30):
            try:
                assert 'Welcome back.' in request(anonymous,'/')
                break
            except OSError:
                time.sleep(.1)
        else: raise AssertionError('Server did not start')
        employee=client()
        employee_fields=dict(name='Python Employee',email='employee@example.test',password='a-long-test-password',role='employee')
        assert 'Build your profile' in request(employee,'/signup',employee_fields)
        profile=dict(name='Python Employee',path='Computer Science',years='2',work='Remote',skills='C++, SQL',question0='0',answer0='I use C++ to build useful software and document the results.',url0='https://example.com/project',question1='11',answer1='I designed an application to solve a practical scheduling problem.',url1='',action='save')
        png=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j2WQAAAAASUVORK5CYII=')
        saved=request(employee,'/profile',profile,files={'image0':('project.png','image/png',png)})
        assert 'Profile saved.' in saved and 'data:image/png;base64,' in saved and 'https://example.com/project' in saved
        profile['action']='add'
        added=request(employee,'/profile',profile,files={})
        assert 'Question 3' in added
        profile['action']='remove:2'
        removed=request(employee,'/profile',profile,files={})
        assert 'Question 3' not in removed and 'data:image/png;base64,' in removed
        profile['action']='save'
        bad={**profile,'url0':'javascript:alert(1)'}
        assert 'Use a full http://' in request(employee,'/profile',bad,400,files={})
        request(employee,'/profile',profile,files={})
        recruiter=client()
        assert 'Find your next great hire.' in request(recruiter,'/signup',dict(name='Python Recruiter',email='recruiter@example.test',password='a-long-test-password',role='recruiter'))
        target='employee@example.test'
        view=request(recruiter,'/?candidate='+urllib.parse.quote(target))
        assert 'Python Employee' in view and 'data:image/png;base64,' in view
        liked=request(recruiter,'/feedback',dict(candidate=target,section='answer0',action='like'))
        assert 'Your comment' in liked and 'aria-pressed="true"' in liked
        comment=request(recruiter,'/feedback',dict(candidate=target,section='answer0',action='comment',comment='Great C++ project!'))
        assert 'Great C++ project!' in comment
        local=request(recruiter,'/analysis',dict(candidate=target,action='local'))
        assert 'Local keyword results' in local and 'Found in the profile' in local
        assert 'Live AI is not connected' in request(recruiter,'/analysis',dict(candidate=target,action='ai'),400)
        request(employee,'/analysis',dict(candidate=target,action='local'),403)
        request(recruiter,'/profile',profile,403,files={})
        request(recruiter,'/logout',{},400,headers={'Origin':'https://example.com'})
        with sqlite3.connect(data) as db:
            assert db.execute('SELECT count(*) FROM answers WHERE email=?',(target,)).fetchone()[0]==2
            assert db.execute('SELECT count(*) FROM comments').fetchone()[0]==1
            assert db.execute('SELECT count(*) FROM likes').fetchone()[0]==1
        assert 'Welcome back.' in request(recruiter,'/logout',{})
        assert 'Find your next great hire.' in request(recruiter,'/login',dict(email='recruiter@example.test',password='a-long-test-password',role='recruiter'))
        print('PASS: Python server-rendered pages without JS; accounts and roles; profile creation; image upload and project link; question add/remove; SQLite persistence; likes, comments, keyword scan, AI configuration errors, unsafe-link and cross-origin rejection; logout/login.')
    finally:
        process.terminate()
        process.wait()
