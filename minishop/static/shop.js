'use strict';
const $ = selector => document.querySelector(selector);
const money = value => new Intl.NumberFormat('en-IN', {style:'currency', currency:'INR', maximumFractionDigits:0}).format(value);
const tones = ['#ba916a','#343432','#555452','#ece5d7','#303e50','#503728','#b4ccdb','#bcbab8','#af9b86','#696b50'];
const styling = [
  'Relaxed through the shoulders. Pair with an ivory vest and wide espresso trousers.',
  'An oversized shape. Wear with olive cargo trousers and low-top trainers.',
  'Tailored through the chest. Finish with a white shirt and polished black shoes.',
  'Regular fit. Pair with pleated stone trousers and tan loafers.',
  'Boxy fit. Layer over a plain white tee with light-wash jeans.',
  'Relaxed fit. Layer over a tonal roll neck with charcoal trousers.',
  'Easy fit. Roll the cuffs and wear with cream trousers and suede shoes.',
  'Oversized fit. Balance with wide parachute trousers and tonal trainers.',
  'Relaxed tailoring. Wear with an open white shirt and brown loafers.',
  'Straight fit. Wear open over white cotton with dark jeans and boots.'
];
const drawer = $('#drawer'), content = $('#content'), actions = $('#actions');
let looks = [], accessories = [], current = 0, size, cart, busy = false;
let saved = new Set();
try { saved = new Set(JSON.parse(localStorage.getItem('minishop.looks') || '[]')); } catch {}

function element(tag, text, cls) {
  const el = document.createElement(tag);
  if (text != null) el.textContent = text;
  if (cls) el.className = cls;
  return el;
}
function button(label, action, cls) {
  const el = element('button', label, cls);
  el.onclick = action;
  return el;
}
function photo(item) {
  const image = new Image();
  image.alt = item.name;
  image.draggable = false;
  image.src = item.image;
  return image;
}
async function request(path, body) {
  const response = await fetch('/api/' + path, {
    method: body === undefined ? 'GET' : 'POST',
    headers: {'Content-Type':'application/json','X-MiniShop-Request':'1'},
    body: JSON.stringify(body), signal:AbortSignal.timeout(30000)
  });
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Please check the quantity and try again.');
  return data;
}
function updateCart(data) {
  cart = data;
  $('#count').textContent = data.item_count;
}
function favoriteState() {
  $('#save').setAttribute('aria-pressed', saved.has(looks[current].id));
  $('#saved').classList.toggle('marked', looks.some(item => saved.has(item.id)));
}
function select(index) {
  current = (index + looks.length) % looks.length;
  const product = looks[current];
  size = undefined;
  $('#selection').textContent = '';
  $('#number').textContent = String(current+1).padStart(2,'0');
  for (const field of ['name','colour','description']) $('#'+field).textContent = product[field];
  $('#price').textContent = money(product.price);
  $('#fit').textContent = styling[current];
  $('#swatch').style.backgroundColor = tones[current];
  favoriteState();
  const strip = $('#strip');
  const models = $('#models').children;
  const half = Math.floor(looks.length/2);
  for (let i=0; i<looks.length; i++) {
    const offset = (i-current+looks.length+half)%looks.length-half;
    const model = models[i];
    model.dataset.position = Math.max(-2,Math.min(2,offset));
    model.tabIndex = -1;
    model.setAttribute('aria-hidden', Math.abs(offset)>1);
    if (i===current) strip.children[i].setAttribute('aria-current','true');
    else strip.children[i].removeAttribute('aria-current');
  }
  const thumb = strip.children[current];
  strip.scrollTo({left:strip.scrollLeft + thumb.getBoundingClientRect().left - strip.getBoundingClientRect().left - (strip.clientWidth-thumb.clientWidth)/2,
    behavior:matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth'});
  const sizes = $('#sizes');
  sizes.replaceChildren();
  for (const label of Object.keys(product.sizes)) {
    const control = button(label, () => {
      size = label;
      for (const child of sizes.children) child.setAttribute('aria-pressed',child===control);
      $('#selection').textContent = '';
    });
    control.setAttribute('aria-pressed','false');
    sizes.append(control);
  }
}
function setupGallery() {
  $('#models').replaceChildren();
  $('#strip').replaceChildren();
  looks.forEach((item,i) => {
    const model = button('', () => select(i),'model');
    const thumb = button('', () => select(i),'thumb');
    model.append(photo(item));
    thumb.append(photo(item));
    thumb.setAttribute('aria-label','Look '+(i+1)+', '+item.name);
    $('#models').append(model);
    $('#strip').append(thumb);
  });
  select(0);
}
$('#previous').onclick = () => select(current-1);
$('#next').onclick = () => select(current+1);
$('#stage').onkeydown = e => {
  if (['ArrowRight','ArrowLeft'].includes(e.key)) {
    e.preventDefault();
    select(current+(e.key==='ArrowRight'?1:-1));
  }
};
let start, suppressClick = false;
$('#stage').onpointerdown = e => {
  suppressClick = false;
  if (e.isPrimary && !e.target.closest('.circle')) start = [e.clientX,e.clientY];
};
$('#stage').onpointercancel = () => { start = null; };
$('#stage').onpointerup = e => {
  if (!start || !e.isPrimary) return;
  const x = e.clientX-start[0], y = e.clientY-start[1];
  start = null;
  if (Math.abs(x)>35 && Math.abs(x)>Math.abs(y)*1.2) {
    suppressClick = true;
    select(current+(x<0?1:-1));
  }
};
$('#stage').addEventListener('click',e => {
  if(suppressClick && e.detail) { e.stopPropagation(); suppressClick=false; }
},true);
$('#save').onclick = () => {
  const id = looks[current].id;
  if(saved.has(id)) saved.delete(id); else saved.add(id);
  try { localStorage.setItem('minishop.looks', JSON.stringify([...saved])); } catch {}
  favoriteState();
};
function openDrawer(title) {
  $('#title').textContent = title;
  $('#notice').textContent = '';
  actions.replaceChildren();
  content.replaceChildren();
  if(!drawer.open) drawer.showModal();
  content.scrollTop = 0;
}
function closeDrawer() { if(!busy) drawer.close(); }
$('#close').onclick = closeDrawer;
drawer.oncancel = e => { if(busy) e.preventDefault(); };
drawer.onclick = e => { if(e.target===drawer && e.clientX<drawer.getBoundingClientRect().left) closeDrawer(); };
function catalog(onlySaved=false) {
  openDrawer(onlySaved?'Saved looks':'Collection');
  const grid = element('div',null,'catalog');
  looks.forEach((item,i) => {
    if(onlySaved && !saved.has(item.id)) return;
    const tile = button('', () => {
      closeDrawer(); select(i);
      $('#stage').scrollIntoView({block:'center'});
    });
    tile.append(photo(item),element('strong',item.name),element('p',money(item.price),'muted'));
    grid.append(tile);
  });
  if (!grid.childElementCount) content.append(element('p','Tap the heart on a look to save it here.'));
  content.append(grid);
}
$('#collection').onclick = () => catalog();
$('#saved').onclick = () => catalog(true);
$('#looks').onclick = () => $('.intro').scrollIntoView({block:'start'});
$('#guide').onclick = () => {
  openDrawer('Size guide');
  content.append(element('p','Men’s body measurements in inches. For a looser fit, choose the next size up.','muted'));
  for(const row of [['Size','Chest','Waist'],['XS','34','28'],['S','36','30'],['M','38','32'],['L','40','34'],['XL','42','36']]) {
    const line = element('div',null,'row');
    line.append(...row.map(value=>element('span',value)));
    content.append(line);
  }
};
function lineFor(item) {
  const line = element('article',null,'line');
  const box = element('div');
  if(item.size) line.append(photo(item));
  box.append(element('strong',item.name),element('small',item.size ? item.colour+' · '+item.size+' · '+money(item.price) : money(item.price)));
  line.append(box);
  content.append(line);
  return box;
}
$('#extras').onclick = () => {
  openDrawer('Accessories');
  for(const item of accessories) {
    const box = lineFor(item);
    box.append(button('Add to Cart',()=>mutate('cart/add',{product_id:item.id,quantity:1}),'under'));
  }
};
function cartView(receipt) {
  openDrawer(receipt?'Order confirmed':'Your cart');
  const data = receipt || cart;
  if(receipt) content.append(element('p',receipt.message),element('p','Order '+receipt.order_id,'muted'));
  if(!data.items.length) content.append(element('p','Your cart is empty. Explore the collection to get started.'));
  for(const item of data.items) {
    const box = lineFor(item);
    const row = element('div',null,'row');
    if(receipt) row.append(element('span','Qty '+item.quantity));
    else {
      const change = quantity => mutate('cart/update',{product_id:item.id,quantity});
      const qty = element('div',null,'qty');
      const minus = button('−',()=>change(item.quantity-1));
      const plus = button('+',()=>change(item.quantity+1));
      minus.setAttribute('aria-label','Decrease quantity');
      plus.setAttribute('aria-label','Increase quantity');
      minus.disabled = item.quantity<=1;
      plus.disabled = item.quantity>=10;
      qty.append(minus,element('span',item.quantity),plus);
      row.append(qty,button('Remove',()=>mutate('cart/remove',{product_id:item.id}),'under'));
    }
    row.append(element('strong',money(item.subtotal)));
    box.append(row);
  }
  if(data.items.length) {
    const total = element('div',null,'row');
    total.append(element('span','Total'),element('strong',money(data.total)));
    actions.append(total);
    if(!receipt) actions.append(element('p','Simulated order · No payment required','muted'),
      button('Simulated checkout',()=>mutate('checkout',{}),'primary'));
  }
  actions.append(button('Continue shopping',closeDrawer,'secondary'));
}
async function mutate(path,body) {
  if(busy) return;
  busy = true;
  const status = drawer.open ? $('#notice') : $('#selection');
  status.textContent = 'Updating…';
  const locked = [...document.querySelectorAll('button:enabled')];
  locked.forEach(b=>b.disabled=true);
  try {
    const result = await request(path,body);
    const receipt = path==='checkout' ? result : null;
    updateCart(receipt ? {items:[],total:0,item_count:0} : result);
    status.textContent = '';
    cartView(receipt);
  } catch(error) {
    const uncertain = error instanceof TypeError || error.name==='TimeoutError';
    const message = uncertain ? 'Request interrupted. Check your cart before retrying.' : error.message;
    try {
      updateCart(await request('cart'));
      if(drawer.open && path!=='cart/add') cartView();
    } catch {}
    status.textContent = message;
  } finally {
    busy=false;
    locked.forEach(b=>b.disabled=false);
  }
}
function addLook() {
  if(!size) {
    $('#selection').textContent = 'Choose a size to continue.';
    $('#sizes button').focus();
    return;
  }
  mutate('cart/add',{product_id:looks[current].sizes[size],quantity:1});
}
$('#buy').onclick = $('#add').onclick = addLook;
$('#bag').onclick = async () => {
  openDrawer('Your cart');
  content.append(element('p','Loading cart…'));
  try {
    updateCart(await request('cart'));
    if(drawer.open && $('#title').textContent==='Your cart') cartView();
  } catch {
    if(!drawer.open || $('#title').textContent!=='Your cart') return;
    content.replaceChildren(element('p','Cart unavailable. Please try again.'),button('Retry',$('#bag').onclick,'under'));
  }
};
async function init() {
  $('#loading').hidden=false;
  $('#failure').hidden=true;
  document.querySelectorAll('header button').forEach(b=>b.disabled=true);
  try {
    const [fashion,classic,session] = await Promise.all([request('products?collection=menswear'),request('products'),request('cart')]);
    looks = fashion.products;
    if(looks.length!==10 || !looks.every(p=>p.sizes)) throw new Error('Collection incomplete');
    accessories=classic.products;
    updateCart(session);
    $('main').hidden=false;
    setupGallery();
    document.querySelectorAll('header button').forEach(b=>b.disabled=false);
  } catch {
    $('main').hidden=true;
    $('#failure').hidden=false;
  } finally { $('#loading').hidden=true; }
}
$('#retry').onclick=init;
init();
