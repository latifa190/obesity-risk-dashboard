"""Final screenshots for the report (local run of the corrected code, SQLite, developer login).
test-user-a = SYNTHETIC demo person; test-user-b = team member C's own answers + her real Watch days (file upload)."""
import os, pathlib
HERE = pathlib.Path(__file__).resolve().parent
APP = HERE.parent.parent
OUTDIR = pathlib.Path(os.environ.get("UI_CHECK_OUT", HERE / "out")); OUTDIR.mkdir(exist_ok=True)
DEMO_DB = os.environ.get("UI_CHECK_DB", str(HERE / "demo.db"))
CHROME = os.environ.get("CHROME_PATH") or None
import asyncio, json, re, subprocess, sys
from playwright.async_api import async_playwright
sys.path.insert(0,str(HERE)); from helpers import login, nav, settle
F=str(OUTDIR)+"/"; S=str(OUTDIR)+"/"; log=[]
async def clip(pg, name, start_text, end_text=None, pad=14, extra=0, start_nth=0):
    from PIL import Image
    blk = pg.locator('[data-testid="stMainBlockContainer"]')
    await blk.screenshot(path=str(OUTDIR / "_full.png"))
    bb = await blk.bounding_box(); sc = Image.open(str(OUTDIR / "_full.png")).width / bb["width"]
    s = await blk.get_by_text(start_text, exact=False).nth(start_nth).bounding_box()
    y1 = s["y"] - bb["y"] - pad
    if end_text:
        e = await blk.get_by_text(end_text, exact=False).first.bounding_box(); y2 = e["y"] - bb["y"] - 8 + extra
    else:
        y2 = bb["height"] - 40
    im = Image.open(str(OUTDIR / "_full.png")); im.crop((0, int(max(y1,0)*sc), im.width, int(min(y2,bb["height"])*sc))).save(F+name+".png")
def seed(code): subprocess.run([sys.executable,"-c",code],check=True,cwd=str(APP))
DB=f"storage.make_engine('sqlite:///{DEMO_DB}')"
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        new = lambda: b.new_context(viewport={"width":1240,"height":2400}, device_scale_factor=2)
        # --- team member C (test-user-b): empty questionnaire, then her answers, then real Watch upload
        c = await (await new()).new_page(); await login(c,"test-user-b")
        await nav(c,"Questionnaire")
        await clip(c,"fig_q_first","Your questionnaire", "Eating and drinking", extra=0)
        await clip(c,"fig_q_end","On how many days a week do you exercise", None)
        seed(f"import storage;s=storage.UserStore({DB},'dev:test-user-b');s.save_profile(dict(age=21,gender=0,family_history=1,favc=1,fcvc=2,ncp=3,caec=1,smoke=0,ch2o=2,scc=0,calc=0,mtrans=0,tue=2,faf=1,usual_activity_level=1))")
        await nav(c,"Apple Watch activity")
        await c.locator('input[type="file"]').first.set_input_files(os.environ["UI_CHECK_WATCH_CSV"]); await settle(c,4000)
        await c.get_by_role("button", name="Save these days").click(); await settle(c,4000)
        await nav(c,"Home"); await nav(c,"Apple Watch activity")
        await clip(c,"fig_watch","What your Watch says right now", None)
        log.append(dict(watch=(await c.inner_text('[data-testid="stMain"]'))[-1400:-900]))
        await nav(c,"My assessment")
        await clip(c,"fig_assess_source","Activity information for this assessment", "You don't have an assessment yet", extra=0)
        # --- synthetic demo person (test-user-a)
        a = await (await new()).new_page(); await login(a,"test-user-a")
        await nav(a,"Questionnaire"); await clip(a,"fig_q_saved","Your questionnaire", None)
        await nav(a,"My assessment"); await a.get_by_role("button", name=re.compile("my assessment")).click(); await settle(a,4500)
        await a.get_by_role("button", name=re.compile("my assessment")).click(); await settle(a,3500)
        log.append(dict(dup=("no duplicate was added" in await a.inner_text('[data-testid="stMain"]'))))
        await clip(a,"fig_result","Your latest assessment","See your measured BMI", extra=30)
        await a.get_by_text("No regular exercise", exact=True).click(); await settle(a,3500)
        await clip(a,"fig_whatif","Try a different activity level","General guidance on your habits")
        await clip(a,"fig_guidance","General guidance on your habits", None)
        await nav(a,"Weight & BMI"); await clip(a,"fig_weight","Weight & BMI","Add a weigh-in")
        seed(f"import storage;s=storage.UserStore({DB},'dev:test-user-a');s.share_with_physician('test-physician@example.com','Demo patient (synthetic)')")
        d = await (await new()).new_page(); await login(d,"test-physician")
        await d.locator("textarea").first.fill("Thank you for sharing. Your measured BMI trend matters more than this group estimate; let's discuss it at your next visit.")
        await d.get_by_role("button", name="Mark as reviewed").click(); await settle(d,4000)
        await clip(d,"fig_physician","My patients", None)
        log.append(dict(physician=(await d.inner_text('[data-testid="stMain"]'))[:500]))
        await nav(a,"History"); await clip(a,"fig_history","Your history", None)
        await nav(a,"Obesity in the UAE"); await clip(a,"fig_uae","Obesity in the UAE", None, start_nth=0)
        await nav(a,"Account & sharing"); await clip(a,"fig_account","Account & sharing", None)
        await nav(a,"Home"); await clip(a,"fig_home","Hi test-user-a", None)
        print(json.dumps(log,indent=1)); await b.close()
asyncio.run(main())
