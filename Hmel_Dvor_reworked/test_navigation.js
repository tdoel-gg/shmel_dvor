// Run with Node.js. Tests routing and menus against a minimal DOM stub; not a browser test.
const vm=require('node:vm'),fs=require('node:fs'),assert=require('node:assert/strict');
const nodes=new Map();const context=vm.createContext({console,localStorage:{getItem:()=>null},document:{querySelector:s=>{if(!nodes.has(s))nodes.set(s,{});return nodes.get(s)}},window:{addEventListener:()=>{}},location:{hash:''}});
const code=fs.readFileSync(__dirname+'/static/app.js','utf8').split("window.addEventListener('hashchange'")[0];vm.runInContext(code,context);
let count=0;
for(const [role,allowed,defaultRoute] of [['admin',['products','dict','users','audit','diagnostics'],'staff/products'],['manager',['orders','applications'],'staff/orders'],['logist',['orders'],'staff/orders']]){
  const user={role,name:role};context.location.hash='#b2b';context.testUser=user;
  vm.runInContext('session={user:testUser,age:true};header()',context);
  const nav=nodes.get('#nav').innerHTML;
  for(const tab of ['products','dict','users','audit','diagnostics','orders','applications','articles']){
    assert.equal(nav.includes('href="#staff/'+tab+'"'),allowed.includes(tab));count++;
    assert.equal(vm.runInContext(`resolveRoute('staff/${tab}',testUser)`,context),allowed.includes(tab)?'staff/'+tab:defaultRoute);count++;
  }
  for(const route of ['home','catalog','cart','favorites','account','b2b','contacts','blog','product/1','staff']){
    assert.equal(vm.runInContext(`resolveRoute('${route}',testUser)`,context),defaultRoute);count++;
    assert.ok(!nav.includes('href="#'+route+'"'));count++;
  }
  assert.ok(nodes.get('#actions').innerHTML.includes('Выйти'));count++;
  assert.ok(!nodes.get('#footerNav').innerHTML.includes('href='));count++;
}
for(const user of [null,{role:'buyer',name:'Покупатель'},{role:'buyer',name:'Партнёр',partner:1}]){
 context.testUser=user;context.location.hash='#catalog';vm.runInContext('session={user:testUser,age:true};header()',context);
 for(const route of ['home','catalog','cart','favorites','account','b2b','contacts','product/1']){assert.equal(vm.runInContext(`resolveRoute('${route}',testUser)`,context),route);count++;}
 for(const route of ['staff','staff/orders','staff/users']){assert.equal(vm.runInContext(`resolveRoute('${route}',testUser)`,context),'account');count++;}
 assert.equal(vm.runInContext("resolveRoute('blog',testUser)",context),'home');count++;
 assert.ok(!nodes.get('#nav').innerHTML.includes('staff/'));count++;
}
vm.runInContext('contacts()',context);
const contacts=nodes.get('#app').innerHTML;
for(const value of ['Телефон','Электронная почта','Адрес','info@hmel-dvor.example']){assert.ok(contacts.includes(value));count++;}
assert.ok(!contacts.includes('href="#b2b"'));count++;
assert.equal(vm.runInContext('CATALOG_PAGE_SIZE',context),6);count++;
console.log(`PASS: ${count} проверок маршрутов и меню (DOM stub).`);
