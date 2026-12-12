import http from 'k6/http';
import { check, sleep } from 'k6';

export const options = {
  vus: 5,
  duration: '20s',
  thresholds: {
    http_req_failed: ['rate<0.05'],
    http_req_duration: ['p(95)<500'],
  },
};

const BASE_URL = __ENV.BASE_URL || 'http://localhost:8080';

export default function () {
  const createPayload = JSON.stringify({ url: 'https://example.com/?k6=' + __VU + '-' + __ITER });
  const createRes = http.post(`${BASE_URL}/api/links`, createPayload, {
    headers: { 'Content-Type': 'application/json' },
  });

  check(createRes, {
    'create status is 201': (r) => r.status === 201,
    'create has code': (r) => !!r.json('code'),
  });

  if (createRes.status === 201) {
    const code = createRes.json('code');

    const statusRes = http.get(`${BASE_URL}/api/links/${code}`);
    check(statusRes, {
      'status endpoint is 200': (r) => r.status === 200,
    });

    const redirectRes = http.get(`${BASE_URL}/${code}`, { redirects: 0 });
    check(redirectRes, {
      'redirect is 307': (r) => r.status === 307,
    });
  }

  sleep(0.5);
}
