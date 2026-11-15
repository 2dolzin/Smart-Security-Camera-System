"""헤드리스 브라우저로 시연 동선을 자동 조작하면서 화면을 프레임 단위로 저장한다.

  python record_demo.py <출력폴더> [--probe]

--probe: 백엔드를 켜지 않고 5초만 찍어 프레임 크기를 확인한다.
"""
import base64, json, os, subprocess, sys, time, urllib.request
from playwright.sync_api import sync_playwright

OUT = sys.argv[1]
PROBE = "--probe" in sys.argv
NODE = "192.168.10.7"
BASE = f"http://{NODE}:{os.environ.get("FRONT_PORT", "5173")}"
API = f"http://{NODE}:8800"
ROOT = "/home/cheoljin/scene_log"
os.makedirs(f"{OUT}/frames", exist_ok=True)

CURSOR_JS = """
(() => {
  const mk = () => {
    if (document.getElementById('__cur')) return;
    const c = document.createElement('div');
    c.id = '__cur';
    c.innerHTML = '<svg width="22" height="30" viewBox="0 0 22 30"><path d="M2 2 L2 24 L8 18.5 L12 27.5 L15.5 26 L11.5 17 L20 17 Z" fill="#fff" stroke="#111" stroke-width="1.6" stroke-linejoin="round"/></svg>';
    c.style.cssText = 'position:fixed;left:0;top:0;z-index:2147483647;pointer-events:none;transform:translate(-100px,-100px)';
    document.documentElement.appendChild(c);
    addEventListener('mousemove', e => { c.style.transform = `translate(${e.clientX-2}px,${e.clientY-2}px)`; }, true);
    addEventListener('mousedown', () => { c.style.opacity = '0.55'; }, true);
    addEventListener('mouseup', () => { c.style.opacity = '1'; }, true);
  };
  if (document.readyState === 'loading') addEventListener('DOMContentLoaded', mk); else mk();
})();
"""

frames = []      # (timestamp, filename)
events = []      # (video_sec, text)
t_first = [None]


def api(path):
    try:
        with urllib.request.urlopen(API + path, timeout=3) as r:
            return json.load(r)
    except Exception:
        return None


def n_logs():
    d = api("/api/logs?period=day")
    return len(d["logs"]) if d else 0


with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--autoplay-policy=no-user-gesture-required", "--force-device-scale-factor=1.2", "--window-size=1600,900", "--hide-scrollbars"])
    ctx = b.new_context(no_viewport=True,
                        locale="ko-KR", timezone_id="Asia/Seoul")
    ctx.add_init_script(CURSOR_JS)
    pg = ctx.new_page()
    cdp = ctx.new_cdp_session(pg)

    def on_frame(ev):
        ts = ev["metadata"]["timestamp"]
        if t_first[0] is None:
            t_first[0] = ts
        name = f"{len(frames):06d}.jpg"
        with open(f"{OUT}/frames/{name}", "wb") as f:
            f.write(base64.b64decode(ev["data"]))
        frames.append((ts, name))
        try:
            cdp.send("Page.screencastFrameAck", {"sessionId": ev["sessionId"]})
        except Exception:
            pass

    cdp.on("Page.screencastFrame", on_frame)

    def vt():
        return (time.time() - t_first[0]) if t_first[0] else 0.0

    def mark(text):
        events.append((round(vt(), 1), text))
        print(f"[{vt():6.1f}] {text}", flush=True)

    def wait(sec):
        pg.wait_for_timeout(int(sec * 1000))

    pos = [800, 450]

    def move(x, y, dur=0.8):
        steps = max(8, int(dur * 30))
        pg.mouse.move(x, y, steps=steps)
        pos[0], pos[1] = x, y

    def center(sel, nth=0, dx=0.5, dy=0.5):
        loc = pg.locator(sel).nth(nth)
        loc.scroll_into_view_if_needed()
        bb = loc.bounding_box()
        return bb["x"] + bb["width"] * dx, bb["y"] + bb["height"] * dy

    def hover(sel, nth=0, dur=0.8, hold=0.0, dx=0.5, dy=0.5):
        x, y = center(sel, nth, dx, dy)
        move(x, y, dur)
        if hold:
            wait(hold)

    def click(sel, nth=0, dur=0.8, dx=0.5, dy=0.5):
        hover(sel, nth, dur, dx=dx, dy=dy)
        wait(0.35)
        pg.mouse.down(); wait(0.08); pg.mouse.up()

    def nav(label):
        click(f".nav-item:has-text('{label}')")

    def start_cast():
        cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 88, "everyNthFrame": 2})

    # ── 프로브 ─────────────────────────────────────────────
    if PROBE:
        pg.goto(BASE + "/settings"); wait(1)
        start_cast()
        move(600, 300); wait(1); nav("로그"); wait(2)
        cdp.send("Page.stopScreencast")
        print("frames", len(frames))
        b.close()
        sys.exit(0)

    # ── 백엔드 시작 (= 시연 영상 재생 시작) ─────────────────
    jid = subprocess.check_output(
        ["squeue", "-h", "-u", os.environ["USER"], "-n", "scene_log_serve", "-t", "R", "-o", "%i"]).decode().split()[0]
    cmd = (f"cd {ROOT}/client/backend && TZ=Asia/Seoul PATH=/opt/conda/envs/scene_log/bin:$PATH "
           f"VLM_SERVER_URL=http://localhost:8010 CAMERA_SOURCE={ROOT}/research/demo/ucf_demo.mp4 CAMERA_LOOP=0 "
           f"exec ./venv/bin/uvicorn main:app --host 0.0.0.0 --port 8800")
    logf = open(os.path.expanduser("~/logs/backend_demo.log"), "w")
    subprocess.Popen(["srun", f"--jobid={jid}", "--overlap", "bash", "-c", cmd],
                     stdout=logf, stderr=subprocess.STDOUT, start_new_session=True)
    t0 = time.time()
    while api("/api/settings") is None:
        time.sleep(0.2)
        if time.time() - t0 > 30:
            sys.exit("백엔드가 뜨지 않음")
    print(f"backend up after {time.time()-t0:.1f}s", flush=True)

    def since():
        return time.time() - t0

    pg.goto(BASE + "/live")
    start_cast()
    wait(0.5)
    mark("실시간 화면 시작 (관제실 장면)")
    move(1300, 780, 0.5)

    # 1) 실시간: 주차장 로그가 생기고 2:00 이 지날 때까지
    while not (since() >= 118 and n_logs() >= 2):
        wait(1)
        if since() > 170:
            break
    mark(f"로그 메뉴 클릭 (로그 {n_logs()}건)")
    nav("로그"); wait(5)

    # 2) 주차장(이상) 로그의 배지 → 요약 → 행동 짚기
    target = ".log-item.anomaly" if pg.locator(".log-item.anomaly").count() else ".log-item"
    mark("로그 항목 짚기: 배지 → 요약 → 행동")
    hover(f"{target} .badge", 0, 1.0, 2.5)
    hover(f"{target} .log-desc", 0, 0.8, 2.5, dx=0.3)
    if pg.locator(f"{target} .log-action").count():
        hover(f"{target} .log-action", 0, 0.8, 2.5, dx=0.3)
    hover(f"{target} .badge-scene", pg.locator(f"{target}").first.locator(".badge-scene").count() - 1, 0.8, 2.0)

    # 3) 로그 클릭 → 재생
    mark("이상 로그 클릭 → 재생 화면")
    click(f"{target} .log-desc", 0, 0.8, dx=0.3)
    wait(2.0)
    click(".ctrl-btn"); mark("재생 버튼 클릭")
    move(1500, 500, 0.8)
    wait(10)
    if pg.locator(".motion-marker.anomaly").count():
        mark("타임라인 빨간 구간에 마우스")
        hover(".motion-marker.anomaly", 0, 1.0, 3.0)
    n_seg = pg.locator(".motion-summary-item").count()
    if n_seg:
        mark(f"구간 로그 목록으로 스크롤 ({n_seg}건)")
        pg.mouse.move(1200, 600, steps=15)
        for _ in range(6):
            pg.mouse.wheel(0, 90); wait(0.12)
        wait(1.5)
        idx = 0 if n_seg == 1 else (1 if n_seg > 1 else 0)
        hover(".motion-summary-item .motion-desc", idx, 0.8, 1.5, dx=0.2)
        pg.mouse.down(); wait(0.08); pg.mouse.up()
        mark(f"구간 로그 {idx+1}번째 클릭 → 해당 구간으로 이동")
        wait(2.5)
        for _ in range(6):
            pg.mouse.wheel(0, -90); wait(0.12)
        wait(4)

    # 4) 실시간으로 돌아가 싸움·폭발 장면
    mark("실시간 메뉴 클릭 (싸움 → 폭발 장면)")
    nav("실시간")
    move(1300, 780, 0.6)
    last_n, last_change = n_logs(), time.time()
    while True:
        wait(1)
        n = n_logs()
        if n != last_n:
            last_n, last_change = n, time.time()
        # 영상이 끝난 뒤(약 5:30) 로그 수가 12초 동안 그대로면 마지막 로그까지 생긴 것
        if since() >= 345 and time.time() - last_change >= 12:
            break
        if since() > 420:
            break

    # 5) 로그 전체 → 이상만 보기
    mark(f"로그 메뉴 클릭 (로그 {n_logs()}건)")
    nav("로그"); move(1350, 520, 0.6); wait(6)
    mark("이상만 보기 켜기")
    click(".anomaly-toggle"); move(1350, 520, 0.6); wait(5)
    mark("이상만 보기 끄기")
    click(".anomaly-toggle"); move(1350, 520, 0.6); wait(2.5)

    # 6) 자연어 검색 3회
    def search(q, first):
        if not first:
            click(".log-search-clear"); wait(0.8)
        click(".log-search-input", dx=0.3)
        mark(f"검색어 입력: {q}")
        pg.keyboard.type(q, delay=110)
        wait(0.6)
        click(".log-search-btn")
        wait(1.5)
        top = pg.locator(".log-item").first
        txt = top.inner_text().replace("\n", " | ") if pg.locator(".log-item").count() else "(결과 없음)"
        mark(f"검색 결과 1위: {txt[:110]}")
        if pg.locator(".badge-score").count():
            hover(".badge-score", 0, 0.8, 1.5)
        move(1350, 520, 0.6); wait(4)

    search("사람들이 싸우는 장면", True)
    search("도로에서 연기가 남", False)
    search("차에 치이는 사람", False)
    mark("검색 결과 1위 클릭 → 재생 화면")
    click(".log-item .log-desc", 0, 0.8, dx=0.3)
    wait(2.0)
    click(".ctrl-btn"); mark("재생 버튼 클릭")
    move(1500, 500, 0.8); wait(10)

    # 7) 설정
    mark("설정 메뉴 클릭")
    nav("설정"); wait(2)
    rows = pg.locator(".setting-row").count()
    for i in range(rows):
        hover(".setting-name", i, 0.8, 1.2)
        hover(".setting-slider", i, 0.9, 2.5, dx=0.25)
    wait(1)

    # 8) 로그로 돌아와 마무리
    mark("로그 메뉴 클릭 (마무리 화면)")
    nav("로그"); move(1350, 620, 0.6); wait(7)
    mark("녹화 종료")
    cdp.send("Page.stopScreencast")
    wait(0.5)
    b.close()

# ── 프레임 목록(ffmpeg concat) 과 조작 기록 저장 ──────────
with open(f"{OUT}/frames.txt", "w") as f:
    for i, (ts, name) in enumerate(frames):
        dur = (frames[i + 1][0] - ts) if i + 1 < len(frames) else 0.5
        f.write(f"file 'frames/{name}'\nduration {max(dur, 0.001):.4f}\n")
    f.write(f"file 'frames/{frames[-1][1]}'\n")
with open(f"{OUT}/events.json", "w") as f:
    json.dump(events, f, ensure_ascii=False, indent=1)
print("frames", len(frames), "length", round(frames[-1][0] - frames[0][0], 1))
