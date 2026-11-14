
import os, pathlib
HERE = pathlib.Path(__file__).resolve().parent
APP = HERE.parent.parent
OUTDIR = pathlib.Path(os.environ.get("UI_CHECK_OUT", HERE / "out")); OUTDIR.mkdir(exist_ok=True)
DEMO_DB = os.environ.get("UI_CHECK_DB", str(HERE / "demo.db"))
CHROME = os.environ.get("CHROME_PATH") or None
import asyncio, sys, json, re
from playwright.async_api import async_playwright
URL=os.environ.get("UI_CHECK_URL","http://localhost:8599"); OUT=str(OUTDIR)+"/"
log=[]
async def settle(pg, ms=2500):
    await pg.wait_for_timeout(ms)
    for _ in range(40):
        if await pg.locator('[data-testid="stStatusWidget"]').count()==0: break
        await pg.wait_for_timeout(300)
async def login(pg, who):
    await pg.goto(URL); await settle(pg,3500)
    if who!="test-user-a":
        await pg.locator('[data-testid="stSelectbox"]').first.click(); await pg.wait_for_timeout(500)
        await pg.get_by_role("option", name=who).click(); await pg.wait_for_timeout(500)
    await pg.get_by_role("button", name="Continue as test user").click(); await settle(pg,3500)
async def nav(pg, text):
    await pg.locator('[data-testid="stSidebarNav"]').get_by_text(text, exact=True).click(); await settle(pg,3000)
async def shot(pg, name, h=None):
    main=pg.locator('[data-testid="stMain"]')
    await main.screenshot(path=OUT+name+".png")
async def check_errors(pg, where):
    exc=await pg.locator('[data-testid="stException"]').count()
    w=await pg.evaluate("document.documentElement.scrollWidth - window.innerWidth")
    log.append(dict(page=where, exceptions=exc, overflow_px=w))
async def run(mode):
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        if mode=="a":
            ctx = await b.new_context(viewport={"width":1240,"height":2600}, device_scale_factor=1.5)
            pg=await ctx.new_page(); await login(pg,"test-user-a")
            await check_errors(pg,"home-before"); await shot(pg,"a_home_before")
            await nav(pg,"Questionnaire"); await check_errors(pg,"questionnaire"); await shot(pg,"a_questionnaire_saved")
            await nav(pg,"My assessment"); await pg.get_by_role("button", name="Get my assessment").click(); await settle(pg,4000)
            await check_errors(pg,"assessment"); await shot(pg,"a_assessment")
            # press again with nothing changed -> no duplicate
            await pg.get_by_role("button", name=re.compile("(Get|Update) my assessment")).click(); await settle(pg,3000)
            txt=await pg.inner_text('[data-testid="stMain"]'); log.append(dict(dup_message=("no duplicate was added" in txt)))
            await pg.get_by_text("No regular exercise", exact=True).click(); await settle(pg,3000)
            await check_errors(pg,"whatif"); await shot(pg,"a_assessment_whatif")
            await nav(pg,"Weight & BMI"); await check_errors(pg,"weight"); await shot(pg,"a_weight")
            await nav(pg,"History"); await check_errors(pg,"history"); await shot(pg,"a_history")
            await nav(pg,"Obesity in the UAE"); await check_errors(pg,"uae"); await shot(pg,"a_uae")
            await nav(pg,"Account & sharing"); await check_errors(pg,"account")
            await pg.get_by_label("Physician's email").first.fill("test-physician@example.com") if await pg.get_by_label("Physician's email").count() else None
            await shot(pg,"a_account")
            await nav(pg,"Home"); await check_errors(pg,"home"); await shot(pg,"a_home")
            txt=await pg.inner_text('[data-testid="stMain"]'); log.append(dict(home_text=txt[:600]))
        print(json.dumps(log, indent=1, default=str))
        await b.close()
if __name__ == "__main__": asyncio.run(run(sys.argv[1]))
