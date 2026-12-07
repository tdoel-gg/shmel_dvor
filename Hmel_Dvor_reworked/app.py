"""Local educational demo. Python 3.10+, standard library only."""
import os, sqlite3, json, secrets, hashlib, hmac, time, threading, argparse
from pathlib import Path
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from http.cookies import SimpleCookie
BASE=Path(__file__).parent
ITERATION=1
DB=Path(os.environ.get('HMEL_DB',str(BASE/'data'/'shop.db')))
SESS={}; LOCK=threading.Lock()
STAGES={'pickup':['Ожидает обработки','Подтверждён','Готов к выдаче','Получен'],'delivery':['Ожидает обработки','Подтверждён','Подготовлен','Передан в доставку','Доставляется','Доставлен'],'b2b':['Ожидает обработки','Подтверждён','Счёт выставлен','Готов к выдаче','Получен']}
def now(): return time.strftime('%Y-%m-%d %H:%M:%S',time.localtime())
def pw(s,salt=None):
 salt=salt or secrets.token_hex(16); return salt+':'+hashlib.pbkdf2_hmac('sha256',s.encode(),salt.encode(),120000).hex()
def conn():
 c=sqlite3.connect(DB,timeout=10); c.row_factory=sqlite3.Row;c.execute('PRAGMA foreign_keys=ON');c.create_function('casefold',1,lambda v: str(v or '').casefold(),deterministic=True);return c
def init():
 DB.parent.mkdir(parents=True,exist_ok=True)
 with conn() as c:
  c.executescript('''CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,email TEXT UNIQUE,name TEXT,password TEXT,role TEXT DEFAULT 'buyer',partner INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY,name TEXT,style TEXT,brewery TEXT,country TEXT,abv REAL,price INTEGER,wholesale INTEGER,stock INTEGER,minimum INTEGER,description TEXT,rating REAL,color TEXT);
CREATE TABLE IF NOT EXISTS favorites(user_id INTEGER REFERENCES users(id),product_id INTEGER REFERENCES products(id),PRIMARY KEY(user_id,product_id));
CREATE TABLE IF NOT EXISTS applications(id INTEGER PRIMARY KEY,user_id INTEGER REFERENCES users(id),company TEXT,inn TEXT,contact TEXT,created TEXT,status TEXT DEFAULT 'Новая');
CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY,user_id INTEGER REFERENCES users(id),guest_key TEXT,request_key TEXT UNIQUE,kind TEXT,name TEXT,contact TEXT,address TEXT,method TEXT,total INTEGER,status TEXT,created TEXT,payment TEXT,invoice TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS items(order_id INTEGER REFERENCES orders(id),product_id INTEGER REFERENCES products(id),name TEXT,qty INTEGER,price INTEGER);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,product_id INTEGER,actor TEXT,detail TEXT,created TEXT);
CREATE TABLE IF NOT EXISTS reviews(id INTEGER PRIMARY KEY,product_id INTEGER REFERENCES products(id),name TEXT,rating INTEGER,body TEXT);
CREATE TABLE IF NOT EXISTS categories(name TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS breweries(name TEXT PRIMARY KEY);''')
  if "user_id" not in {r[1] for r in c.execute("PRAGMA table_info(reviews)")}:
   c.execute("ALTER TABLE reviews ADD COLUMN user_id INTEGER REFERENCES users(id)")
  c.execute("CREATE UNIQUE INDEX IF NOT EXISTS reviews_user_product ON reviews(user_id, product_id)")
  if c.execute('SELECT COUNT(*) FROM users').fetchone()[0]==0:
   for e,n,r,p in [('admin@demo.local','Администратор','admin',0),('manager@demo.local','Менеджер','manager',0),('logist@demo.local','Логист','logist',0),('buyer@demo.local','Покупатель','buyer',0),('partner@demo.local','Партнёр','buyer',1)]:c.execute('INSERT INTO users(email,name,password,role,partner) VALUES(?,?,?,?,?)',(e,n,pw('Demo1234'),r,p))
  if c.execute('SELECT COUNT(*) FROM products').fetchone()[0]==0:
   data=[('Северный ветер','IPA','Север','Россия',6.2,320,240,40,6,'Цитрусовый профиль, хвойные и тропические ноты.',4.8,'#da9a3e'),('Тихий берег','Лагер','Берег','Россия',4.5,210,150,60,6,'Светлый солодовый профиль и чистое послевкусие.',4.5,'#88a99a'),('Чёрный лес','Стаут','Лес','Россия',7.0,380,290,24,6,'Профиль тёмного солода, кофе и какао.',4.7,'#5e6464'),('Ягодный сад','Сауэр','Сад','Россия',5.0,340,260,18,6,'Ягодный аромат и выраженная кислотность.',4.6,'#a85d68'),('Золотой час','Пейл-эль','Север','Россия',5.4,290,220,35,6,'Сбалансированный солодовый и цитрусовый профиль.',4.4,'#c7a64e'),('Белая волна','Пшеничное','Берег','Россия',4.9,250,185,0,6,'Мягкий пшеничный профиль.',4.3,'#8ba8bc'),('Медный город','Пейл-эль','Медный','Россия',5.8,310,230,25,6,'Карамельные и травянистые ноты.',4.6,'#b57650'),('Сумерки','Стаут','Лес','Россия',8.1,420,310,15,6,'Насыщенный тёмный солодовый профиль.',4.9,'#82759b'),('Морской бриз','IPA','Берег','Россия',6.5,350,270,30,6,'Хвойно-цитрусовый аромат.',4.7,'#4e8d92'),('Лесная тропа','Лагер','Лес','Россия',4.7,230,170,22,6,'Лёгкий солодовый профиль.',4.4,'#879558')]
   c.executemany('INSERT INTO products(name,style,brewery,country,abv,price,wholesale,stock,minimum,description,rating,color) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',data)
   c.execute('INSERT INTO categories SELECT DISTINCT style FROM products');c.execute('INSERT INTO breweries SELECT DISTINCT brewery FROM products')
   # No fabricated customer reviews are inserted into the public catalog.
   c.execute('UPDATE products SET rating=0')
  c.execute("DELETE FROM reviews WHERE name='Демо-пользователь' AND body='Пример отзыва для проверки отображения карточки.'")
  c.execute('UPDATE products SET rating=COALESCE((SELECT AVG(rating) FROM reviews WHERE product_id=products.id AND user_id IS NOT NULL),0)')
def rows(c,q,args=()):return [dict(x) for x in c.execute(q,args)]
class Err(Exception):
 def __init__(self,msg,status=400):self.msg=msg;self.status=status
class Handler(BaseHTTPRequestHandler):
 def log_message(self,*a):pass
 def session(self):
  cookie=SimpleCookie(self.headers.get('Cookie',''));sid=cookie.get('sid_i4');key=sid.value if sid else ''
  with LOCK:
   if key not in SESS:key=secrets.token_urlsafe(32);SESS[key]={'age':False,'uid':None}
  self.sid=key;return SESS[key]
 def respond(self,obj,status=200,ctype='application/json; charset=utf-8'):
  b=json.dumps(obj,ensure_ascii=False).encode() if not isinstance(obj,bytes) else obj
  self.send_response(status);self.send_header('Content-Type',ctype);self.send_header('Content-Length',str(len(b)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Set-Cookie',f'sid_i4={self.sid}; HttpOnly; SameSite=Strict; Path=/');self.end_headers();self.wfile.write(b)
 def do_GET(self):self.handle_req('GET')
 def do_POST(self):self.handle_req('POST')
 def handle_req(self,method):
  s=self.session();u=urlparse(self.path);path=u.path
  try:
   if not path.startswith('/api/'):
    f={'/':'index.html','/style.css':'style.css','/app.js':'app.js'}.get(path)
    if not f:raise Err('Не найдено',404)
    return self.respond((BASE/'static'/f).read_bytes(),ctype={'index.html':'text/html; charset=utf-8','style.css':'text/css; charset=utf-8','app.js':'text/javascript; charset=utf-8'}[f])
   data={}
   if method=='POST':
    origin=self.headers.get('Origin');host=self.headers.get('Host');
    if origin and urlparse(origin).netloc!=host:raise Err('Недопустимый источник',403)
    n=int(self.headers.get('Content-Length',0));
    if n>100000:raise Err('Слишком большой запрос',413)
    data=json.loads(self.rfile.read(n) or b'{}')
    if not isinstance(data,dict):raise Err('Неверные данные')
   with conn() as c:
    result=self.api(c,s,path[5:],method,data,parse_qs(u.query))
   self.respond(result)
  except Err as e:self.respond({'error':e.msg},e.status)
  except (ValueError,TypeError,KeyError,sqlite3.IntegrityError) as e:self.respond({'error':'Проверьте введённые данные'},400)
  except Exception as e: print('ERROR',repr(e));self.respond({'error':'Ошибка сервера'},500)
 def api(self,c,s,p,m,d,q):
  user=c.execute('SELECT id,email,name,role,partner FROM users WHERE id=?',(s['uid'],)).fetchone();user=dict(user) if user else None
  role=user['role'] if user else 'guest';uid=user['id'] if user else None
  def require(*roles):
   if role not in roles:raise Err('Недостаточно прав',403)
  def txt(k,limit=250):
   v=str(d.get(k,'')).strip();
   if not v or len(v)>limit:raise Err('Заполните поле: '+k)
   return v
  if p=='health':return {'status':'ok','database':c.execute('SELECT 1').fetchone()[0]}
  if p=='diagnostics':
   require('admin');return {'iteration':ITERATION,'integrity':c.execute('PRAGMA integrity_check').fetchone()[0],'products':c.execute('SELECT COUNT(*) FROM products').fetchone()[0],'orders':c.execute('SELECT COUNT(*) FROM orders').fetchone()[0],'applications':c.execute('SELECT COUNT(*) FROM applications').fetchone()[0],'users':c.execute('SELECT COUNT(*) FROM users').fetchone()[0]}
  if p=='session':return {'age':s['age'],'user':user}
  if p=='age' and m=='POST':s['age']=d.get('confirm') is True;return {'age':s['age']}
  if not s['age']:raise Err('Подтвердите возраст 18+',403)
  if p=='login' and m=='POST':
   a=c.execute('SELECT * FROM users WHERE email=?',(txt('email').lower(),)).fetchone()
   if not a or not hmac.compare_digest(a['password'],pw(txt('password'),a['password'].split(':')[0])):raise Err('Неверный логин или пароль',401)
   s['uid']=a['id'];return {'ok':True}
  if p=='logout' and m=='POST':s['uid']=None;return {'ok':True}
  if p=='register' and m=='POST':
   email=txt('email').lower();password=txt('password');name=txt('name')
   if '@' not in email or len(password)<8:raise Err('Укажите email и пароль от 8 символов')
   if c.execute('SELECT 1 FROM users WHERE email=?',(email,)).fetchone():raise Err('Email уже зарегистрирован')
   s['uid']=c.execute('INSERT INTO users(email,name,password) VALUES(?,?,?)',(email,name,pw(password))).lastrowid;return {'ok':True}
  if p=='products' and m=='GET':
   wholesale=q.get('wholesale',['0'])[0]=='1'
   if wholesale and not (user and role=='buyer' and user['partner']):raise Err('Требуется подтверждение B2B',403)
   fields='id,name,style,brewery,country,abv,price,stock,description,rating,color,minimum'+(',wholesale' if wholesale or role=='admin' else '')
   ids=q.get('ids',[''])[0]
   if ids:
    selected=[int(x) for x in ids.split(',') if x];selected=selected[:100]
    result=rows(c,'SELECT '+fields+' FROM products WHERE id IN ('+','.join('?' for _ in selected)+') ORDER BY id',selected) if selected else []
   else:result=rows(c,'SELECT '+fields+' FROM products ORDER BY id')
   return {'products':result,'categories':rows(c,'SELECT * FROM categories ORDER BY name'),'breweries':rows(c,'SELECT * FROM breweries ORDER BY name')}
  if p=='catalog' and m=='GET':
   def param(k,default=''):return q.get(k,[default])[0]
   page=int(param('page','1'));size=int(param('pageSize','6'))
   if page<1 or page>100000 or not 1<=size<=50:raise Err('Некорректная страница или размер страницы')
   where=[];args=[]
   for k in ('style','brewery','country'):
    if param(k):where.append(k+' = ?');args.append(param(k))
   for k,col,op in [('abvMin','abv','>='),('abvMax','abv','<='),('min','price','>='),('max','price','<=')]:
    if param(k):
     val=float(param(k))
     if not 0<=val<=100000000:raise Err('Некорректный диапазон')
     where.append(col+' '+op+' ?');args.append(val)
   if param('stock')=='1':where.append('stock > 0')
   if param('search'):
    where.append('instr(casefold(name),?) > 0');args.append(param('search').casefold()[:250])
   sort={'default':'id ASC','low':'price ASC,id ASC','high':'price DESC,id ASC','rating':'rating DESC,id ASC'}.get(param('sort','default'))
   if not sort:raise Err('Некорректная сортировка')
   cond=' WHERE '+' AND '.join(where) if where else ''
   total=c.execute('SELECT COUNT(*) FROM products'+cond,args).fetchone()[0]
   result=rows(c,'SELECT id,name,style,brewery,country,abv,price,stock,description,rating,color,minimum FROM products'+cond+' ORDER BY '+sort+' LIMIT ? OFFSET ?',args+[size,(page-1)*size])
   return {'products':result,'page':page,'pageSize':size,'total':total,'totalPages':(total+size-1)//size,'categories':rows(c,'SELECT * FROM categories ORDER BY name'),'breweries':rows(c,'SELECT * FROM breweries ORDER BY name'),'countries':[r[0] for r in c.execute('SELECT DISTINCT country FROM products ORDER BY country')]}
  if p in ('reviews','review-status'):
   i=int(d['id'] if m=='POST' else q.get('id',['0'])[0])
   if not c.execute('SELECT 1 FROM products WHERE id=?',(i,)).fetchone():raise Err('Товар не найден',404)
   def eligibility():
    if role!='buyer':return False,'Войдите как покупатель, чтобы оставить отзыв.'
    if c.execute('SELECT 1 FROM reviews WHERE product_id=? AND user_id=?',(i,uid)).fetchone():return False,'Вы уже оставили отзыв на этот товар.'
    purchased=c.execute("SELECT 1 FROM orders o JOIN items it ON it.order_id=o.id WHERE o.user_id=? AND o.kind='b2c' AND o.status IN ('Получен','Доставлен') AND it.product_id=? AND it.qty>0 LIMIT 1",(uid,i)).fetchone()
    return (True,'') if purchased else (False,'Отзыв доступен только после получения этого товара.')
   if p=='review-status' and m=='GET':
    ok,reason=eligibility();return {'allowed':ok,'reason':reason}
   if p=='reviews' and m=='GET':return rows(c,'SELECT name,rating,body FROM reviews WHERE product_id=? AND user_id IS NOT NULL ORDER BY id DESC',(i,))
   if p=='reviews' and m=='POST':
    require('buyer');c.execute('BEGIN IMMEDIATE');ok,reason=eligibility()
    if not ok:raise Err(reason,409 if 'уже' in reason else 403)
    rating=d.get('rating');body=txt('body',1000)
    if type(rating) is not int or not 1<=rating<=5:raise Err('Оценка должна быть целым числом от 1 до 5')
    c.execute('INSERT INTO reviews(product_id,user_id,name,rating,body) VALUES(?,?,?,?,?)',(i,uid,user['name'],rating,body))
    c.execute('UPDATE products SET rating=(SELECT AVG(rating) FROM reviews WHERE product_id=? AND user_id IS NOT NULL) WHERE id=?',(i,i))
    return {'ok':True}
   raise Err('Метод не поддерживается',405)
  if p=='favorites':
   require('buyer')
   if m=='POST':
    i=int(d['id']);a=c.execute('SELECT 1 FROM favorites WHERE user_id=? AND product_id=?',(uid,i)).fetchone()
    if a:c.execute('DELETE FROM favorites WHERE user_id=? AND product_id=?',(uid,i))
    else:c.execute('INSERT INTO favorites VALUES(?,?)',(uid,i))
   return rows(c,'SELECT product_id FROM favorites WHERE user_id=?',(uid,))
  if p=='applications':
   if m=='GET':
    if role=='manager':return rows(c,'SELECT a.*,u.email FROM applications a JOIN users u ON a.user_id=u.id ORDER BY a.id DESC')
    require('buyer');return rows(c,'SELECT * FROM applications WHERE user_id=? ORDER BY id DESC',(uid,))
   require('buyer');company=txt('company');inn=txt('inn');contact=txt('contact')
   if not inn.isdigit() or len(inn) not in (10,12):raise Err('ИНН: 10 или 12 цифр')
   if user['partner'] or c.execute("SELECT 1 FROM applications WHERE user_id=? AND status='Новая'",(uid,)).fetchone():raise Err('Доступ уже есть или заявка ожидает обработки')
   c.execute('INSERT INTO applications(user_id,company,inn,contact,created) VALUES(?,?,?,?,?)',(uid,company,inn,contact,now()));return {'ok':True}
  if p=='application-status' and m=='POST':
   require('manager');c.execute('BEGIN IMMEDIATE');a=c.execute('SELECT * FROM applications WHERE id=?',(int(d['id']),)).fetchone();status=txt('status')
   if not a or a['status']!='Новая' or status not in ('Одобрена','Отклонена'):raise Err('Недопустимое решение')
   c.execute('UPDATE applications SET status=? WHERE id=?',(status,a['id']));
   if status=='Одобрена':c.execute('UPDATE users SET partner=1 WHERE id=?',(a['user_id'],))
   return {'ok':True}
  if p=='orders' and m=='GET':
   require('manager','logist','buyer','guest')
   if role=='manager':order=rows(c,'SELECT * FROM orders ORDER BY id DESC')
   elif role=='logist':order=rows(c,"SELECT * FROM orders WHERE status IN ('Подготовлен','Передан в доставку','Доставляется','Доставлен','Готов к выдаче','Получен') ORDER BY id DESC")
   elif uid:order=rows(c,'SELECT * FROM orders WHERE user_id=? ORDER BY id DESC',(uid,))
   else:order=rows(c,'SELECT * FROM orders WHERE guest_key=? AND user_id IS NULL ORDER BY id DESC',(self.sid,))
   for o in order:o['items']=rows(c,'SELECT name,qty,price FROM items WHERE order_id=?',(o['id'],));o.pop('guest_key',None);o.pop('request_key',None)
   return order
  if p=='orders' and m=='POST':
   require('buyer','guest');kind=d.get('kind','b2c');method=txt('method');key=txt('request_key');name=txt('name');contact=txt('contact');address=str(d.get('address','')).strip()[:250]
   if kind not in ('b2c','b2b') or method not in ('pickup','delivery','b2b') or (kind=='b2b')!=(method=='b2b'):raise Err('Неверный способ получения')
   if kind=='b2b' and not (user and user['partner']):raise Err('Нет оптового доступа',403)
   if method=='delivery' and not address:raise Err('Укажите адрес получения')
   if kind=='b2c' and d.get('payment')!='success':raise Err('Операция отклонена; заказ не создан')
   c.execute('BEGIN IMMEDIATE');existing=c.execute('SELECT id,user_id,guest_key FROM orders WHERE request_key=?',(key,)).fetchone()
   if existing:
    if (uid and existing['user_id']==uid) or existing['guest_key']==self.sid:return {'id':existing['id'],'duplicate':True}
    raise Err('Неверный ключ')
   basket=d.get('items');
   if not isinstance(basket,list) or not basket or len(basket)>100:raise Err('Корзина пуста')
   merged={}
   for i in basket:
    pid=int(i['id']);qty=int(i['qty']);
    if qty<=0:raise Err('Количество должно быть положительным')
    merged[pid]=merged.get(pid,0)+qty
   total=0;items=[]
   for pid,qty in merged.items():
    a=c.execute('SELECT * FROM products WHERE id=?',(pid,)).fetchone()
    if not a or qty>a['stock']:raise Err('Недостаточно остатка')
    if kind=='b2b' and qty<a['minimum']:raise Err('Минимальная партия: '+str(a['minimum']))
    price=a['wholesale'] if kind=='b2b' else a['price'];total+=price*qty;items.append((pid,a['name'],qty,price))
   oid=c.execute('INSERT INTO orders(user_id,guest_key,request_key,kind,name,contact,address,method,total,status,created,payment) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',(uid,self.sid,key,kind,name,contact,address,method,total,'Ожидает обработки',now(),'Не оплачено')).lastrowid
   for pid,n,qty,price in items:
    c.execute('INSERT INTO items VALUES(?,?,?,?,?)',(oid,pid,n,qty,price));c.execute('UPDATE products SET stock=stock-? WHERE id=?',(qty,pid))
   return {'id':oid,'total':total}
  if p=='order-status' and m=='POST':
   require('manager','logist');c.execute('BEGIN IMMEDIATE');a=c.execute('SELECT * FROM orders WHERE id=?',(int(d['id']),)).fetchone()
   if not a:raise Err('Заказ не найден',404)
   stages=STAGES[a['method']];target=txt('status')
   if a['status'] not in stages:raise Err('Заказ закрыт',409)
   idx=stages.index(a['status'])
   if idx+1>=len(stages) or stages[idx+1]!=target:raise Err('Недопустимый переход')
   manager_limit=2 if a['method']!='b2b' else 3
   if role=='manager' and idx>=manager_limit or role=='logist' and idx<manager_limit:raise Err('Недостаточно прав',403)
   inv='HD-'+str(a['id']).zfill(5) if target=='Счёт выставлен' else a['invoice'];c.execute('UPDATE orders SET status=?,invoice=? WHERE id=?',(target,inv,a['id']));return {'ok':True}
  if p=='order-cancel' and m=='POST':
   require('manager');c.execute('BEGIN IMMEDIATE');a=c.execute('SELECT * FROM orders WHERE id=?',(int(d['id']),)).fetchone()
   if not a:raise Err('Заказ не найден',404)
   if a['status'] not in ('Ожидает обработки','Подтверждён','Счёт выставлен'):raise Err('Отмена возможна только до передачи логисту',409)
   reason=txt('reason')
   for item in c.execute('SELECT product_id,qty FROM items WHERE order_id=?',(a['id'],)).fetchall():c.execute('UPDATE products SET stock=stock+? WHERE id=?',(item['qty'],item['product_id']))
   c.execute('UPDATE orders SET status=?,payment=? WHERE id=?',('Отменён','Отмена: '+reason,a['id']));return {'ok':True}
  if p=='product-save' and m=='POST':
   require('admin');name=txt('name');style=txt('style');brew=txt('brewery');country=txt('country');desc=txt('description',2000);abv=float(d['abv']);price=int(d['price']);wh=int(d['wholesale']);stock=int(d['stock']);minimum=int(d['minimum']);
   if min(price,wh,stock,abv)<0 or not 1<=minimum<=1000 or abv>100:raise Err('Некорректная цена, остаток, крепость или партия')
   c.execute('INSERT OR IGNORE INTO categories VALUES(?)',(style,));c.execute('INSERT OR IGNORE INTO breweries VALUES(?)',(brew,));pid=int(d.get('id') or 0);vals=(name,style,brew,country,abv,price,wh,stock,minimum,desc)
   if pid:
    old=c.execute('SELECT * FROM products WHERE id=?',(pid,)).fetchone();
    if not old:raise Err('Товар не найден')
    c.execute('UPDATE products SET name=?,style=?,brewery=?,country=?,abv=?,price=?,wholesale=?,stock=?,minimum=?,description=? WHERE id=?',vals+(pid,));detail=f"Цена {old['price']} → {price}; остаток {old['stock']} → {stock}; опт {old['wholesale']} → {wh}"
   else:pid=c.execute("INSERT INTO products(name,style,brewery,country,abv,price,wholesale,stock,minimum,description,rating,color) VALUES(?,?,?,?,?,?,?,?,?,?,0,'#a59d7c')",vals).lastrowid;detail='Создан товар'
   c.execute('INSERT INTO audit(product_id,actor,detail,created) VALUES(?,?,?,?)',(pid,user['name'],detail,now()));return {'ok':True}
  if p=='dictionary' and m=='POST':
   require('admin');table={'style':'categories','brewery':'breweries'}.get(d.get('type'))
   if not table:raise Err('Неизвестный справочник')
   c.execute('INSERT OR IGNORE INTO '+table+' VALUES(?)',(txt('name'),));return {'ok':True}
  if p=='audit':require('admin');return rows(c,'SELECT * FROM audit ORDER BY id DESC')
  if p=='users' and m=='GET':require('admin');return rows(c,'SELECT id,name,email,role,partner FROM users')
  if p=='user-role' and m=='POST':
   require('admin');r=txt('role');i=int(d['id']);
   if i==uid or r not in ('buyer','admin','manager','logist'):raise Err('Нельзя изменить свою роль')
   if not c.execute('SELECT 1 FROM users WHERE id=?',(i,)).fetchone():raise Err('Пользователь не найден',404)
   c.execute("UPDATE users SET role=?,partner=CASE WHEN ?='buyer' AND role='buyer' THEN partner ELSE 0 END WHERE id=?",(r,r,i));return {'ok':True}
  raise Err('Не найдено',404)
if __name__=='__main__':
 parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=8004);args=parser.parse_args();init();print(f'Хмельной Двор: http://127.0.0.1:{args.port}',flush=True);ThreadingHTTPServer(('127.0.0.1',args.port),Handler).serve_forever()
