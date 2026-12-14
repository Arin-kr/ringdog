// 실제 Chromium으로 쇼핑 여정 → RUM 세션·Session Replay·인기상품 위젯 로딩·결제 화면 데이터 생성.
// 방문자 대시보드용으로 세션을 섞는다:
//   - BOT_RATIO: 헤드리스 user agent 그대로 (= "봇", 대시보드 봇 제외 필터에 걸림)
//   - 나머지: 일반 데스크톱·모바일 브라우저 user agent, 그중 GUEST_RATIO는 비로그인 방문자
//   - RETURN_RATIO: 봇이 아닌 방문 중 전에 왔던 방문자가 다시 오는 비율 (아래 재방문 설명)
import { browser } from "k6/browser";
import http from "k6/http";
import { sleep } from "k6";

const BASE = __ENV.TARGET_URL;
const PASSWORD = "demo-traffic-pw";
const USERS = 2; // 동시 VU 수
const MEMBERS = 20; // 회원 계정 수 (회원 순 방문자 수의 상한)
const COUPON_RATIO = Number(__ENV.COUPON_RATIO || 0);
const BOT_RATIO = 0.3;
const GUEST_RATIO = 0.5;
const FORM_LOGIN_RATIO = 0.3; // 회원 중 로그인 폼을 직접 통과하는 비율 → RUM login operation
const GUEST_BOUNCE_RATIO = 0.3; // 비로그인 중 첫 화면만 보고 나가는 비율

export const options = {
  setupTimeout: "12m", // setup()이 ALB DNS 전파를 최대 10분 기다림 (기본 60s로는 부족)
  scenarios: {
    ui: {
      executor: "constant-arrival-rate",
      rate: Number(__ENV.RATE_PER_MIN || 1),
      timeUnit: "1m",
      duration: "720h",
      preAllocatedVUs: 1,
      maxVUs: USERS,
      options: { browser: { type: "chromium" } },
    },
  },
};

// RUM은 user agent로 @browser.name·@os.name·@device.type을 정한다. weight는 방문 비중.
const DEVICES = [
  {
    weight: 35,
    userAgent: "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36",
    viewport: { width: 1920, height: 1080 },
  },
  {
    weight: 15,
    userAgent: "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36",
    viewport: { width: 1440, height: 900 },
  },
  {
    weight: 30,
    userAgent: "Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.6 Mobile/15E148 Safari/604.1",
    viewport: { width: 390, height: 844 },
    deviceScaleFactor: 3,
    isMobile: true,
    hasTouch: true,
  },
  {
    weight: 20,
    userAgent: "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Mobile Safari/537.36",
    viewport: { width: 412, height: 915 },
    deviceScaleFactor: 2.625,
    isMobile: true,
    hasTouch: true,
  },
];

// k6 0.52 JS 엔진은 객체 rest/spread(`...`)를 못 읽으므로 Object.assign으로 복사한다
function pickDevice() {
  let r = Math.random() * DEVICES.reduce((sum, d) => sum + d.weight, 0);
  let picked = DEVICES[DEVICES.length - 1];
  for (const d of DEVICES) {
    r -= d.weight;
    if (r < 0) {
      picked = d;
      break;
    }
  }
  const device = Object.assign({}, picked);
  delete device.weight;
  return device;
}

const email = (i) => `demo-browser-${i}@ringdog.demo`;
const randomMember = () => Math.floor(Math.random() * MEMBERS);

function signup(i) {
  return http.post(`${BASE}/api/auth/signup`, JSON.stringify({ email: email(i), password: PASSWORD }), {
    headers: { "Content-Type": "application/json" },
  });
}

// apps/frontend/src/lib/auth.ts의 TOKEN_KEY
const TOKEN_KEY = "ringdog_token";

// 401이면 계정이 없는 것이므로 signup 1회 후 재로그인
function login(i) {
  const doLogin = () =>
    http.post(`${BASE}/api/auth/login`, JSON.stringify({ email: email(i), password: PASSWORD }), {
      headers: { "Content-Type": "application/json" },
    });
  let res = doLogin();
  if (res.status === 401) {
    signup(i);
    res = doLogin();
  }
  if (res.status !== 200) throw new Error(`login ${email(i)} failed: ${res.status} ${res.body}`);
  return res.json("token");
}

const SETUP_DEADLINE_S = 600;
const RETRY_SLEEP_S = 10;

// ALB를 막 만든 직후엔 DNS가 아직 풀리지 않아 네트워크 에러(status 0)가 난다.
// HTTP 응답(201 생성 / 409 이미 존재 등)을 받을 때까지 재시도한다.
export function setup() {
  const start = Date.now();
  for (let i = 0; i < MEMBERS; i++) {
    for (;;) {
      const res = signup(i);
      if (res.status !== 0 && !res.error) break;
      if ((Date.now() - start) / 1000 > SETUP_DEADLINE_S) {
        throw new Error(`setup: signup for ${email(i)} got no HTTP response for ${SETUP_DEADLINE_S}s (${res.error}) - is ${BASE} reachable?`);
      }
      console.warn(`setup: signup ${email(i)} network error (${res.error}); retrying in ${RETRY_SLEEP_S}s`);
      sleep(RETRY_SLEEP_S);
    }
  }
}

// 재방문: 방문이 끝나면 그 브라우저의 RUM 익명 ID(`_dd_s_v2` 쿠키의 aid)와 기기·회원 여부를 저장해 두고,
// RETURN_RATIO만큼은 새 방문자 대신 저장한 방문자로 다시 온다. 새 context에 "지난 방문은 끝남" 상태의
// 세션 쿠키(isExpired=1&aid=…)를 넣으면 SDK가 같은 익명 ID로 새 세션을 시작한다 = 같은 사람의 두 번째 방문.
// 방문자 목록은 VU마다 따로 쌓인다(모듈 변수는 같은 VU의 반복 사이에 유지됨).
// RUM Browser SDK 7.x 세션 쿠키 이름 (6.x 이하는 `_dd_s`)
const RUM_SESSION_COOKIE = "_dd_s_v2";
const RETURN_RATIO = 0.4;
const MAX_KNOWN_VISITORS = 50;
const knownVisitors = [];

function anonymousIdOf(cookies) {
  const dd = cookies.find((c) => c.name === RUM_SESSION_COOKIE);
  const m = dd && /(?:^|&)aid=([^&]+)/.exec(dd.value);
  return m ? m[1] : null;
}

function rememberVisitor(visitor) {
  knownVisitors.push(visitor);
  if (knownVisitors.length > MAX_KNOWN_VISITORS) knownVisitors.shift();
}

function newVisitor(mode) {
  const isGuest = mode ? mode === "guest" || mode === "return" : Math.random() < GUEST_RATIO;
  return { device: pickDevice(), isGuest, member: randomMember(), aid: null };
}

export default async function () {
  // VISIT_MODE(bot|guest|member|form|return)는 수동 점검용. 평소에는 비워 두고 비율대로 섞는다.
  // return = 비로그인 방문, 두 번째 반복부터는 항상 재방문
  const mode = __ENV.VISIT_MODE;
  const isBot = mode ? mode === "bot" : Math.random() < BOT_RATIO;
  const returnRatio = mode === "return" ? 1 : mode ? 0 : RETURN_RATIO;
  const returning = !isBot && knownVisitors.length > 0 && Math.random() < returnRatio;
  const visitor = isBot
    ? null
    : returning
      ? knownVisitors[Math.floor(Math.random() * knownVisitors.length)]
      : newVisitor(mode);
  const formLogin = mode ? mode === "form" : !isBot && !visitor.isGuest && Math.random() < FORM_LOGIN_RATIO;

  // 매 반복마다 새 context = 새 쿠키 = 새 RUM 세션. 재방문이면 익명 ID만 이어받는다
  const context = await browser.newContext(
    isBot ? {} : Object.assign({}, visitor.device, { locale: "ko-KR", timezoneID: "Asia/Seoul" }),
  );
  if (returning) {
    await context.addCookies([
      {
        name: RUM_SESSION_COOKIE,
        value: `isExpired=1&aid=${visitor.aid}`,
        url: BASE,
        expires: Math.floor(Date.now() / 1000) + 365 * 24 * 3600,
      },
    ]);
  }
  const page = await context.newPage();
  try {
    if (isBot || !visitor.isGuest) {
      if (formLogin) {
        await loginWithForm(page, visitor ? visitor.member : randomMember());
      } else {
        // 폼 로그인은 하이드레이션 전 fill이 400을 내므로 http로 토큰을 받아, 페이지 스크립트보다 먼저 localStorage에 주입한다.
        // (goto 후 evaluate + 재이동은 RUM remote config fetch를 중단시켜 SDK가 시작되지 않음)
        const token = login(visitor ? visitor.member : randomMember());
        await context.addInitScript(`localStorage.setItem(${JSON.stringify(TOKEN_KEY)}, ${JSON.stringify(token)});`);
      }
      await memberCheckout(page);
    } else {
      await guestVisit(page);
    }
  } finally {
    // context.close()는 브라우저를 바로 끝내서 RUM이 아직 보내지 않은 batch가 버려진다.
    // 다른 페이지로 이동하면 pagehide에서 SDK가 남은 이벤트를 sendBeacon으로 flush하므로, 이동 후 잠시 기다린다.
    try {
      await page.goto("about:blank");
      await page.waitForTimeout(5000);
      if (visitor && !returning) {
        const cookies = await context.cookies();
        visitor.aid = anonymousIdOf(cookies);
        if (visitor.aid) rememberVisitor(visitor);
      }
      if (mode && visitor) console.log(`visit: returning=${returning} aid=${visitor.aid} known=${knownVisitors.length}`);
    } catch (e) {
      // 정리 단계 실패는 무시
    }
    await page.close();
    await context.close();
  }
}

const addButtonOf = (page) => page.locator('(//button[normalize-space()="장바구니"])[1]');

// 비로그인: 둘러보다 담기를 누르면 로그인 필요로 막힘(add_to_cart failure/other), 일부는 상품 상세까지 본다
async function guestVisit(page) {
  await page.goto(`${BASE}/`, { waitUntil: "networkidle" });
  await page.waitForTimeout(4000);
  if (Math.random() < GUEST_BOUNCE_RATIO) return;

  const addButton = addButtonOf(page);
  await addButton.waitFor({ state: "visible", timeout: 15000 });
  await addButton.click();
  await page.waitForTimeout(2000);

  // 카드 링크 클릭은 클라이언트 라우팅이 일어나지 않을 때가 있어 href로 직접 이동한다
  const href = await page.locator('(//a[starts-with(@href, "/products/")])[1]').getAttribute("href");
  await page.goto(`${BASE}${href}`, { waitUntil: "networkidle" });
  if (__ENV.VISIT_MODE) console.log(`guest product: href=${href} url=${page.url()}`);
  await page.waitForTimeout(4000);
}

// 로그인 폼 제출 → RUM login operation success, 앱이 setUser로 회원 ID를 붙인다
async function loginWithForm(page, i) {
  login(i); // 계정이 없으면 만들어 둔다
  await page.goto(`${BASE}/login`, { waitUntil: "networkidle" });
  await page.waitForTimeout(3000); // 하이드레이션 대기
  // fill()은 값만 바꿔 React 상태가 비어 있는 채로 제출될 수 있어(→ 400) 키보드 입력으로 넣는다
  await page.locator('input[type="email"]').click();
  await page.keyboard.type(email(i));
  await page.locator('input[type="password"]').click();
  await page.keyboard.type(PASSWORD);
  await page.locator('main form button[type="submit"]').click();
  await page.waitForTimeout(3000);
  if (__ENV.VISIT_MODE) console.log(`form login: url=${page.url()} token=${await page.evaluate(() => !!localStorage.getItem("ringdog_token"))}`);
}

async function memberCheckout(page) {
  await page.goto(`${BASE}/`, { waitUntil: "networkidle" });
  const addButton = addButtonOf(page);
  await addButton.waitFor({ state: "visible", timeout: 15000 });
  await page.waitForTimeout(3000); // 인기상품 위젯 로딩이 Replay에 남도록 + 하이드레이션 대기
  await addButton.click();
  await page.waitForTimeout(2500); // 장바구니 요청 완료 대기 (0.52 browser에 waitForResponse 없음)

  await page.goto(`${BASE}/cart`, { waitUntil: "networkidle" });
  const coupon = page.locator('input[placeholder="RINGDOG100"]');
  try {
    await coupon.waitFor({ state: "visible", timeout: 8000 });
  } catch (e) {
    // 장바구니가 비어 있으면(클릭이 하이드레이션 전에 유실) 한 번 더 담고 재시도
    await page.goto(`${BASE}/`, { waitUntil: "networkidle" });
    await addButton.waitFor({ state: "visible", timeout: 15000 });
    await page.waitForTimeout(3000);
    await addButton.click();
    await page.waitForTimeout(2500);
    await page.goto(`${BASE}/cart`, { waitUntil: "networkidle" });
    await coupon.waitFor({ state: "visible", timeout: 15000 });
  }
  if (Math.random() >= COUPON_RATIO) {
    // fill("")은 DOM 값만 비우고 React 상태(기본값 RINGDOG100)는 그대로라 쿠폰이 항상 전송됐다.
    // 로그인과 같이 키보드로 지워 onChange가 발생하게 한다 → 쿠폰 없는 주문(coupon_code 미전송)
    await coupon.click();
    await page.keyboard.press("Control+A");
    await page.keyboard.press("Backspace");
    await page.waitForTimeout(300);
  }
  // 헤더 검색·챗 위젯 버튼과 구분: 쿠폰 입력이 있는 결제 form의 submit만
  const pay = page.locator('main form:has(input[placeholder="RINGDOG100"]) button[type="submit"]');
  await pay.click();
  // 시나리오 ① 장애 중 결제가 멈추면 연타하는 사용자 → RUM frustration(Rage Click).
  // Rage Click 조건: 같은 요소를 1초 안에 3회 이상 클릭. 그래서 첫 클릭 직후 간격 없이 3회 더 누른다.
  // 결제 중에도 버튼은 enabled(프런트 핸들러가 재진입만 막음)라 click 이벤트가 실제로 발생한다.
  // 정상 결제로 버튼이 사라지면(주문 완료 화면) 짧은 timeout + try/catch로 해당 클릭을 건너뜀
  for (let i = 0; i < 3; i++) {
    try {
      await pay.click({ force: true, timeout: 300 });
    } catch (e) {
      // 버튼이 없어짐 — rage click 생략
    }
  }
  await page.waitForTimeout(3000); // 결제 응답·rage click 액션이 RUM에 기록되도록 대기
}
