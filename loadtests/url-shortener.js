import exec from 'k6/execution';
import http from 'k6/http';
import { check, fail, sleep } from 'k6';
import { SharedArray } from 'k6/data';

const BASE_URL = (__ENV.BASE_URL || 'http://127.0.0.1:8000').replace(/\/$/, '');
const FIXTURE_PATH = __ENV.URL_FIXTURE || './seed-data.json';
const ENABLE_SHORTEN = (__ENV.ENABLE_SHORTEN || 'false').toLowerCase() === 'true';
const SHORTEN_BASE_URL = (__ENV.SHORTEN_BASE_URL || 'https://load.example.com/runtime').replace(/\/$/, '');
const SHORTEN_PERCENT = Number(__ENV.SHORTEN_PERCENT || 10);

export const options = {
  vus: Number(__ENV.VUS || 10),
  duration: __ENV.DURATION || '30s',
  thresholds: {
    http_req_failed: ['rate<0.01'],
    http_req_duration: ['p(95)<500'],
    'checks{name:expand}': ['rate>0.99'],
    'checks{name:shorten}': ['rate>0.95'],
  },
};

const seededRecords = new SharedArray('seeded records', () => {
  const parsed = JSON.parse(open(FIXTURE_PATH));
  if (Array.isArray(parsed.records)) {
    return parsed.records;
  }
  if (Array.isArray(parsed.active_codes)) {
    return parsed.active_codes.map((code) => ({ code }));
  }
  return [];
});

function api(path) {
  return `${BASE_URL}${path}`;
}

function seededCode() {
  const index = exec.scenario.iterationInTest % seededRecords.length;
  return seededRecords[index].code;
}

export function setup() {
  if (seededRecords.length === 0) {
    fail(`No seeded URLs found in fixture: ${FIXTURE_PATH}`);
  }

  return {
    recordCount: seededRecords.length,
  };
}

export default function () {
  const shouldShorten = ENABLE_SHORTEN && Math.random() * 100 < SHORTEN_PERCENT;

  if (shouldShorten) {
    const uniqueUrl = `${SHORTEN_BASE_URL}/vu-${__VU}/iter-${exec.scenario.iterationInTest}`;
    const shortenResponse = http.post(
      api('/api/v1/urls/shorten'),
      JSON.stringify({ url: uniqueUrl }),
      {
        headers: { 'Content-Type': 'application/json' },
        tags: { name: 'shorten' },
      },
    );

    check(
      shortenResponse,
      {
        'shorten returned 200': (response) => response.status === 200,
        'shorten payload has code': (response) => Boolean(response.json('code')),
      },
      { name: 'shorten' },
    );
    sleep(Number(__ENV.SLEEP_SECONDS || 0.2));
    return;
  }

  const code = seededCode();
  const expandResponse = http.get(api(`/api/v1/urls/expand/${code}`), {
    tags: { name: 'expand' },
  });

  check(
    expandResponse,
    {
      'expand returned 200': (response) => response.status === 200,
      'expand payload has original_url': (response) => Boolean(response.json('original_url')),
    },
    { name: 'expand' },
  );

  sleep(Number(__ENV.SLEEP_SECONDS || 0.2));
}

