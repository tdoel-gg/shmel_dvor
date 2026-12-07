"""Run: python test_app.py. Uses a disposable DB, does not alter demo data."""
import tempfile, subprocess, sys, os, time, urllib.request, urllib.error, http.cookiejar, json, sqlite3, socket
from pathlib import Path
ROOT=Path(__file__).parent
with socket.socket() as sock:
 sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
url=f'http://127.0.0.1:{port}/api/'
count=0
class Client:
 def __init__(self):self.opener=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
 def call(self,p,d=None,status=200):
  global count
  req=urllib.request.Request(url+p,data=None if d is None else json.dumps(d).encode(),headers={'Content-Type':'application/json'})
  try:
   with self.opener.open(req,timeout=5) as r:code=r.status;body=json.load(r)
  except urllib.error.HTTPError as e:code=e.code;body=json.load(e)
  assert code==status,(p,code,status,body);count+=1;return body
 def login(self,role):self.call('age',{'confirm':True});self.call('login',{'email':role+'@demo.local','password':'Demo1234'})
with tempfile.TemporaryDirectory() as td:
 db=Path(td)/'test.db';p=subprocess.Popen([sys.executable,str(ROOT/'app.py'),'--port',str(port)],env={**os.environ,'HMEL_DB':str(db)},stdout=subprocess.DEVNULL)
 try:
  for i in range(50):
   try:urllib.request.urlopen(url+'health',timeout=.5).close();break
   except OSError:time.sleep(.1)
  g=Client();g.call('products',status=403);g.call('age',{'confirm':False});g.call('products',status=403);g.call('age',{'confirm':True});items=g.call('products')['products'];assert len(items)==10 and 'wholesale' not in items[0];g.call('products?wholesale=1',status=403);g.call('reviews?id=1');g.call('users',status=403)
  order={'name':'Тест','contact':'test@example.test','method':'pickup','kind':'b2c','payment':'fail','request_key':'test-order','items':[{'id':1,'qty':2}]};g.call('orders',order,status=400);assert g.call('orders')==[];order['payment']='success';order['items'][0]['qty']=999;g.call('orders',order,status=400);order['items'][0]['qty']=2;oid=g.call('orders',order)['id'];assert g.call('orders',order)['duplicate'];assert g.call('products')['products'][0]['stock']==38;assert g.call('orders')[0]['total']==640
  b=Client();b.login('buyer');assert b.call('orders')==[];b.call('favorites',{'id':1});assert b.call('favorites')[0]['product_id']==1;b.call('favorites',{'id':1});assert not b.call('favorites');b.call('applications',{'company':'Demo','inn':'0000000000','contact':'demo@example.test'});b.call('applications',{'company':'Demo','inn':'0000000000','contact':'demo@example.test'},status=400);assert b.call('applications')[0]['status']=='Новая';b.call('products?wholesale=1',status=403)
  m=Client();m.login('manager');a=m.call('applications')[0];m.call('application-status',{'id':a['id'],'status':'Одобрена'});assert b.call('session')['user']['partner']==1;assert b.call('products?wholesale=1')['products'][0]['wholesale']==240
  m.call('order-status',{'id':oid,'status':'Получен'},status=400);m.call('order-status',{'id':oid,'status':'Подтверждён'});m.call('order-status',{'id':oid,'status':'Готов к выдаче'});m.call('order-status',{'id':oid,'status':'Получен'},status=403)
  l=Client();l.login('logist');assert l.call('orders')[0]['id']==oid;l.call('order-status',{'id':oid,'status':'Получен'});assert g.call('orders')[0]['status']=='Получен';l.call('applications',status=403)
  wh={'name':'Демо','contact':'demo@example.test','method':'b2b','kind':'b2b','request_key':'wh-order','items':[{'id':1,'qty':1}]};b.call('orders',wh,status=400);wh['items'][0]['qty']=6;wid=b.call('orders',wh)['id'];m.call('order-status',{'id':wid,'status':'Подтверждён'});m.call('order-status',{'id':wid,'status':'Счёт выставлен'});assert b.call('orders')[0]['invoice'].startswith('HD-');assert b.call('orders')[0]['total']==1440
  admin=Client();admin.login('admin');pr=admin.call('products')['products'][0];pr['price']=333;pr['stock']=15;admin.call('product-save',pr);assert g.call('products')['products'][0]['price']==333;assert admin.call('audit')[0]['product_id']==1;pr['price']=-1;admin.call('product-save',pr,status=400);m.call('product-save',pr,status=403);pr['price']=100;pr['id']=0;pr['name']='Тестовая позиция';admin.call('product-save',pr);assert len(g.call('products')['products'])==11;admin.call('dictionary',{'type':'style','name':'Тест'});assert {'name':'Тест'} in admin.call('products')['categories'];admin.call('article-save',{'title':'Тест','body':'Текст'},status=404);g.call('articles',status=404);admin.call('articles',status=404);u=admin.call('users');assert len(u)==5
  new=Client();new.call('age',{'confirm':True});new.call('register',{'name':'Тест','email':'new@example.test','password':'password123'});assert new.call('session')['user']['role']=='buyer';new.call('logout',{});assert new.call('session')['user'] is None
  g.call('diagnostics',status=403);diag=admin.call('diagnostics');assert diag['integrity']=='ok' and diag['orders']==2
  # Regression checks for teacher feedback: server-side query + separation of duties.
  for forbidden in ('orders','applications'):
   admin.call(forbidden,status=403)
  for actor in (admin,b,g):
   actor.call('order-status',{'id':wid,'status':'Готов к выдаче'},status=403)
   actor.call('application-status',{'id':a['id'],'status':'Одобрена'},status=403)
  l.call('order-status',{'id':wid,'status':'Готов к выдаче'},status=403)
  l.call('application-status',{'id':a['id'],'status':'Одобрена'},status=403)
  l.call('product-save',pr,status=403);m.call('users',status=403);l.call('users',status=403)
  b.call('user-role',{'id':1,'role':'logist'},status=403);admin.call('user-role',{'id':1,'role':'logist'},status=400)
  admin.call('orders',order,status=403);m.call('orders',order,status=403);l.call('orders',order,status=403)
  p1=g.call('catalog?page=1&pageSize=4');p2=g.call('catalog?page=2&pageSize=4');p3=g.call('catalog?page=3&pageSize=4')
  assert (p1['total'],p1['totalPages'],len(p1['products']),len(p3['products']))==(11,3,4,3)
  assert not ({p['id'] for p in p1['products']}&{p['id'] for p in p2['products']})
  six1=g.call('catalog');six2=g.call('catalog?page=2&pageSize=6')
  assert (six1['pageSize'],six1['totalPages'],len(six1['products']),len(six2['products']))==(6,2,6,5)
  assert not ({x['id'] for x in six1['products']} & {x['id'] for x in six2['products']})
  partner=Client();partner.login('partner');assert partner.call('session')['user']['partner']==1;partner.call('products?wholesale=1')
  assert all('wholesale' not in p for p in p1['products'])
  assert g.call('catalog?page=4&pageSize=4')['products']==[]
  assert g.call('catalog?style=IPA')['total']==3
  assert g.call('catalog?search='+urllib.parse.quote('СЕВЕРНЫЙ'))['total']==1
  assert g.call('catalog?stock=1&style='+urllib.parse.quote('Пшеничное'))['total']==0
  price=g.call('catalog?sort=low&min=200&max=350&pageSize=50')['products'];assert all(200<=x['price']<=350 for x in price);assert [x['price'] for x in price]==sorted(x['price'] for x in price)
  assert g.call('catalog?search='+urllib.parse.quote("' OR 1=1 --"))['total']==0
  for query in ('page=0','pageSize=51','page=abc','sort=bad','min=-1'):
   g.call('catalog?'+query,status=400)
  assert len(g.call('products?ids=1,2')['products'])==2
  order['request_key']='cancel-example';order['items'][0]['qty']=1;before=g.call('products?ids=1')['products'][0]['stock'];cid=g.call('orders',order)['id']
  assert g.call('products?ids=1')['products'][0]['stock']==before-1
  for actor in (admin,l,b,g):actor.call('order-cancel',{'id':cid,'reason':'тест'},status=403)
  m.call('order-cancel',{'id':cid,'reason':'тест'});assert g.call('products?ids=1')['products'][0]['stock']==before
  m.call('order-cancel',{'id':cid,'reason':'повтор'},status=409);m.call('order-status',{'id':cid,'status':'Подтверждён'},status=409)
  m.call('order-cancel',{'id':oid,'reason':'уже получен'},status=409)
  assert g.call('products?ids=1')['products'][0]['stock']==before
  # Verified reviews: only the account that received a retail order can publish.
  review={'id':2,'rating':5,'body':'Проверка отзыва'}
  for actor in (g,admin,m,l):actor.call('reviews',review,status=403)
  assert not b.call('review-status?id=2')['allowed'];b.call('reviews',review,status=403)
  order.update(request_key='review-order',items=[{'id':2,'qty':1}],payment='success')
  rid=b.call('orders',order)['id'];assert not b.call('review-status?id=2')['allowed'];b.call('reviews',review,status=403)
  m.call('order-status',{'id':rid,'status':'Подтверждён'});m.call('order-status',{'id':rid,'status':'Готов к выдаче'});b.call('reviews',review,status=403)
  l.call('order-status',{'id':rid,'status':'Получен'});assert b.call('review-status?id=2')['allowed'];assert not partner.call('review-status?id=2')['allowed'];partner.call('reviews',review,status=403)
  b.call('reviews',{**review,'rating':6},status=400);b.call('reviews',{**review,'rating':4.5},status=400);b.call('reviews',{**review,'body':' '},status=400)
  b.call('reviews',review);assert b.call('reviews?id=2')[0]['rating']==5;assert b.call('products?ids=2')['products'][0]['rating']==5
  assert not b.call('review-status?id=2')['allowed'];b.call('reviews',review,status=409);b.call('reviews',{**review,'id':3},status=403)
  order.update(request_key='review-cancelled',items=[{'id':3,'qty':1}]);cancelled=b.call('orders',order)['id'];m.call('order-cancel',{'id':cancelled,'reason':'тест'});b.call('reviews',{**review,'id':3},status=403)
  assert b.call('reviews?id=3')==[]
  backup=Path(td)/'backup.db'
  with sqlite3.connect(db) as src,sqlite3.connect(backup) as dst:src.backup(dst)
  with sqlite3.connect(backup) as dst:assert dst.execute('PRAGMA integrity_check').fetchone()[0]=='ok';assert dst.execute('SELECT COUNT(*) FROM orders').fetchone()[0]==5
  print(f'PASS: {count} HTTP-проверок и проверка целостности резервной копии.')
 finally:p.terminate();p.wait(timeout=5)
