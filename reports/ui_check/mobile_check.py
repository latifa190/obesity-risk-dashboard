
import os, pathlib
HERE = pathlib.Path(__file__).resolve().parent
APP = HERE.parent.parent
OUTDIR = pathlib.Path(os.environ.get("UI_CHECK_OUT", HERE / "out")); OUTDIR.mkdir(exist_ok=True)
DEMO_DB = os.environ.get("UI_CHECK_DB", str(HERE / "demo.db"))
CHROME = os.environ.get("CHROME_PATH") or None
import asyncio, json
from playwright.async_api import async_playwright
import sys; sys.path.insert(0,str(HERE)); from helpers import login, settle, OUT
async def main():
    res=[]
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        m = await b.new_context(**p.devices["iPhone 13"]); mp=await m.new_page()
        await login(mp,"test-user-a")
        for name in ["Questionnaire","Apple Watch activity","Weight & BMI","My assessment","History","Obesity in the UAE","Account & sharing","Home"]:
            exp=await mp.locator('[data-testid="stSidebar"]').get_attribute("aria-expanded")
            if exp!="true":
                await mp.locator('[data-testid="stExpandSidebarButton"]').tap(); await mp.wait_for_timeout(900)
            await mp.locator('[data-testid="stSidebarNav"]').get_by_text(name, exact=True).tap(); await settle(mp,3000)
            exp2=await mp.locator('[data-testid="stSidebar"]').get_attribute("aria-expanded")
            ov=await mp.evaluate("document.documentElement.scrollWidth - window.innerWidth")
            exc=await mp.locator('[data-testid="stException"]').count()
            res.append(dict(page=name, sidebar_after=exp2, overflow_px=ov, exceptions=exc))
            await mp.screenshot(path=OUT+"m_"+name.split()[0].lower().replace("&","")+".png")
        print(json.dumps(res,indent=0)); await b.close()
asyncio.run(main())
