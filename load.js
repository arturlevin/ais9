import http from 'k6/http';
import { check, sleep } from 'k6';
import { Trend } from 'k6/metrics';

const base = 'http://gateway:8000';
const headers = { 'Content-Type': 'application/json' };
const login = new Trend('login_ms', true);
const catalog = new Trend('catalog_ms', true);
const order = new Trend('order_ms', true);

export const options = {
  vus: 1,
  stages: [
    { duration: '30s', target: 20 },
    { duration: '30s', target: 50 },
    { duration: '40s', target: 50 },
    { duration: '20s', target: 0 },
  ],
  summaryTrendStats: ['avg', 'med', 'p(95)', 'p(99)', 'max'],
  thresholds: { http_req_failed: ['rate<0.01'], checks: ['rate==1'] },
};

// Отдельная учётная запись для каждого прогона.
export function setup() {
  const account = JSON.stringify({login: 'load' + Date.now(), password: String(Math.random())});
  if (http.post(base + '/auth/register', account, {headers}).status !== 200) throw Error('register');
  return account;
}

export default function (account) {
  const auth = http.post(base + '/auth/login', account, {headers});
  login.add(auth.timings.duration);
  if (!check(auth, {login: r => r.status === 200 && !!r.json('token')})) return sleep(1);
  const h = {...headers, Authorization: 'Bearer ' + auth.json('token')};
  const items = http.get(base + '/catalog/products', {headers: h});
  catalog.add(items.timings.duration);
  if (!check(items, {catalog: r => r.status === 200 && r.json().length > 0})) return sleep(1);
  h['Idempotency-Key'] = __VU + '-' + __ITER;
  const result = http.post(base + '/orders', JSON.stringify({product: items.json()[0].id}), {headers: h});
  order.add(result.timings.duration);
  check(result, {order: r => r.status === 200 && !!r.json('id')});
  sleep(1);
}
