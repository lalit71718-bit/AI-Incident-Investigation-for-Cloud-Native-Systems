"""The pages in WebKit, the engine of Safari and of every browser on an iPhone. The other checks use Chromium. Linux only.

    apt-get install webkit2gtk-driver xvfb && pip install selenium
    xvfb-run -a python3 harness/browser/webkit.py http://192.168.1.20:3000 seed.json shots

Use the network address of the computer and not localhost: without https a browser forbids some things, as on a real phone in the same Wi-Fi.
seed.json comes from seed.py. This does not replace a test on a real phone."""
import json
import sys
import time

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import Select, WebDriverWait
from selenium.webdriver.webkitgtk.options import Options
from selenium.webdriver.webkitgtk.service import Service

WEB, SEED, SHOTS = sys.argv[1].rstrip("/"), json.load(open(sys.argv[2])), sys.argv[3]
o = Options(); o.binary_location = "/usr/lib/x86_64-linux-gnu/webkit2gtk-4.1/MiniBrowser"; o.add_argument("--automation")
d = webdriver.WebKitGTK(options=o, service=Service("/usr/bin/WebKitWebDriver"))
bad = 0
def ok(what, v, more=""):
    global bad; bad += not v; print(("ok  " if v else "FAIL"), what, "" if v else more, flush=True)
W = lambda f, s=30: WebDriverWait(d, s).until(f)
has = lambda t: (lambda x: t.lower() in x.execute_script("return document.body.innerText").lower())
print(d.capabilities.get("browserName"), d.capabilities.get("browserVersion"))
WIDE = """const w=innerWidth;return {w,scroll:document.documentElement.scrollWidth-w,out:[...document.querySelectorAll('body *')].filter(e=>{const r=e.getBoundingClientRect();if(!r.width||r.right<=w+1||!e.checkVisibility())return false;for(let x=e.parentElement;x;x=x.parentElement)if(['auto','scroll','hidden','clip'].includes(getComputedStyle(x).overflowX))return false;return true}).slice(0,3).map(e=>e.outerHTML.slice(0,120))}"""
def frame(w, h, path):
    """The page in a frame of exactly this width: the window itself cannot be narrower than 447 pixels. Same address, so same rules."""
    d.switch_to.default_content(); d.get(f"{WEB}/api/auth/me")
    d.execute_script("document.documentElement.innerHTML='<body style=\"margin:0\"></body>';const f=document.createElement('iframe');f.style.cssText=`width:${arguments[0]}px;height:${arguments[1]}px;border:0`;f.src=arguments[2];document.body.append(f)", w, h, f"{WEB}/{path}")
    d.switch_to.frame(d.find_element(By.TAG_NAME, "iframe"))
def tap(e):
    d.execute_script("arguments[0].scrollIntoView({block:'center',behavior:'instant'})", e); time.sleep(.6)
    hit = d.execute_script("const r=arguments[0].getBoundingClientRect(),x=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);return arguments[0]===x||arguments[0].contains(x)", e)
    e.click() if hit else (_ for _ in ()).throw(RuntimeError("another element covers " + e.text))
button = lambda t: next(b for b in d.find_elements(By.TAG_NAME, "button") if b.text.strip().lower() == t.lower() and b.is_displayed())
try:
    # sign in by hand, as on a phone: the test user of the seed
    d.set_window_size(390, 844); d.get(f"{WEB}/login")
    W(has("Sign in"))
    d.find_element(By.CSS_SELECTOR, "input[type=email]").send_keys("owner@example.com")
    d.find_element(By.CSS_SELECTOR, "input[type=password]").send_keys(SEED["password"])
    d.find_element(By.CSS_SELECTOR, "form button[type=submit]").click()
    W(lambda x: "/login" not in x.current_url); ok("sign in with email and password", True)
    for name, w, h in (("phone", 390, 844), ("small phone", 320, 640), ("tablet", 820, 1100)):
        d.set_window_size(max(w, 460), h + 60); time.sleep(.5)
        for path, word in (("", "AEGIS"), ("dashboard", "Platform confidence"), ("telemetry", "Services ("), ("company", "People ("), *((f"workbench{p}", w) for p, w in (("", "All incidents"), ("/service-map", "Service map"), ("/timeline", "Timeline"), ("/investigation", "Investigation"), ("/evidence", "Evidence"), ("/approval", "Approval"), ("/remediation", "Remediation"), ("/audit-log", "Audit log")))):
            frame(w, h, path); W(has(word)); time.sleep(1)
            r = d.execute_script(WIDE)
            ok(f"{name} ({r['w']} px): /{path} is not wider than the screen", r["scroll"] <= 0 and not r["out"], str(r))
            if name == "phone": d.save_screenshot(f"{SHOTS}/webkit-{path.replace('/', '-') or 'landing'}.png")
    d.switch_to.default_content(); d.set_window_size(460, 904); frame(390, 844, "workbench"); W(lambda x: len(x.find_elements(By.CSS_SELECTOR, "#incident-bar select option")) > 3)
    Select(d.find_element(By.CSS_SELECTOR, "#incident-bar select")).select_by_value(SEED["ids"]["again"])
    body = ""
    for path, part in (("timeline", "#timeline ol li"), ("investigation", "#investigation h2"), ("evidence", "#evidence table"), ("service-map", "#service-map svg")): # every part has its own page
        frame(390, 844, f"workbench/{path}?incident={SEED['ids']['again']}"); W(lambda x: x.find_elements(By.CSS_SELECTOR, part)); body += d.execute_script("return document.body.innerText")
    ok("an investigated incident opens: cause, map, timeline, checksum", all(t.lower() in body.lower() for t in ("suspected cause", "service map", "what happened, in order", "checksum correct")))
    r = d.execute_script(WIDE); ok(f"the opened incident ({r['w']} px) is not wider than the screen", r["scroll"] <= 0 and not r["out"], str(r))
    d.execute_script("document.querySelector('#service-map').scrollIntoView({behavior:'instant'})"); time.sleep(1); d.save_screenshot(f"{SHOTS}/webkit-map.png")
    frame(390, 844, f"workbench?incident={SEED['ids']['again']}"); W(has("Investigation history"))
    runs = lambda x: int((x.execute_script("return (document.body.innerText.match(/Investigation history \\((\\d+)/)||[])[1]") or 0))
    before = runs(d); tap(button("Run Investigation")); time.sleep(6); frame(390, 844, f"workbench?incident={SEED['ids']['again']}"); W(lambda x: runs(x) == before + 1); ok("Run Investigation works", True)
    tap(button("Submit your own alert")); W(lambda x: x.find_elements(By.CSS_SELECTOR, "input[type=datetime-local]"))
    r = d.execute_script(WIDE); ok("the report form is not wider than the screen", r["scroll"] <= 0 and not r["out"], str(r))
    cut = d.execute_script("return [...document.querySelectorAll('input[type=datetime-local]')].map(e=>[e.scrollWidth,e.clientWidth])"); ok("the time fields show the whole time", all(a <= b + 1 for a, b in cut), str(cut))
    d.execute_script("document.querySelector('input[type=datetime-local]').scrollIntoView({block:'center',behavior:'instant'})"); time.sleep(.5); d.save_screenshot(f"{SHOTS}/webkit-form.png")
    frame(390, 844, "company"); W(has("Invite someone")); d.find_element(By.CSS_SELECTOR, "section[aria-labelledby=inv] input[type=email]").send_keys(f"wk{int(time.time())}@example.com")
    tap(button("Create invitation link")); W(lambda x: [b for b in x.find_elements(By.TAG_NAME, "button") if b.text.strip() == "Copy link"]); tap(button("Copy link")); time.sleep(1)
    t = d.execute_script("return document.body.innerText"); said = "Could not copy" if "Could not copy" in t else "Link copied" if "Link copied" in t else ""
    ok(f"Copy link says what happened: {said!r}, https or localhost: {d.execute_script('return isSecureContext')}", bool(said))
except Exception as e:
    bad += 1; print("FAIL stopped:", type(e).__name__, str(e)[:400]); d.save_screenshot(f"{SHOTS}/webkit-stopped.png")
finally:
    d.quit()
sys.exit(1 if bad else 0)
