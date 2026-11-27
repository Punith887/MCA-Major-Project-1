const money = value => new Intl.NumberFormat('en-IN', {style: 'currency', currency: 'INR', maximumFractionDigits: 0}).format(value);
const message = document.querySelector('#message');
let busy = false;
let currentCart = {items: []};
async function api(path, body) {
  const started = performance.now();
  const response = await fetch('/api/' + path, {
    method: body === undefined ? 'GET' : 'POST',
    headers: {'Content-Type': 'application/json', 'X-MiniShop-Request': '1'},
    ...(body === undefined ? {} : {body: JSON.stringify(body)})
  });
  const data = await response.json();
  if (!response.ok) {
    const detail = typeof data.detail === 'string' ? data.detail : 'Invalid request. Check product and quantity.';
    const timing = path === 'checkout' ? ` (${Math.round(performance.now() - started)} ms)` : '';
    throw new Error(detail + timing);
  }
  return data;
}
function buttons() {
  document.querySelectorAll('button').forEach(b => {
    b.disabled = busy || b.dataset.limit === 'true' || (b.id === 'checkout' && !currentCart.items.length);
  });
}
async function act(work) {
  if (busy) return;
  busy = true; buttons(); message.textContent = 'Working…'; message.className = '';
  try { message.textContent = await work(); }
  catch (error) { message.textContent = error.message || 'Connection failed. Please retry.'; message.className = 'error'; }
  finally { busy = false; buttons(); }
}
function element(tag, text, parent) {
  const node = document.createElement(tag); node.textContent = text; parent.append(node); return node;
}
function renderCart(cart) {
  currentCart = cart;
  document.querySelector('#count').textContent = cart.item_count;
  document.querySelector('#total').textContent = money(cart.total);
  const list = document.querySelector('#cart-items'); list.replaceChildren();
  if (!cart.items.length) list.textContent = 'Your cart is empty. Find something you love above.';
  for (const item of cart.items) {
    const row = element('div', '', list); row.className = 'cart-row';
    element('strong', `${item.name} · ${money(item.subtotal)}`, row);
    const controls = element('div', '', row); controls.className = 'quantity';
    for (const [label, action, quantity] of [['−', 'update', item.quantity - 1], ['+', 'update', item.quantity + 1], ['Remove', 'remove', 0]]) {
      const b = element('button', label, controls);
      b.setAttribute('aria-label', `${label === '−' ? 'Decrease quantity of' : label === '+' ? 'Increase quantity of' : 'Remove'} ${item.name}`);
      b.dataset.limit = String(action === 'update' && (quantity < 1 || quantity > 10));
      b.addEventListener('click', () => act(async () => {
        renderCart(await api('cart/' + action, {product_id: item.id, ...(action === 'update' ? {quantity} : {})}));
        return 'Cart updated.';
      }));
      if (label === '−') element('span', item.quantity, controls);
    }
  }
  buttons();
}
document.querySelector('#checkout').addEventListener('click', () => act(async () => {
  const order = await api('checkout', {});
  renderCart({items: [], item_count: 0, total: 0});
  const confirmation = document.querySelector('#confirmation'); confirmation.hidden = false;
  confirmation.textContent = `${order.message} Order ${order.order_id} · ${order.item_count} items · ${money(order.total)}.`;
  confirmation.focus(); return 'Order confirmed!';
}));
act(async () => {
  const catalog = await api('products'); renderCart(await api('cart'));
  const products = document.querySelector('#products'); products.replaceChildren();
  for (const product of catalog.products) {
    const card = element('article', '', products);
    const image = element('img', '', card); image.src = product.image; image.alt = product.name + ' illustration'; image.width = 320; image.height = 240;
    element('h2', product.name, card); element('p', money(product.price), card).className = 'price';
    for (const label of ['Add to Cart', 'Buy Now']) {
      const b = element('button', label, card); b.className = label === 'Buy Now' ? 'secondary' : '';
      b.addEventListener('click', () => act(async () => {
        renderCart(await api('cart/add', {product_id: product.id, quantity: 1}));
        document.querySelector('#confirmation').hidden = true;
        if (label === 'Buy Now') document.querySelector('#cart').scrollIntoView({behavior: 'smooth'});
        return `${product.name} added to your cart.`;
      }));
    }
  }
  return 'Welcome! Your cart is ready.';
});
